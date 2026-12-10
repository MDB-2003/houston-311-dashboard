import csv
import json
import tempfile
import unittest
from pathlib import Path

from ingestion.local_adapter import RAW_FIELDS, ROOT, Rejected, adapt
from ingestion.compare import compare
from scripts.aggregate import build_snapshot

PREAMBLE = '\n'.join(['-' * 44, '----- 311 Public Data D365 - YTD - 2025 ----',
                      '-' * 44, 'Extract date-time: [2026-10-21 06:00:02.25]', '-' * 44]) + '\n'


def record(**changes):
    row = dict.fromkeys(RAW_FIELDS, '')
    row.update({'365 Case Number': '0001', 'Case Number': '0001',
                'Created Date Local': '2025-01-01 00:00:00.0000000',
                'Closed Date': '2025-01-02 00:00:00.000', 'Status': 'Service Completed',
                'Department': 'A', 'Incident Case Type': 'Water Leak', 'Channel': 'Phone'})
    row.update(changes)
    return '|'.join(row[k] for k in RAW_FIELDS)


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / 'input').mkdir()
        self.source = self.root / 'input/raw.txt'
        self.stage = self.root / 'run'

    def write(self, rows, header=None):
        self.source.write_text(PREAMBLE + (header or '|'.join(RAW_FIELDS)) + '\n' + '\n'.join(rows) + '\n')

    def run_adapter(self):
        adapt(self.source, self.stage)
        with (self.stage / 'candidate.csv').open() as f:
            rows = list(csv.DictReader(f))
        return rows, json.loads((self.stage / 'adapter-report.json').read_text())

    def rejected(self, reason):
        with self.assertRaisesRegex(Rejected, reason):
            adapt(self.source, self.stage)
        report = json.loads((self.stage / 'adapter-report.json').read_text())
        self.assertEqual(report['status'], 'FAIL')
        self.assertFalse((self.stage / 'candidate.csv').exists())
        self.assertFalse((self.stage / 'candidate.csv.part').exists())
        self.assertEqual(report['rejections'][0]['reason'], reason)

    def test_normal_schema_precision_ids_and_determinism(self):
        self.write([record()])
        rows, report = self.run_adapter()
        self.assertEqual(len(rows[0]), 54)
        self.assertEqual(rows[0]['Case Number'], '0001')
        self.assertEqual(rows[0]['Resolution Hours'], '24.0')
        self.assertEqual(rows[0]['Created Date Local'], '2025-01-01 00:00:00')
        self.assertEqual(rows[0]['created_month'], '2025-01-31 00:00:00')
        self.assertEqual(rows[0]['Created Month'], '2025-01-01 00:00:00')
        other = adapt(self.source, self.root / 'second')
        for name in ['candidate.csv', 'adapter-report.json']:
            self.assertEqual((self.stage / name).read_bytes(), (other / name).read_bytes())

    def test_headers_marker_blank_lines_and_exact_duplicates(self):
        self.write([record(), '|'.join(RAW_FIELDS), '', record(), '\x1a'])
        rows, report = self.run_adapter()
        self.assertEqual(len(rows), 1)
        for key in ['repeated_headers', 'terminal_markers', 'blank_lines', 'exact_duplicates_removed']:
            self.assertEqual(report[key], 1)
        self.assertEqual(report['duplicate_lines'], [10])

    def test_legitimate_repeated_ids_are_retained(self):
        self.write([record(), record(**{'Status': 'Routed', 'Closed Date': ''})])
        rows, report = self.run_adapter()
        self.assertEqual(len(rows), 2)
        self.assertEqual(report['exact_duplicates_removed'], 0)
        self.assertEqual(rows[1]['Resolution Hours'], '')

    def test_terminal_marker_in_middle_rejected(self):
        self.write([record(), '\x1a', record()])
        self.rejected('content_after_terminal_marker')

    def test_embedded_marker_rejected(self):
        self.write([record(**{'Title': 'bad\x1amarker'})])
        self.rejected('embedded_terminal_marker')

    def test_malformed_short_row_rejected(self):
        self.write([record(), 'short|row'])
        self.rejected('wrong_field_count')

    def test_embedded_pipe_is_not_silently_skipped(self):
        self.write([record(**{'Description': 'one|two'})])
        self.rejected('wrong_field_count')

    def test_missing_header_field_rejected(self):
        self.write([record()], '|'.join(RAW_FIELDS[:-1]))
        self.rejected('missing_or_changed_header')

    def test_empty_input_rejected(self):
        self.source.write_bytes(b'')
        self.rejected('missing_header')

    def test_no_data_rejected(self):
        self.write(['\x1a'])
        self.rejected('no_data_records')

    def test_bad_preamble_rejected(self):
        self.write([record()])
        self.source.write_text(self.source.read_text().replace('YTD - 2025', 'MTD - 2025'))
        self.rejected('unexpected_preamble')

    def test_missing_identifier_rejected(self):
        self.write([record(**{'Case Number': ''})])
        self.rejected('missing_identifier')

    def test_out_of_year_rejected(self):
        self.write([record(**{'Created Date Local': '2026-01-01'})])
        self.rejected('missing_or_out_of_period_creation')

    def test_missing_creation_rejected(self):
        self.write([record(**{'Created Date Local': ''})])
        self.rejected('missing_or_out_of_period_creation')

    def test_bad_deadline_rejected(self):
        self.write([record(**{'Resolve By Time': 'bad'})])
        self.rejected('invalid_timestamp')

    def test_timezone_not_converted(self):
        self.write([record(**{'Closed Date': '2025-01-02T00:00:00Z'})])
        self.rejected('timezone_unsupported')

    def test_missing_invalid_negative_and_zero_closures(self):
        self.write([record(**{'Closed Date': value}) for value in
                    ['', 'bad', '2024-12-31', '2025-01-01']])
        rows, report = self.run_adapter()
        # Missing and invalid closures normalize to identical records, as in notebook.
        self.assertEqual(len(rows), 3)
        self.assertEqual([r['Resolution Hours'] for r in rows], ['', '', '0.0'])
        self.assertEqual(report['normalizations'], [{'reason': 'invalid_closure_to_null', 'line': 8, 'field': 'Closed Date'}])

    def test_nulls_placeholder_and_optional_missing_fields(self):
        self.write([record(**{'Department': 'NA', 'SLA Start Time': '1900-01-01', 'Description': '"quoted"'})])
        rows, report = self.run_adapter()
        self.assertEqual(rows[0]['Department'], '')
        self.assertEqual(rows[0]['SLA Start Time'], '')
        self.assertEqual(rows[0]['Description'], '"quoted"')
        self.assertEqual(report['sla_placeholders'], 1)

    def test_invalid_encoding_rejected(self):
        self.write([record()])
        with self.source.open('ab') as f:
            f.write(b'\xff')
        self.rejected('invalid_utf8')

    def test_no_overwrite_or_published_directory(self):
        self.write([record()])
        self.stage.mkdir()
        sentinel = self.stage / 'keep'
        sentinel.write_text('unchanged')
        with self.assertRaises(FileExistsError):
            adapt(self.source, self.stage)
        self.assertEqual(sentinel.read_text(), 'unchanged')
        for target in [ROOT / 'public/data/forbidden', self.source.parent / 'forbidden']:
            with self.assertRaisesRegex(ValueError, 'Staging must'):
                adapt(self.source, target)
            self.assertFalse(target.exists())
        alias = self.root / 'alias'
        alias.symlink_to(ROOT / 'public/data', target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'Staging must'):
            adapt(self.source, alias / 'forbidden')

    def test_fractional_intervals_not_deduplicated_after_export_rounding(self):
        self.write([record(**{'Closed Date': value}) for value in
                    ['2025-01-01 00:00:00.100', '2025-01-01 00:00:00.200']])
        rows, report = self.run_adapter()
        self.assertEqual(report['exact_duplicates_removed'], 0)
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0]['Resolution Hours'], rows[1]['Resolution Hours'])
        self.assertEqual(rows[0]['Closed Date'], rows[1]['Closed Date'])

    def comparison_fixture(self):
        self.write([record()])
        self.run_adapter()
        trusted = self.root / 'input/trusted.csv'
        trusted.write_bytes((self.stage / 'candidate.csv').read_bytes())
        data = build_snapshot(trusted)
        summary, snapshot = self.root / 'summary.json', self.root / 'snapshot.json'
        summary.write_text(json.dumps(data['meta']))
        snapshot.write_text(json.dumps(data))
        return trusted, summary, snapshot

    def test_comparison_checks_all_cells_and_aggregates(self):
        report = compare(self.stage / 'candidate.csv', *self.comparison_fixture())
        self.assertEqual(report['verdict'], 'PASS')
        self.assertTrue(all(report['checks'].values()))

    def test_comparison_fails_on_non_analytic_field_discrepancy(self):
        args = self.comparison_fixture()
        path = self.stage / 'candidate.csv'
        with path.open() as f:
            reader = csv.DictReader(f)
            fields, rows = reader.fieldnames, list(reader)
        rows[0]['Description'] = 'changed'
        with path.open('w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader(); writer.writerows(rows)
        report = compare(path, *args)
        self.assertEqual(report['verdict'], 'FAIL')
        self.assertEqual(report['cell_differences_by_column'], {'Description': 1})
        self.assertTrue(report['checks']['every_cube_row_and_duration_equal'])


if __name__ == '__main__':
    unittest.main()
