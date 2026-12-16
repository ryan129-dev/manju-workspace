"""Test model notes through the offline HTTP handler with isolated databases."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
import uuid

from server.app import Context, Handler
from test_project_http import MemorySocket


class ModelNotesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.server = SimpleNamespace(context=Context(self.root), server_port=8791)
        self.note_id = str(uuid.uuid4())
        self.note = {'model': 'gr:happywan', 'status': 'verified', 'text': '三张图加无声视频可提交。\n检查片尾。',
                     'source': '月下石台 V4'}

    def api(self, method='GET', note_id=None, body=None, expected=200, **headers):
        path = '/api/model-notes' + ('/' + note_id if note_id else '')
        raw = json.dumps(body).encode() if body is not None else b''
        headers = {'Host': '127.0.0.1:8791', 'Content-Type': 'application/json', 'Content-Length': len(raw), **headers}
        lines = [f'{method} {path} HTTP/1.0', *(f'{k}: {v}' for k, v in headers.items())]
        sock = MemorySocket(('\r\n'.join(lines) + '\r\n\r\n').encode() + raw)
        Handler(sock, ('127.0.0.1', 123), self.server)
        head, data = bytes(sock.response).split(b'\r\n\r\n', 1)
        self.assertEqual(int(head.split()[1]), expected, data[:300])
        return json.loads(data) if data else None

    def test_workspace_persistence_order_and_deletion(self):
        store = self.server.context.store
        before = store.snapshot()
        self.assertEqual(self.api(), {'notes': []})
        self.assertIsNone(self.api('HEAD'))
        self.api('POST', self.note_id, {}, 404)
        with store.connect() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='model_notes'").fetchone())
        first = self.api('PUT', self.note_id, self.note)['note']
        created = datetime.fromisoformat(first['createdAt'])
        self.assertEqual(created.utcoffset(), timedelta())
        self.assertEqual(first, {**self.note, 'id': self.note_id, 'createdAt': first['createdAt']})
        self.server.context = Context(self.root / '项目' / '试片')
        self.assertEqual(self.api(), {'notes': [first]})
        second = self.api('PUT', str(uuid.uuid4()), dict(self.note, model='flova:video_seedance_2_5',
                          status='limited', text='慢' * 500, source='片' * 120))['note']
        third = self.api('PUT', str(uuid.uuid4()), dict(self.note, model='local:keyframe',
                         status='pending', text='查', source=''))['note']
        self.server.context = Context(self.root)
        self.assertEqual(self.api(), {'notes': [third, second, first]})
        self.api('POST', second['id'], {'model': second['model']}, 400)
        self.assertEqual(self.api('POST', second['id'], {}), {'deleted': True})
        self.api('POST', second['id'], {}, 404)
        self.assertEqual(self.api(), {'notes': [third, first]})
        self.assertEqual(store.snapshot(), before)

    def test_idempotent_retries_and_conflict(self):
        with ThreadPoolExecutor(max_workers=4) as workers:
            replies = list(workers.map(lambda _: self.api('PUT', self.note_id, self.note), range(4)))
        self.assertTrue(all(reply == replies[0] for reply in replies))
        self.assertEqual(self.api('PUT', self.note_id.upper(), self.note), replies[0])
        for key, value in dict(model='gr:other-2.0', status='pending', text='替换', source='V5').items():
            self.api('PUT', self.note_id, {**self.note, key: value}, 409)
        self.assertEqual(self.api(), {'notes': [replies[0]['note']]})

    def test_strict_fields_and_sensitive_data(self):
        for key in self.note:
            self.api('PUT', self.note_id, {k: v for k, v in self.note.items() if k != key}, 400)
        for change in ({'extra': ''}, {'model': 'other:abc'}, {'model': 'gr:'}, {'model': 'local:a:b'},
                       {'model': 'gr:视频'}, {'model': 'flova:a/b'}, {'model': None}, {'status': 'ok'},
                       {'status': []}, {'text': '  \n'}, {'text': '字' * 501}, {'source': '字' * 121},
                       {'source': 42}, {'text': 'x\x00y'}, {'text': '\udc00'}):
            self.api('PUT', self.note_id, {**self.note, **change}, 400)
        for value in ('https://invalid.example/a', 'www.invalid.example', '/Users/example/test',
                      'Bearer example_token', 'sk-example_placeholder', 'API_KEY=demo', 'cookie: demo',
                      '密钥：abc', 'token=abc', '{"status": "completed"}', 'somebody@example.invalid'):
            for key in ('text', 'source'):
                response = self.api('PUT', self.note_id, {**self.note, key: value}, 400)
                self.assertNotIn(value, response['error'])
        self.assertEqual(self.api(), {'notes': []})

    def test_routes_and_origin(self):
        self.api('GET', self.note_id, expected=405)
        self.api('PUT', body=self.note, expected=405)
        self.api('POST', body={}, expected=405)
        self.api('PUT', 'invalid', self.note, 400)
        self.api('POST', 'invalid', {}, 400)
        self.api('PUT', self.note_id, self.note, 415, **{'Content-Type': 'text/plain'})
        self.api('PUT', self.note_id, self.note, 403, Origin='https://invalid.example')
        self.api('GET', expected=403, Host='invalid.example')
        saved = self.api('PUT', self.note_id, self.note)['note']
        self.api('POST', self.note_id, {}, 403, **{'Sec-Fetch-Site': 'cross-site'})
        self.assertEqual(self.api(), {'notes': [saved]})
