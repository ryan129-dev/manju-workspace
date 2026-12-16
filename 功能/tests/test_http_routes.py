"""HTTP boundaries exercised without a workspace, network listener or running queues."""
from email.parser import BytesHeaderParser
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from server.app import Handler
from test_project_http import MemorySocket


class RouteTests(unittest.TestCase):
    def request(self, method, path, *, context=None, **headers):
        """Only the request line and headers should be read in all the cases below."""
        headers = {'Host': 'localhost:8781', 'Content-Length': '0', **headers}
        lines = [f'{method} {path} HTTP/1.0', *(f'{k}: {v}' for k, v in headers.items())]
        sock = MemorySocket(('\r\n'.join(lines) + '\r\n\r\n').encode())
        server = SimpleNamespace(context=context, server_port=8781)
        with patch.object(sock.request, 'read', wraps=sock.request.read) as read:
            Handler(sock, ('127.0.0.1', 12345), server)
            read.assert_not_called()
        raw, content = bytes(sock.response).split(b'\r\n\r\n', 1)
        status, fields = raw.split(b'\r\n', 1)
        return int(status.split()[1]), BytesHeaderParser().parsebytes(fields), content

    def test_unknown_writes_ignore_missing_or_malformed_payload(self):
        for method in ('POST', 'PUT'):
            for path in ('/api/unknown', '/api/projectsevil', '/api/projects/no/assets/file', '/unknown'):
                for length in ('0', '77', 'invalid'):
                    with self.subTest(method=method, path=path, length=length):
                        status, _, raw = self.request(method, path, **{
                            'Content-Type': 'application/json', 'Content-Length': length})
                        self.assertEqual(status, 404)
                        self.assertIn('error', json.loads(raw))

    def test_wrong_methods_never_open_a_store_or_parse_json(self):
        for method, path in (('POST', '/api/health'), ('POST', '/api/projects'),
                             ('GET', '/api/assets/file'), ('PUT', '/api/jobs'),
                             ('PUT', '/api/model-notes'), ('POST', '/api/skills'),
                             ('POST', '/api/projects/main/videos/clip/breakdown/frames/1')):
            with self.subTest(method=method, path=path):
                self.assertEqual(self.request(method, path)[0], 405)

    def test_origin_guards_precede_both_api_and_static_dispatch(self):
        for path in ('/', '/api/health', '/api/remix'):
            self.assertEqual(self.request('GET', path, Host='localhost:8791')[0], 403)
            self.assertEqual(self.request('GET', path, Origin='https://example.invalid')[0], 403)
        self.assertEqual(self.request('POST', '/api/jobs', **{'Sec-Fetch-Site': 'cross-site'})[0], 403)
        self.assertEqual(self.request('GET', '/api/health', Host='127.0.0.1:8781',
                                      Origin='http://127.0.0.1:8781')[0], 200)

    def test_head_reports_get_length_and_does_not_submit_a_job(self):
        service = Mock()
        service.status.return_value = {'status': 'running'}
        context = SimpleNamespace(breakdowns=service)
        path = '/api/projects/main/videos/clip%3Av1/breakdown?source=viewer'
        status, headers, content = self.request('HEAD', path, context=context)
        self.assertEqual((status, content), (200, b''))
        service.status.assert_called_once_with('main', 'clip:v1', submit=False)
        _, _, content = self.request('GET', path, context=context)
        self.assertEqual(int(headers['Content-Length']), len(content))
        self.assertEqual(headers['Cache-Control'], 'no-store')

    def test_range_and_head_use_the_validated_download_bytes(self):
        context = SimpleNamespace(skills=SimpleNamespace(download=lambda slug: b'0123456789'))
        path = '/api/skills/example/download'
        status, headers, raw = self.request('GET', path, context=context, Range='bytes=-3')
        self.assertEqual((status, raw, headers['Content-Range']), (206, b'789', 'bytes 7-9/10'))
        self.assertEqual(headers['Content-Disposition'], 'attachment; filename="example.zip"')
        status, headers, raw = self.request('HEAD', path, context=context, Range='bytes=4-20')
        self.assertEqual((status, raw, headers['Content-Length']), (206, b'', '6'))
        for value in ('bytes=-0', 'bytes=10-', 'bytes=5-3', 'bytes=0-1,3-4'):
            with self.subTest(value=value):
                status, headers, raw = self.request('GET', path, context=context, Range=value)
                self.assertEqual((status, raw, headers['Content-Range']), (416, b'', 'bytes */10'))

    def test_static_allowlist(self):
        self.assertEqual(self.request('HEAD', '/')[0], 200)
        self.assertEqual(self.request('HEAD', '/index.html?v=1')[0], 200)
        for path in ('/app.py', '/data/studio.db', '/sub/page.js', '/%2e%2e/index.html',
                     '/design-media/..%2Fprivate.mp4', '/index.html%2Fextra'):
            with self.subTest(path=path):
                self.assertEqual(self.request('GET', path)[0], 404)
