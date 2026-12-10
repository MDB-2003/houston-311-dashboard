import csv
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ingestion import staged_download as download
from ingestion.local_adapter import RAW_FIELDS, Rejected, adapt
from scripts.aggregate import build_snapshot


def fixture():
    row = dict.fromkeys(RAW_FIELDS, '')
    row.update({'365 Case Number': '0001', 'Case Number': '0001',
                'Created Date Local': '2025-01-01 00:00:00.000',
                'Closed Date': '2025-01-02 00:00:00.000', 'Department': 'A',
                'Status': 'Service Completed', 'Incident Case Type': 'Water Leak', 'Channel': 'Phone'})
    lines = ['-' * 44, '----- 311 Public Data D365 - YTD - 2025 ----', '-' * 44,
             'Extract date-time: [2026-10-22 06:00:01.99]', '-' * 44,
             '|'.join(RAW_FIELDS), '|'.join(row[k] for k in RAW_FIELDS), '\x1a']
    return ('\n'.join(lines) + '\n').encode()


def response(body, status=200, content_type='text/plain', **headers):
    return body, status, {'content-type': content_type, 'content-length': str(len(body)), **headers}


class MockHTTP:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    def fetch(self, url, target, **kwargs):
        self.calls.append((url, kwargs))
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            target.write_bytes(b'interrupted bytes')
            raise reply
        body, status, headers = reply
        target.write_bytes(body)
        return status, headers


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.repo = self.base / 'repo'; self.repo.mkdir()
        self.data = self.base / 'data'; self.data.mkdir()
        self.stage = self.base / 'run'
        self.body = fixture()
        source = self.data / 'fixture.txt'; source.write_bytes(self.body)
        cleaned = adapt(source, self.base / 'baseline')
        trusted = self.data / 'houston_311_2025_cleaned.csv'
        trusted.write_bytes((cleaned / 'candidate.csv').read_bytes())
        snap = build_snapshot(trusted)
        (self.repo / 'src/data').mkdir(parents=True)
        (self.repo / 'public/data').mkdir(parents=True)
        (self.repo / 'src/data/summary.json').write_text(json.dumps(snap['meta']))
        (self.repo / 'public/data/analytics.json').write_text(json.dumps(snap))
        self.addCleanup(patch.stopall)
        patch.object(download, 'ROOT', self.repo).start()

    def replies(self, body=None):
        body = self.body if body is None else body
        prefix = body[:4096]
        return [response(f'<a href="{download.SOURCE}">2025</a>'.encode(), content_type='text/html'),
                response(prefix, 206, **{'content-range': f'bytes 0-{len(prefix)-1}/{len(body)}', 'etag': '"v1"'}),
                response(body, **{'etag': '"v1"'})]

    def execute(self, replies):
        http = MockHTTP(replies)
        return download.run(self.stage, http, sleep=lambda _: None), http

    def failure(self, replies, reason):
        with self.assertRaises((download.DownloadError, Rejected)):
            self.execute(replies)
        report = json.loads((self.stage / 'download-report.json').read_text())
        self.assertEqual(report['status'], 'FAILED')
        self.assertIn(reason, str(report['error']))
        self.assertFalse(list(self.stage.rglob('*.part')))
        self.assertFalse((self.stage / 'cleaned/candidate.csv').exists())
        return report

    def test_success_runs_real_adapter_and_comparison_without_publication(self):
        report, http = self.execute(self.replies())
        self.assertEqual(report['status'], 'VALIDATED_IDENTICAL')
        self.assertFalse(report['published'])
        self.assertEqual(report['file_size'], len(self.body))
        self.assertEqual(report['adapter']['output_records'], 1)
        self.assertEqual(http.calls[-1][1]['condition'], 'If-Match: "v1"')
        self.assertTrue(report['downloaded_at_utc'])

    def test_valid_differences_are_findings_not_overwrites(self):
        body = self.body.replace(b'2025-01-02 00:00:00.000', b'2025-01-03 00:00:00.000')
        trusted = self.data / 'houston_311_2025_cleaned.csv'; before = trusted.read_bytes()
        report, _ = self.execute(self.replies(body))
        self.assertEqual(report['status'], 'VALIDATED_WITH_DIFFERENCES')
        self.assertEqual(report['change_findings']['added_or_changed_observations'], 1)
        self.assertEqual(trusted.read_bytes(), before)

    def test_official_link_missing_stops(self):
        self.failure([response(b'<html>no link</html>', content_type='text/html')], 'official_link_not_found')

    def test_wrong_index_type_stops(self):
        self.failure([response(b'not an index')], 'unexpected_index_content_type')

    def test_http_error_does_not_log_body_or_secrets(self):
        replies = self.replies(); replies[2] = response(b'PRIVATE_SENTINEL', 403)
        self.failure(replies, 'http_403')
        self.assertNotIn('PRIVATE_SENTINEL', (self.stage / 'download-report.json').read_text())

    def test_redirect_not_followed(self):
        replies = self.replies(); replies[0] = response(b'redirect', 302, location='https://untrusted.invalid')
        self.failure(replies, 'http_302')

    def test_timeout_retries_are_bounded_and_partials_removed(self):
        replies = self.replies()[:2] + [download.DownloadError('timeout', True)] * 3
        report = self.failure(replies, 'timeout')
        self.assertEqual(len(report['failures']), 3)

    def test_transient_error_then_success(self):
        replies = self.replies(); replies.insert(2, response(b'busy', 503))
        report, _ = self.execute(replies)
        self.assertEqual(report['status'], 'VALIDATED_IDENTICAL')
        self.assertEqual(len(report['failures']), 1)

    def test_retry_after_never_retries_earlier_than_server_requests(self):
        replies = self.replies(); replies.insert(2, response(b'busy', 429, **{'retry-after': '2'}))
        waits = []
        result = download.run(self.stage, MockHTTP(replies), sleep=waits.append)
        self.assertEqual(result['status'], 'VALIDATED_IDENTICAL')
        self.assertEqual(waits, [2])
        self.stage = self.base / 'later'
        replies = self.replies(); replies[2] = response(b'busy', 429, **{'retry-after': '3600'})
        self.failure(replies, 'retry_after_exceeds_budget')

    def test_empty_download(self):
        replies = self.replies(); replies[2] = response(b'')
        self.failure(replies, 'empty_download')

    def test_unexpected_content_type(self):
        replies = self.replies(); replies[2][2]['content-type'] = 'application/octet-stream'
        self.failure(replies, 'unexpected_content_type')

    def test_html_with_false_plain_text_type(self):
        replies = self.replies(b'<html>Error</html>')
        self.failure(replies, 'unexpected_export_preamble')

    def test_incomplete_body(self):
        replies = self.replies(); replies[2] = (self.body[:-10], 200, replies[2][2])
        self.failure(replies, 'content_length_mismatch')

    def test_preflight_size_mismatch_without_content_length(self):
        replies = self.replies(); replies[2] = (self.body[:-10], 200, {'content-type': 'text/plain', 'etag': '"v1"'})
        self.failure(replies, 'preflight_size_mismatch')

    def test_schema_change_stops_before_full_download(self):
        replies = self.replies(self.body.replace(b'|Channel|', b'|NewChannel|'))
        report = self.failure(replies[:2], 'schema_differs')
        self.assertFalse(report['schema']['exact_match'])

    def test_malformed_export_rejected_by_existing_adapter(self):
        replies = self.replies(self.body.replace(b'\x1a', b'bad|row\n\x1a'))
        report = self.failure(replies, 'wrong_field_count')
        self.assertEqual(report['adapter']['status'], 'FAIL')
        self.assertTrue((self.stage / 'raw/downloaded.txt').exists())  # Complete but rejected evidence.

    def test_validator_change_rejected(self):
        replies = self.replies(); replies[2][2]['etag'] = '"v2"'
        self.failure(replies, 'source_changed')

    def test_size_limit(self):
        with patch.object(download, 'MAX_BYTES', 10):
            self.failure(self.replies(), 'size_limit')

    def test_invalid_range(self):
        replies = self.replies(); replies[1][2]['content-range'] = 'bytes 10-20/30'
        self.failure(replies, 'invalid_content_range')

    def test_interruption_leaves_no_valid_looking_partial(self):
        with self.assertRaises(KeyboardInterrupt):
            self.execute(self.replies()[:2] + [KeyboardInterrupt()])
        self.assertFalse(list(self.stage.rglob('*.part')))
        self.assertFalse((self.stage / 'raw/downloaded.txt').exists())
        self.assertEqual(json.loads((self.stage / 'download-report.json').read_text())['status'], 'FAILED')

    def test_no_overwrites_protected_paths_and_symlinks(self):
        self.stage.mkdir()
        with self.assertRaises(FileExistsError): self.execute([])
        for path in [self.repo / 'public/new', self.data / 'new']:
            with self.assertRaises(ValueError): download.run(path, MockHTTP([]))
        link = self.base / 'alias'; link.symlink_to(self.repo, target_is_directory=True)
        with self.assertRaises(ValueError): download.run(link / 'new', MockHTTP([]))

    def test_curl_flags_and_header_parsing(self):
        target = self.base / 'body.part'
        def mocked(command, **kwargs):
            self.assertNotIn('--location', command)
            self.assertEqual(command[:2], ['curl', '-q'])
            self.assertIn('--max-time', command); self.assertIn('--max-filesize', command)
            Path(command[command.index('--dump-header') + 1]).write_text('HTTP/1.1 200 Connection established\r\n\r\nHTTP/2 200\r\nContent-Type: text/plain\r\nSet-Cookie: SECRET\r\n\r\n')
            return SimpleNamespace(returncode=0)
        with patch.object(subprocess, 'run', side_effect=mocked):
            status, headers = download.CurlTransport().fetch(download.SOURCE, target, limit=100)
        self.assertEqual(status, 200); self.assertEqual(headers, {'content-type': 'text/plain'})
        self.assertFalse(target.with_suffix('.headers.part').exists())

    def test_curl_timeout_and_error_are_sanitized(self):
        for side_effect in [subprocess.TimeoutExpired('SECRET', 10)]:
            with patch.object(subprocess, 'run', side_effect=side_effect):
                with self.assertRaisesRegex(download.DownloadError, '^total_timeout$'):
                    download.CurlTransport().fetch(download.SOURCE, self.base / 'x.part', limit=100)
        with patch.object(subprocess, 'run', return_value=SimpleNamespace(returncode=28, stderr=b'SECRET')):
            with self.assertRaisesRegex(download.DownloadError, '^timeout$'):
                download.CurlTransport().fetch(download.SOURCE, self.base / 'x.part', limit=100)


if __name__ == '__main__':
    unittest.main()
