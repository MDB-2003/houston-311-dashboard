"""Read-only comparison; writes a new report only beside a staged candidate."""
import argparse
import csv
import json
from collections import Counter
from itertools import zip_longest
from pathlib import Path

from ingestion.local_adapter import ROOT, DATE_FIELDS, sha256
from scripts.aggregate import build_snapshot


def profile(path):
    nulls = Counter()
    ranges = {}
    identifiers = [Counter(), Counter(), Counter()]
    fingerprints = set()
    duplicates = count = 0
    with Path(path).open(newline='') as handle:
        reader = csv.DictReader(handle)
        columns = reader.fieldnames
        for row in reader:
            count += 1
            for name, value in row.items():
                nulls[name] += value == ''
            for name in DATE_FIELDS:
                value = row[name]
                if value:
                    low, high = ranges.get(name, (value, value))
                    ranges[name] = [min(low, value), max(high, value)]
            for counter, value in zip(identifiers, [row['Case Number'], row['365 Case Number'],
                                                   (row['365 Case Number'], row['Case Number'])]):
                counter[value] += 1
            # Hash for bounded memory; cell-by-cell comparison below is independent.
            import hashlib
            digest = hashlib.sha256(json.dumps(row, ensure_ascii=False).encode()).digest()
            duplicates += digest in fingerprints
            fingerprints.add(digest)
    return {'rows': count, 'columns': columns, 'null_counts': dict(nulls), 'date_ranges': ranges,
            'extra_exact_duplicates': duplicates,
            'identity_groups': [{'unique': len(c), 'repeated': sum(v > 1 for v in c.values())} for c in identifiers]}


def compare(candidate, trusted, summary, snapshot):
    candidate, trusted = Path(candidate).resolve(), Path(trusted).resolve()
    # Reports can never be written next to trusted/public inputs.
    for protected in [ROOT, ROOT.parent / 'data', trusted.parent]:
        if candidate == protected or protected in candidate.parents:
            raise ValueError('Candidate must be in an external staging directory')
    if not (candidate.parent / 'adapter-report.json').is_file():
        raise ValueError('Missing staging adapter report')
    differences = Counter()
    examples = []
    with candidate.open(newline='') as a, trusted.open(newline='') as b:
        left, right = csv.reader(a), csv.reader(b)
        columns = next(left)
        schema_equal = columns == next(right)
        for index, (x, y) in enumerate(zip_longest(left, right), 2):
            if x != y:
                if x is None or y is None:
                    differences['row_count'] += 1
                else:
                    for i, (v, w) in enumerate(zip_longest(x, y)):
                        if v != w:
                            field = columns[i] if i < len(columns) else 'extra_field'
                            differences[field] += 1
                            if len(examples) < 10:
                                examples.append({'csv_line': index, 'field': field})
    candidate_profile, trusted_profile = profile(candidate), profile(trusted)
    derived = build_snapshot(candidate)  # Pure builder; NEVER call publish_snapshot/main.
    published = json.loads(Path(snapshot).read_text())
    expected = json.loads(Path(summary).read_text())
    # Provenance necessarily differs for a differently named candidate file.
    provenance = {'source', 'sha256', 'snapshotId'}
    meta_equal = {k:v for k,v in derived['meta'].items() if k not in provenance} == {
        k:v for k,v in expected.items() if k not in provenance}
    checks = {'schema_equal': schema_equal, 'all_cells_equal': not differences,
              'profiles_equal': candidate_profile == trusted_profile,
              'analytics_metadata_equal_except_provenance': meta_equal,
              'every_cube_row_and_duration_equal': derived['rows'] == published['rows'],
              'published_summary_reconciles': published['meta'] == expected,
              'trusted_csv_hash_matches_summary': sha256(trusted) == expected['sha256']}
    report = {'verdict': 'PASS' if all(checks.values()) else 'FAIL', 'checks': checks,
              'cell_differences_by_column': dict(differences), 'difference_locations': examples,
              'candidate_profile': candidate_profile, 'trusted_profile': trusted_profile,
              'candidate_sha256': sha256(candidate), 'trusted_sha256': sha256(trusted),
              'candidate_metrics': derived['meta'], 'trusted_metrics': expected,
              'provenance_exclusions': sorted(provenance)}
    with (candidate.parent / 'comparison.json').open('x') as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
        handle.write('\n')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--trusted', type=Path, default=ROOT.parent / 'data/houston_311_2025_cleaned.csv')
    parser.add_argument('--summary', type=Path, default=ROOT / 'src/data/summary.json')
    parser.add_argument('--snapshot', type=Path, default=ROOT / 'public/data/analytics.json')
    args = parser.parse_args()
    report = compare(args.candidate, args.trusted, args.summary, args.snapshot)
    print(json.dumps({'verdict': report['verdict'], 'checks': report['checks'],
                      'cell_differences_by_column': report['cell_differences_by_column']}, indent=2))
    raise SystemExit(0 if report['verdict'] == 'PASS' else 1)


if __name__ == '__main__':
    main()
