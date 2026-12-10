"""Offline, staging-only adapter for the observed Houston 2025 D365 export.

Run from the project root: python3 -m ingestion.local_adapter RAW --staging-dir NEW_DIR
No download, publishing, or aggregation CLI is invoked by this module.
"""
import argparse
import csv
import hashlib
import json
import re
import tempfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW_FIELDS = (
    '365 Case Number|Case Number|Incident Address|Latitude|Longitude|Status|'
    'Created Date Local|Closed Date|Title|Incident Case Type|SLA Time|Resolve By Time|'
    'Service Area|Council District|Key Map|Department|Division|AVA Case Type|State Code|'
    'State Code Name|SLA Start Time|X|Y|Incident Street|Incident City|Incident State|'
    'Zip Code|TaxID|Created Date UTC|Customer SuperNeighborhood|Management District|'
    'Garbage Route|Garbage Day|SWM Quadrant|Recycling Route|Recycling Day|Recycling Quadrant|'
    'Recycling Areas|Heavy Trash Day|Heavy Trash Quadrant|Queue|ETJ|SLA Name|Channel|'
    'Extract Date|Latest Case Notes|Sample Case Conflicts Notes|Description|Resolution Notes '
).split('|')
DATE_FIELDS = ['Created Date Local', 'Closed Date', 'Resolve By Time', 'Extract Date', 'SLA Start Time']
# Frozen pandas default null tokens used by the original notebook. No whitespace stripping.
NULLS = ['', '#N/A', '#N/A N/A', '#NA', '-1.#IND', '-1.#QNAN', '-NaN', '-nan',
         '1.#IND', '1.#QNAN', '<NA>', 'N/A', 'NA', 'NULL', 'NaN', 'None', 'n/a', 'nan', 'null']


class Rejected(ValueError):
    def __init__(self, reason, line=None, field=None):
        self.issue = {'reason': reason, 'line': line, 'field': field}
        super().__init__(f'{reason} (line={line}, field={field})')


def sha256(path):
    with Path(path).open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def new_stage(source, requested=None):
    """Refuse existing directories and all application/dataset paths, including symlinks."""
    source = Path(source).resolve(strict=True)
    if requested is None:
        return Path(tempfile.mkdtemp(prefix='city-signals-phase1-'))
    target = Path(requested).resolve()
    for protected in (ROOT, ROOT.parent / 'data', source.parent):
        if target == protected or protected in target.parents:
            raise ValueError('Staging must be outside the application and source data directories')
    target.mkdir(mode=0o700, parents=True, exist_ok=False)
    return target


def structural_pass(source, spool, report):
    lines = []
    digest = hashlib.sha256()
    header_seen = terminal = False
    preamble = []
    with Path(source).open('rb') as raw, spool.open('w', newline='', encoding='utf-8') as out:
        writer = csv.writer(out, lineterminator='\n')
        writer.writerow(RAW_FIELDS)
        for number, binary in enumerate(raw, 1):
            digest.update(binary)
            try:
                text = binary.decode('utf-8-sig' if number == 1 else 'utf-8').rstrip('\r\n')
            except UnicodeDecodeError:
                raise Rejected('invalid_utf8', number) from None
            if terminal:
                raise Rejected('content_after_terminal_marker', number)
            if not header_seen:
                if text.split('|') == RAW_FIELDS:
                    if (len(preamble) != 5 or preamble[0] != '-' * 44
                        or preamble[1] != '----- 311 Public Data D365 - YTD - 2025 ----'
                        or preamble[2] != '-' * 44 or preamble[4] != '-' * 44
                        or not re.fullmatch(r'Extract date-time: \[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d+)?\]', preamble[3])):
                        raise Rejected('unexpected_preamble', number)
                    header_seen = True
                else:
                    preamble.append(text)
                    if len(preamble) > 5:
                        raise Rejected('missing_or_changed_header', number)
                continue
            if text == '\x1a':
                terminal = True
                report['terminal_markers'] += 1
                continue
            if not text.strip():
                report['blank_lines'] += 1
                continue
            if '\x1a' in text:
                raise Rejected('embedded_terminal_marker', number)
            row = text.split('|')  # Original export disables CSV quoting.
            if row == RAW_FIELDS:
                report['repeated_headers'] += 1
                continue
            if len(row) != len(RAW_FIELDS):
                raise Rejected('wrong_field_count', number)
            writer.writerow(row)
            lines.append(number)
        if not header_seen:
            raise Rejected('missing_header')
        if not lines:
            raise Rejected('no_data_records')
    report['raw_sha256'] = digest.hexdigest()
    report['input_records'] = len(lines)
    return lines


