"""Read-only calculations over the SAME versioned snapshot as the dashboard."""
import hashlib
import json
import math
import re
import statistics
from collections import Counter
from pathlib import Path
from .models import QueryPlan, ResultItem

ROOT = Path(__file__).resolve().parents[2]
DIMENSIONS = {'month': 0, 'department': 1, 'incident': 2, 'status': 3, 'channel': 4}


class Analytics:
    def __init__(self, snapshot):
        self.meta = snapshot['meta']
        self.rows = snapshot['rows']
        for row in self.rows:
            if (not isinstance(row, list) or len(row) != 16
                or not all(isinstance(v, str) for v in row[:5])
                or not all(type(v) is int and v >= 0 for v in row[5:15])
                or not isinstance(row[15], list) or len(row[15]) != row[8]
                or not all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in row[15])
                or sum(row[9:14]) != row[8]):
                raise ValueError('Invalid snapshot row')
        if sum(r[5] for r in self.rows) != self.meta['records']:
            raise ValueError('Snapshot totals do not reconcile')
        if sum(r[8] for r in self.rows) != self.meta['validResolution']:
            raise ValueError('Snapshot resolution counts do not reconcile')
        self.catalog = {key: sorted({r[index] for r in self.rows}) for key, index in DIMENSIONS.items()}

    @classmethod
    def load(cls, root=ROOT):
        summary = json.loads((root / 'src/data/summary.json').read_text())
        version = summary.get('snapshotId', '')
        if not re.fullmatch(r'[a-f0-9]{64}', version):
            raise ValueError('Invalid snapshot ID')
        snapshot = json.loads((root / f'public/data/snapshots/{version}.json').read_text())
        if snapshot['meta'] != summary:
            raise ValueError('Snapshot and summary mismatch')
        meta = {k: v for k, v in summary.items() if k != 'snapshotId'}
        identity = json.dumps({'meta': meta, 'rows': snapshot['rows']}, sort_keys=True, separators=(',', ':'))
        if hashlib.sha256(identity.encode()).hexdigest() != version:
            raise ValueError('Snapshot content checksum mismatch')
        return cls(snapshot)

    def calculate(self, plan: QueryPlan):
        for key, value in plan.filters.model_dump().items():
            if value is not None and value not in self.catalog[key]:
                raise ValueError(f'Unsupported {key} filter')
        if plan.operation == 'breakdown' and plan.dimension is None:
            raise ValueError('A breakdown requires a dimension')
        rows = [r for r in self.rows if all(value is None or r[DIMENSIONS[key]] == value
                for key, value in plan.filters.model_dump().items())]
        total = sum(r[5] for r in rows)
        if plan.operation == 'count':
            return [ResultItem(label='Records', value=total)], total, 'SUM(record_count) after all explicit filters; duplicate case IDs retained.'
        if plan.operation == 'missing_closure':
            return [ResultItem(label='Missing closure dates', value=sum(r[6] for r in rows))], total, 'SUM(missing_closure_count) after all explicit filters; denominator = selected records.'
        if plan.operation == 'median_resolution':
            samples = [h for r in rows for h in r[15]]
            result = [ResultItem(label='Median resolution hours', value=statistics.median(samples))] if samples else []
            return result, len(samples), 'Exact median of individual (Closed Date - Created Date Local) hours; exclude missing/invalid and negative intervals, retain zero; no histogram approximation.'
        if plan.operation == 'breakdown':
            counts = Counter()
            for r in rows:
                counts[r[DIMENSIONS[plan.dimension]]] += r[5]
            items = sorted(counts.items(), key=lambda item: (item[1] if plan.order == 'asc' else -item[1], item[0]))[:plan.limit]
            return [ResultItem(label=label, value=value) for label, value in items], total, f'SUM(record_count) GROUP BY {plan.dimension}, order {plan.order}, limit {plan.limit}; denominator = all selected records, including groups outside the ranking.'
        raise ValueError('Unsupported analytical operation')
