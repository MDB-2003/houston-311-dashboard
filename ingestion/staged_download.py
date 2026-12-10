"""Phase 2: pinned official download, validation and comparison; never publish."""
import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
import time
from collections import Counter
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

from ingestion.local_adapter import ROOT, RAW_FIELDS, Rejected, adapt, sha256
from ingestion.compare import compare

INDEX = 'https://www.houstontx.gov/311/servicerequestdata.html'
SOURCE = 'https://hfdapp.houstontx.gov/311/311-CRIS-Public-Data-Extract-D365-YTD-compressed-2025.txt'
MAX_BYTES = 1024 ** 3
SAFE_HEADERS = ('content-type', 'content-length', 'content-range', 'etag', 'last-modified', 'date', 'accept-ranges', 'retry-after', 'content-encoding')


class DownloadError(Exception):
    def __init__(self, reason, retry=False):
        self.reason, self.retry = reason, retry
        super().__init__(reason)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class CurlTransport:
    """System TLS trust, no curl config, redirects, credentials or shell interpolation."""
    def fetch(self, url, target, *, limit, byte_range=None, condition=None):
        if url not in (INDEX, SOURCE):
            raise DownloadError('unapproved_source_url')
        headers_path = target.with_suffix('.headers.part')
        command = ['curl', '-q', '--silent', '--show-error', '--proto', '=https',
                   '--connect-timeout', '20', '--max-time', '600',
                   '--speed-time', '60', '--speed-limit', '1024',
                   '--max-filesize', str(limit), '--header', 'Accept-Encoding: identity',
                   '--dump-header', str(headers_path), '--output', str(target)]
        if byte_range:
            command += ['--range', byte_range]
        if condition:
            command += ['--header', condition]
        command.append(url)
        try:
            try:
                result = subprocess.run(command, capture_output=True, timeout=615, check=False)
            except subprocess.TimeoutExpired:
                raise DownloadError('total_timeout', retry=True) from None
            except OSError:
                raise DownloadError('curl_unavailable') from None
            if result.returncode:
                # Never echo stderr, environment, proxy configuration or response body.
                reason = 'timeout' if result.returncode == 28 else f'transport_exit_{result.returncode}'
                raise DownloadError(reason, retry=result.returncode in (5, 6, 7, 18, 28, 52, 56))
            raw = headers_path.read_text(encoding='iso-8859-1')
            status, headers = None, {}
            for line in raw.splitlines():
                if line.startswith('HTTP/'):
                    status = int(line.split()[1]); headers = {}
                elif ':' in line:
                    key, value = line.split(':', 1)
                    if key.lower() in SAFE_HEADERS:
                        headers[key.lower()] = value.strip()
            if status is None:
                raise DownloadError('missing_http_status')
            return status, headers
        finally:
            headers_path.unlink(missing_ok=True)


def request(transport, url, target, report, phase, *, limit, expected=200,
            byte_range=None, condition=None, sleep=time.sleep):
    for attempt in range(1, 4):
        retry_delay = 2 ** (attempt - 1)
        try:
            target.unlink(missing_ok=True)
            status, headers = transport.fetch(url, target, limit=limit, byte_range=byte_range, condition=condition)
            headers = {k.lower(): v for k, v in headers.items() if k.lower() in SAFE_HEADERS}
            report['requests'].append({'phase': phase, 'attempt': attempt, 'http_status': status, 'headers': headers})
            if status != expected:
                retry_after = headers.get('retry-after', '')
                if retry_after.isdigit():
                    if int(retry_after) > 60:
                        raise DownloadError('retry_after_exceeds_budget')
                    retry_delay = int(retry_after)
                elif retry_after:
                    # Do not guess a server-specified date delay or retry too early.
                    raise DownloadError('retry_after_requires_later_manual_run')
                raise DownloadError(f'http_{status}', retry=status in (408, 429, 500, 502, 503, 504))
            size = target.stat().st_size
            if size == 0:
                raise DownloadError('empty_download')
            if size > limit:
                raise DownloadError('size_limit_exceeded')
            length = headers.get('content-length')
            if length is not None and (not length.isdigit() or int(length) != size):
                raise DownloadError('content_length_mismatch')
            if headers.get('content-encoding', 'identity').lower() != 'identity':
                raise DownloadError('unexpected_content_encoding')
            return headers
        except DownloadError as error:
            target.unlink(missing_ok=True)
            report['failures'].append({'phase': phase, 'attempt': attempt, 'reason': error.reason})
            if not error.retry or attempt == 3:
                raise
            sleep(retry_delay)
    raise AssertionError('unreachable')


