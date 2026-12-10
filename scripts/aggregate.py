"""Build anonymous 2025 summaries and publish matching, versioned snapshots."""
import argparse
import csv
import hashlib
import json
import os
import statistics
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path

MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')
REQUIRED = {'Case Number', 'Created Date Local', 'Closed Date', 'Resolve By Time',
            'Extract Date', 'Department', 'Incident Case Type', 'Status', 'Channel'}
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def date(value):
    """No timezone conversion: preserve the existing naive local-time convention."""
    try:
        result = datetime.fromisoformat(value)
    except ValueError:
        return None
    if result.tzinfo is not None:
        raise ValueError('Timezone-aware timestamps are unsupported; no conversion is applied.')
    return result


def build_snapshot(source):
    source = Path(source)
    # Hash the exact bytes parsed, rather than reopening a possibly changed source.
    digest = hashlib.sha256()
    def decoded_lines():
        with source.open('rb') as handle:
            for index, line in enumerate(handle):
                digest.update(line)
                yield line.decode('utf-8-sig' if index == 0 else 'utf-8')
    reader = csv.DictReader(decoded_lines())
    if not reader.fieldnames or not REQUIRED.issubset(reader.fieldnames):
        raise ValueError(f'Missing required CSV columns: {sorted(REQUIRED - set(reader.fieldnames or []))}')
    cube = {}
    resolution_hours = {}
    ids = Counter()
    hours = []
    maps = [Counter() for _ in range(5)]
    missing = negative = 0
    for line, row in enumerate(reader, start=2):
        if any(row.get(key) is None for key in REQUIRED):
            raise ValueError(f'CSV row {line}: incomplete record.')
        try:
            created = date(row['Created Date Local'])
            closed = date(row['Closed Date'])
            deadline = date(row['Resolve By Time'])
            extracted = date(row['Extract Date'])
        except ValueError as error:
            raise ValueError(f'CSV row {line}: {error}') from error
        if created is None:
            raise ValueError(f'CSV row {line}: missing or invalid Created Date Local.')
        if not datetime(2025, 1, 1) <= created < datetime(2026, 1, 1):
            raise ValueError(f'CSV row {line}: creation date {created.isoformat()} is outside expected period 2025-01-01 through 2025-12-31.')
        key = (MONTHS[created.month - 1], row['Department'] or 'Unknown',
               row['Incident Case Type'] or 'Unknown', row['Status'] or 'Unknown',
               row['Channel'] or 'Unknown')
        group = cube.setdefault(key, [0] * 10)
        samples = resolution_hours.setdefault(key, [])
        group[0] += 1
        group[1] += not bool(row['Closed Date'])
        missing += not bool(row['Closed Date'])
        group[2] += key[3] == 'Routed' and not row['Closed Date'] and deadline is not None and extracted is not None and deadline < extracted
        if closed is not None:
            duration = (closed - created).total_seconds() / 3600
            if duration >= 0:
                hours.append(duration)
                samples.append(duration)
                group[3] += 1
                bucket = 0 if duration < 24 else 1 if duration < 72 else 2 if duration < 168 else 3 if duration < 720 else 4
                group[4 + bucket] += 1
            else:
                negative += 1
                group[9] += 1
        if row['Case Number']:
            ids[row['Case Number']] += 1
        for counts, value in zip(maps, key):
            counts[value] += 1
    if not hours:
        raise ValueError('No valid nonnegative resolution intervals; cannot publish the required median.')
    months, departments, incidents, statuses, channels = maps
    meta = {
        'records': sum(months.values()), 'columns': len(reader.fieldnames),
        'uniqueCases': len(ids), 'repeatedCaseIds': sum(v > 1 for v in ids.values()),
        'missingClosure': missing, 'validResolution': len(hours), 'negativeResolution': negative,
        'medianHours': statistics.median(hours), 'months': dict(months), 'incidents': dict(incidents),
        'departments': dict(departments), 'channels': dict(channels), 'statuses': dict(statuses),
        'source': source.name, 'sha256': digest.hexdigest(),
    }
    checks = {
        'records': (meta['records'], 445475), 'columns': (meta['columns'], 54),
        'uniqueCases': (len(ids), 445428), 'repeatedCaseIds': (meta['repeatedCaseIds'], 47),
        'June': (months['Jun'], 45538), 'November': (months['Nov'], 28623),
        'Missed Garbage Pickup': (incidents['Missed Garbage Pickup'], 39289),
        'Public Works': (departments['Public Works'], 204586),
        'Solid Waste Management': (departments['Solid Waste Management'], 192311),
        'Phone': (channels['Phone'], 315793), 'Service Completed': (statuses['Service Completed'], 390698),
        'missingClosure': (missing, 30238),
    }
    meta['reconciliation'] = {key: {'actual': a, 'supplied': b, 'matches': a == b} for key, (a, b) in checks.items()}
    # Append unrounded record-level intervals; existing dimensions/counts retain their indices.
    rows = [list(key) + counts + [resolution_hours[key]] for key, counts in cube.items()]
    # Content version includes generated results, not only the CSV hash.
    identity = json.dumps({'meta': meta, 'rows': rows}, sort_keys=True, separators=(',', ':'))
    meta['snapshotId'] = hashlib.sha256(identity.encode()).hexdigest()
    return {'meta': meta, 'rows': rows}


def stage(path, content):
    """Write and flush a sibling temporary file before any published replacement."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f'.{path.name}.', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
    return Path(name)


def publish_snapshot(snapshot, root=PROJECT_ROOT):
    root = Path(root)
    payload = json.dumps(snapshot, separators=(',', ':')).encode()
    version = root / 'public/data/snapshots' / f"{snapshot['meta']['snapshotId']}.json"
    alias = root / 'public/data/analytics.json'
    summary = root / 'src/data/summary.json'
    outputs = [(version, payload), (alias, payload),
               (summary, json.dumps(snapshot['meta'], indent=2).encode())]
    staged, backups, replaced = {}, {}, []
    try:
        for path, content in outputs:
            backups[path] = stage(path, path.read_bytes()) if path.exists() else None
            staged[path] = stage(path, content)
        # Immutable version first, compatibility alias second, manifest/summary last.
        # Old builds keep requesting their old version even across an interrupted publish.
        for path, _ in outputs:
            os.replace(staged[path], path)
            replaced.append(path)
    except BaseException:
        for path in reversed(replaced):
            if backups[path] is None:
                path.unlink(missing_ok=True)
            else:
                os.replace(backups[path], path)
        raise
    finally:
        for path in [*staged.values(), *(p for p in backups.values() if p is not None)]:
            path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', nargs='?', type=Path, default=PROJECT_ROOT.parent / 'data/houston_311_2025_cleaned.csv')
    args = parser.parse_args()
    try:
        snapshot = build_snapshot(args.source)
        publish_snapshot(snapshot)
    except (ValueError, OSError) as error:
        parser.exit(1, f'Aggregation failed: {error}\n')
    print(json.dumps({'records': snapshot['meta']['records'], 'groups': len(snapshot['rows']),
                      'snapshotId': snapshot['meta']['snapshotId']}, indent=2))


if __name__ == '__main__':
    main()
