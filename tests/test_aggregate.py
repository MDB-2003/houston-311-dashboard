import csv
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('pipeline', ROOT / 'scripts/aggregate.py')
pipeline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pipeline)
FIXTURE = ROOT / 'tests/fixtures/requests.csv'


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def altered(self, **changes):
        with FIXTURE.open() as handle:
            reader = csv.DictReader(handle)
            fields = reader.fieldnames
            rows = list(reader)
        rows[0].update(changes)
        path = self.root / 'input.csv'
        with path.open('w', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        return path

    def test_known_totals_duplicates_and_resolution(self):
        data = pipeline.build_snapshot(FIXTURE)
        meta, rows = data['meta'], data['rows']
        self.assertEqual(meta['records'], 8)
        self.assertEqual(meta['months'], {'Jan': 2, 'Feb': 2, 'Mar': 3, 'Dec': 1})
        self.assertEqual(meta['departments'], {'A': 4, 'B': 4})
        self.assertEqual(meta['incidents'], {'Leak': 4, 'Trash': 4})
        self.assertEqual(meta['statuses'], {'Service Completed': 7, 'Routed': 1})
        self.assertEqual(meta['channels'], {'Phone': 5, 'Portal': 3})
        self.assertEqual((meta['uniqueCases'], meta['repeatedCaseIds']), (7, 1))
        self.assertEqual((meta['validResolution'], meta['negativeResolution'], meta['missingClosure']), (6, 1, 1))
        self.assertEqual(meta['medianHours'], 48)
        self.assertEqual([sum(r[i] for r in rows) for i in range(9, 14)], [1, 2, 1, 1, 1])
        self.assertEqual(sum(r[7] for r in rows), 1)
        for row in rows:
            self.assertEqual(sum(row[9:14]), row[8])
            self.assertEqual(len(row[15]), row[8])
        self.assertEqual(sorted(h for row in rows for h in row[15]), [0, 24, 24, 72, 168, 720])

    def test_samples_preserve_subsecond_intervals_without_rounding(self):
        snapshot = pipeline.build_snapshot(self.altered(**{'Closed Date': '2025-01-01 00:00:00.123456'}))
        samples = [h for row in snapshot['rows'] for h in row[15]]
        self.assertIn(0.123456 / 3600, samples)
        self.assertEqual(len(samples), snapshot['meta']['validResolution'])

    def test_invalid_closure_is_absent_from_record_samples(self):
        snapshot = pipeline.build_snapshot(self.altered(**{'Closed Date': 'invalid'}))
        samples = sorted(h for row in snapshot['rows'] for h in row[15])
        self.assertEqual(samples, [24, 24, 72, 168, 720])

    def test_period_and_creation_date_validation(self):
        for value in ['2024-12-31 23:59:59', '2026-01-01 00:00:00', '', 'bad date']:
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'CSV row 2:'):
                pipeline.build_snapshot(self.altered(**{'Created Date Local': value}))

    def test_exact_period_boundaries_and_later_closure(self):
        data = pipeline.build_snapshot(self.altered(**{'Created Date Local': '2025-12-31 23:59:59', 'Closed Date': '2026-01-01 00:00:00'}))
        self.assertEqual(data['meta']['records'], 8)
        self.assertEqual(data['meta']['validResolution'], 6)

    def test_invalid_input_never_reaches_publication(self):
        source = self.altered(**{'Created Date Local': '2026-01-01'})
        with patch('sys.argv', ['aggregate.py', str(source)]), patch.object(pipeline, 'publish_snapshot') as publish:
            with self.assertRaises(SystemExit) as error:
                pipeline.main()
            self.assertEqual(error.exception.code, 1)
            publish.assert_not_called()

    def test_no_usable_resolution_intervals_fails_without_inventing_median(self):
        source = self.root / 'no-durations.csv'
        header = FIXTURE.read_text().splitlines()[0]
        source.write_text(header + '\nx,2025-01-01,,,,A,Leak,Routed,Phone\n')
        with self.assertRaisesRegex(ValueError, 'No valid nonnegative resolution'):
            pipeline.build_snapshot(source)

    def test_timezone_offsets_are_rejected_not_converted(self):
        with self.assertRaisesRegex(ValueError, 'Timezone-aware'):
            pipeline.build_snapshot(self.altered(**{'Closed Date': '2025-01-01T00:00:00+00:00'}))

    def test_invalid_closure_excluded_but_not_counted_as_missing(self):
        meta = pipeline.build_snapshot(self.altered(**{'Closed Date': 'invalid'}))['meta']
        self.assertEqual(meta['validResolution'], 5)
        self.assertEqual(meta['missingClosure'], 1)

    def test_empty_file_and_missing_columns_fail_clearly(self):
        for text in ['', 'Case Number\n1\n', FIXTURE.read_text().splitlines()[0] + '\n']:
            path = self.root / 'empty.csv'
            path.write_text(text)
            with self.assertRaises(ValueError):
                pipeline.build_snapshot(path)

    def test_published_snapshots_reconcile(self):
        data = pipeline.build_snapshot(FIXTURE)
        pipeline.publish_snapshot(data, self.root)
        alias = json.loads((self.root / 'public/data/analytics.json').read_text())
        summary = json.loads((self.root / 'src/data/summary.json').read_text())
        version = json.loads((self.root / f"public/data/snapshots/{summary['snapshotId']}.json").read_text())
        self.assertEqual(alias, version)
        self.assertEqual(summary, alias['meta'])
        self.assertEqual(summary['records'], sum(r[5] for r in alias['rows']))
        self.assertEqual(summary['validResolution'], sum(r[8] for r in alias['rows']))
        self.assertEqual(summary['missingClosure'], sum(r[6] for r in alias['rows']))

    def test_failed_publish_restores_all_prior_files(self):
        old = pipeline.build_snapshot(FIXTURE)
        pipeline.publish_snapshot(old, self.root)
        new = pipeline.build_snapshot(self.altered(Department='C'))
        before = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*.json')}
        real_replace = pipeline.os.replace
        for fail_at in [1, 2, 3]:
            calls = 0
            def fail_once(src, dst):
                nonlocal calls
                calls += 1
                if calls == fail_at:
                    raise OSError('simulated publication failure')
                return real_replace(src, dst)
            with self.subTest(fail_at=fail_at), patch.object(pipeline.os, 'replace', side_effect=fail_once):
                with self.assertRaises(OSError):
                    pipeline.publish_snapshot(new, self.root)
            after = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*.json')}
            self.assertEqual(before, after)
            self.assertFalse(list(self.root.rglob('.*.json.*')))

    def test_staging_failure_leaves_outputs_untouched(self):
        data = pipeline.build_snapshot(FIXTURE)
        pipeline.publish_snapshot(data, self.root)
        before = {p: p.read_bytes() for p in self.root.rglob('*.json')}
        with patch.object(pipeline, 'stage', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                pipeline.publish_snapshot(data, self.root)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob('*.json')})

    def test_old_versions_retained_and_identity_changes(self):
        old = pipeline.build_snapshot(FIXTURE)
        new = pipeline.build_snapshot(self.altered(Department='C'))
        self.assertNotEqual(old['meta']['snapshotId'], new['meta']['snapshotId'])
        for snapshot in [old, new]:
            pipeline.publish_snapshot(snapshot, self.root)
        self.assertTrue((self.root / f"public/data/snapshots/{old['meta']['snapshotId']}.json").exists())
        self.assertEqual(json.loads((self.root / 'src/data/summary.json').read_text()), new['meta'])


if __name__ == '__main__':
    unittest.main()