class Links(HTMLParser):
    def __init__(self):
        super().__init__(); self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.links.extend(urljoin(INDEX, value) for key, value in attrs if key == 'href' and value)


def verify_prefix(path, headers, report):
    if headers.get('content-type', '').split(';')[0].strip().lower() != 'text/plain':
        raise DownloadError('unexpected_content_type')
    with path.open('rb') as handle:
        prefix = handle.read(8192)
    try:
        lines = prefix.decode('utf-8-sig').splitlines()
    except UnicodeDecodeError:
        # Only the ASCII preamble/header is needed; avoid a truncated multibyte row.
        try:
            lines = b'\n'.join(prefix.split(b'\n')[:6]).decode('utf-8-sig').splitlines()
        except UnicodeDecodeError:
            raise DownloadError('invalid_prefix_encoding') from None
    if len(lines) < 6 or lines[0] != '-' * 44 or lines[1] != '----- 311 Public Data D365 - YTD - 2025 ----' or lines[2] != '-' * 44 or lines[4] != '-' * 44:
        raise DownloadError('unexpected_export_preamble')
    if not re.fullmatch(r'Extract date-time: \[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d+)?\]', lines[3]):
        raise DownloadError('unexpected_extract_timestamp')
    fields = lines[5].split('|')
    report['schema'] = {'expected_columns': len(RAW_FIELDS), 'observed_columns': len(fields),
                        'exact_match': fields == RAW_FIELDS}
    if fields != RAW_FIELDS:
        raise DownloadError('schema_differs_stop_for_review')
    report['source_extract_label'] = lines[3]


def change_findings(candidate, trusted):
    """Multiset comparison preserves duplicate observations and ignores row order."""
    def inventory(path):
        counts = Counter()
        with path.open(newline='') as handle:
            for row in csv.DictReader(handle):
                row.pop('Extract Date', None)
                fingerprint = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).digest()
                counts[fingerprint] += 1
        return counts
    old, new = inventory(trusted), inventory(candidate)
    return {'basis': 'All CSV columns except Extract Date; multiset, not case-number upsert',
            'unchanged_observations': sum((old & new).values()),
            'removed_or_changed_observations': sum((old - new).values()),
            'added_or_changed_observations': sum((new - old).values())}