def clean(spool, lines, report):
    # Repeated source headers caused notebook columns to be textual. Freeze that
    # behavior so numeric-looking IDs and coordinates never undergo inference.
    frame = pd.read_csv(spool, dtype=str, keep_default_na=False, na_values=NULLS)
    for field in ('365 Case Number', 'Case Number'):
        missing = frame[field].isna()
        if missing.any():
            raise Rejected('missing_identifier', lines[missing.idxmax()], field)
    for field in DATE_FIELDS:
        original = frame[field]
        aware = original.fillna('').str.contains(r'(?:Z|[+-]\d{2}:?\d{2})$', regex=True)
        if aware.any():
            raise Rejected('timezone_unsupported', lines[aware.idxmax()], field)
        parsed = pd.to_datetime(original, format='ISO8601', errors='coerce')
        invalid = original.notna() & parsed.isna()
        if invalid.any():
            if field != 'Closed Date':
                raise Rejected('invalid_timestamp', lines[invalid.idxmax()], field)
            for index in frame.index[invalid]:
                report['normalizations'].append({'reason': 'invalid_closure_to_null', 'line': lines[index], 'field': field})
        frame[field] = parsed
    created = frame['Created Date Local']
    bad = created.isna() | ~created.dt.year.eq(2025)
    if bad.any():
        raise Rejected('missing_or_out_of_period_creation', lines[bad.idxmax()], 'Created Date Local')
    placeholder = frame['SLA Start Time'].eq(pd.Timestamp('1900-01-01'))
    report['sla_placeholders'] = int(placeholder.sum())
    frame.loc[placeholder, 'SLA Start Time'] = pd.NaT
    hours = (frame['Closed Date'] - created).dt.total_seconds() / 3600
    frame['resolution_hours'] = hours.mask(hours < 0)
    frame['created_month'] = created.dt.to_period('M')
    duplicates = frame.duplicated(keep='first')
    report['exact_duplicates_removed'] = int(duplicates.sum())
    report['duplicate_lines'] = [lines[i] for i in frame.index[duplicates]]
    frame = frame.loc[~duplicates].copy()
    created = frame['Created Date Local']
    frame['Created Month'] = created.dt.to_period('M').dt.to_timestamp()
    # Fixed English names avoid locale-dependent output.
    months = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')
    frame['Created Month Label'] = created.map(lambda value: f'{months[value.month - 1]} {value.year}')
    frame['Resolution Hours'] = frame['resolution_hours']
    report['output_records'] = len(frame)
    report['columns'] = list(frame.columns)
    return frame


def adapt(source, staging_dir=None):
    if pd.__version__ != '3.0.6':
        raise RuntimeError('Compatibility adapter requires pandas==3.0.6; see ingestion/requirements.txt')
    source = Path(source).resolve(strict=True)
    stage = new_stage(source, staging_dir)
    report = {'adapter': 'local-d365-2025-v1', 'pandas': pd.__version__, 'status': 'RUNNING',
              'repeated_headers': 0, 'terminal_markers': 0, 'blank_lines': 0,
              'normalizations': [], 'rejections': []}
    spool, candidate = stage / 'validated-source.csv', stage / 'candidate.csv'
    partial = stage / 'candidate.csv.part'
    try:
        lines = structural_pass(source, spool, report)
        frame = clean(spool, lines, report)
        frame.to_csv(partial, index=False, date_format='%Y-%m-%d %H:%M:%S', lineterminator='\n')
        partial.rename(candidate)
        report['candidate_sha256'] = sha256(candidate)
        report['status'] = 'PASS'
    except (Rejected, OSError, ValueError) as error:
        report['status'] = 'FAIL'
        report['rejections'].append(error.issue if isinstance(error, Rejected) else {'reason': type(error).__name__})
        candidate.unlink(missing_ok=True)
        raise
    finally:
        spool.unlink(missing_ok=True)
        partial.unlink(missing_ok=True)
        (stage / 'adapter-report.json').write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    return stage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--staging-dir', type=Path, help='New directory outside application/source directories')
    args = parser.parse_args()
    try:
        stage = adapt(args.source, args.staging_dir)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f'Adapter rejected input: {error}\n')
    print(f'Staging only: {stage}')


if __name__ == '__main__':
    main()