def run(staging_dir, transport=None, sleep=time.sleep):
    stage = Path(staging_dir).resolve()
    for protected in (ROOT, ROOT.parent / 'data'):
        if stage == protected or protected in stage.parents:
            raise ValueError('Staging must be outside application and trusted data directories')
    stage.mkdir(mode=0o700, parents=True, exist_ok=False)
    raw_dir = stage / 'raw'; raw_dir.mkdir(mode=0o700)
    transport = transport or CurlTransport()
    report = {'status': 'RUNNING', 'source_url': SOURCE, 'official_index': INDEX,
              'started_at_utc': utc_now(), 'requests': [], 'failures': [], 'published': False}
    index, sample, partial = [raw_dir / name for name in ('index.part', 'sample.part', 'export.part')]
    downloaded = raw_dir / 'downloaded.txt'
    try:
        headers = request(transport, INDEX, index, report, 'official_index', limit=2 ** 20, sleep=sleep)
        if headers.get('content-type', '').split(';')[0].strip().lower() != 'text/html':
            raise DownloadError('unexpected_index_content_type')
        links = Links(); links.feed(index.read_text(encoding='utf-8'))
        if SOURCE not in links.links:
            raise DownloadError('official_link_not_found')
        report['official_link_verified'] = True
        probe = request(transport, SOURCE, sample, report, 'preflight', limit=65536,
                        expected=206, byte_range='0-4095', sleep=sleep)
        verify_prefix(sample, probe, report)
        match = re.fullmatch(r'bytes 0-(\d+)/(\d+)', probe.get('content-range', ''))
        if not match or int(match[1]) + 1 != sample.stat().st_size:
            raise DownloadError('invalid_content_range')
        expected_size = int(match[2])
        if not 0 < expected_size <= MAX_BYTES:
            raise DownloadError('size_limit_exceeded')
        etag = probe.get('etag')
        condition = f'If-Match: {etag}' if etag and not etag.startswith('W/') else None
        if condition is None and probe.get('last-modified'):
            condition = f"If-Unmodified-Since: {probe['last-modified']}"
        headers = request(transport, SOURCE, partial, report, 'full_download',
                          limit=MAX_BYTES, condition=condition, sleep=sleep)
        for key in ('etag', 'last-modified'):
            if probe.get(key) and headers.get(key) != probe[key]:
                raise DownloadError('source_changed_during_download')
        if partial.stat().st_size != expected_size:
            raise DownloadError('preflight_size_mismatch')
        verify_prefix(partial, headers, report)
        report.update(downloaded_at_utc=utc_now(), file_size=partial.stat().st_size,
                      raw_sha256=sha256(partial), http_metadata=headers)
        with partial.open('rb') as handle:
            os.fsync(handle.fileno())
        partial.rename(downloaded)  # Only complete, transport-validated bytes get this name.
        report['transport_validated'] = True
        cleaned = adapt(downloaded, stage / 'cleaned')  # Unmodified Phase 1 adapter.
        adapter = json.loads((cleaned / 'adapter-report.json').read_text())
        report['adapter'] = adapter
        trusted = ROOT.parent / 'data/houston_311_2025_cleaned.csv'
        comparison = compare(cleaned / 'candidate.csv', trusted, ROOT / 'src/data/summary.json', ROOT / 'public/data/analytics.json')
        report['comparison_checks'] = comparison['checks']
        if not comparison['checks']['published_summary_reconciles'] or not comparison['checks']['trusted_csv_hash_matches_summary']:
            raise DownloadError('trusted_baseline_inconsistent')
        report['change_findings'] = change_findings(cleaned / 'candidate.csv', trusted)
        report['status'] = 'VALIDATED_IDENTICAL' if comparison['verdict'] == 'PASS' else 'VALIDATED_WITH_DIFFERENCES'
    except BaseException as error:
        report['status'] = 'FAILED'
        report['error'] = error.reason if isinstance(error, DownloadError) else (error.issue if isinstance(error, Rejected) else type(error).__name__)
        adapter_path = stage / 'cleaned/adapter-report.json'
        if adapter_path.exists():
            report['adapter'] = json.loads(adapter_path.read_text())
        raise
    finally:
        for path in (index, sample, partial):
            path.unlink(missing_ok=True)
        report['finished_at_utc'] = utc_now()
        manifest = stage / 'download-report.json.part'
        manifest.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
        manifest.replace(stage / 'download-report.json')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--staging-dir', required=True, type=Path)
    args = parser.parse_args()
    try:
        report = run(args.staging_dir)
    except (DownloadError, Rejected, OSError, ValueError, RuntimeError) as error:
        reason = error.reason if isinstance(error, DownloadError) else (str(error) if isinstance(error, Rejected) else type(error).__name__)
        parser.exit(1, f'Staged workflow failed: {reason}. Inspect download-report.json in the requested staging directory.\n')
    print(json.dumps({'status': report['status'], 'staging_dir': str(args.staging_dir.resolve()), 'published': False}))


if __name__ == '__main__':
    main()
