"""Test the player API without invoking the real CLI or opening sockets."""
import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

from server import video_breakdown as vb
from server.app import Context, SAMPLES
from server.asset_files import import_file

if __package__:
    from . import test_project_http
else:
    import test_project_http


class BreakdownTests(unittest.TestCase):
    request = test_project_http.ProjectHTTPTests.request

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.server = SimpleNamespace(context=Context(self.root, providers={}), server_port=8791)
        self.ctx = self.server.context
        self.aid = self.upload()
        self.url = f'/api/projects/main/videos/{self.aid}/breakdown'

    def upload(self):
        path = SAMPLES / 'preview.mp4'
        with path.open('rb') as stream:
            return import_file(self.ctx.store, '入库片.mp4', 'video', str(uuid.uuid4()), stream, path.stat().st_size)['id']

    def wait(self):
        deadline = time.monotonic() + 5
        while self.ctx.breakdowns.active and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertIsNone(self.ctx.breakdowns.active)
        return json.loads(self.request('GET', self.url)[1])

    @staticmethod
    def result(source, output):
        (output / 'shots').mkdir(parents=True)
        (output / 'shots/shot_001_first.jpg').write_bytes(b'frame')
        (output / 'breakdown.json').write_text(json.dumps({'shots': [
            {'id': 'shot_001', 'start': 0, 'end': 1.2, 'assets': {'first_frame': '/etc/passwd'}}
        ]}))

    @patch.object(vb, 'decompose')
    def test_deduplication_preview_and_restart(self, runner):
        release = threading.Event()
        other = self.url.replace(self.aid, self.upload())
        runner.side_effect = lambda *args: (release.wait(5), self.result(*args))
        before = self.ctx.store.snapshot()
        self.assertEqual(json.loads(self.request('GET', self.url)[1])['status'], 'idle')
        try:
            for _ in range(2):
                self.assertEqual(self.request('POST', self.url, {})[0], 202)
            self.assertEqual(self.request('POST', other, {})[0], 409)
        finally:
            release.set()
        expected = {'status': 'succeeded', 'shots': [{'number': 1, 'start': 0, 'end': 1.2}]}
        self.assertEqual(self.wait(), expected)
        self.assertEqual(self.ctx.store.snapshot(), before)
        self.server.context = Context(self.root, providers={})
        self.assertEqual(json.loads(self.request('POST', self.url, {})[1]), expected)
        self.assertEqual(runner.call_count, 1)
        self.assertEqual(self.request('GET', self.url + '/frames/1'), (200, b'frame'))
        self.assertEqual(self.request('GET', other + '/frames/1')[0], 404)
        source, output = self.ctx.breakdowns.paths('main', self.aid)
        frame = output / 'shots/shot_001_first.jpg'
        frame.unlink()
        frame.symlink_to(source)
        self.assertEqual(self.request('GET', self.url + '/frames/1')[0], 404)
        source.touch()
        self.assertEqual(json.loads(self.request('GET', self.url)[1])['status'], 'idle')

    @patch.object(vb, 'decompose')
    def test_reject_path_override_nonvideo_and_symlinks(self, runner):
        image = self.ctx.library.detail('main', 8791)['images'][0]['id']
        for aid in [image, 'missing']:
            self.assertEqual(self.request('POST', self.url.replace(self.aid, aid), {})[0], 404)
        self.assertEqual(self.request('POST', self.url, {'source': '/tmp/file'})[0], 400)
        self.assertEqual(self.request('POST', self.url, {}, Origin='https://example.org')[0], 403)
        self.assertEqual(self.request('GET', self.url + '/frames/../report.html')[0], 404)
        (self.root / '制作').symlink_to(self.root.parent)
        self.assertEqual(self.request('POST', self.url, {})[0], 400)
        runner.assert_not_called()

    @patch.object(vb, 'decompose')
    def test_incomplete_result_retries(self, runner):
        runner.side_effect = lambda source, output: output.mkdir()
        self.assertEqual(self.request('POST', self.url, {})[0], 202)
        self.assertEqual(self.wait()['status'], 'failed')
        self.assertFalse(list((self.root / '制作/反拆分镜').iterdir()))
        runner.side_effect = self.result
        self.assertEqual(self.request('POST', self.url, {})[0], 202)
        self.assertEqual(self.wait()['status'], 'succeeded')

    @patch.object(vb, 'decompose')
    def test_cached_result_recover_only_on_submit(self, runner):
        runner.side_effect = self.result
        _, output = self.ctx.breakdowns.paths('main', self.aid)
        output.mkdir(parents=True)
        report = output / 'breakdown.json'
        report.write_text('incomplete')
        self.assertEqual(self.request('GET', self.url)[0], 422)
        self.assertEqual(report.read_text(), 'incomplete')
        self.assertEqual(self.request('POST', self.url, {})[0], 202)
        self.assertEqual(self.wait()['status'], 'succeeded')
        copies = list(output.parent.glob(output.name + '-待修复-*/breakdown.json'))
        self.assertEqual([p.read_text() for p in copies], ['incomplete'])
        self.assertEqual(self.request('GET', self.url + '/frames/1'), (200, b'frame'))
        runner.assert_called_once()

    @patch.object(vb.subprocess, 'run')
    def test_cli_is_offline_and_isolated(self, run):
        source = self.root / 'video;name.mp4'
        output = self.root / 'bundle'
        model = self.root / 'models' / vb.MODEL.name
        with patch.object(vb, 'CLI', Path('/bin/echo')), patch.object(vb, 'MODEL', model):
            with self.assertRaisesRegex(vb.Problem, '离线人脸模型'):
                vb.decompose(source, output)
            run.assert_not_called()
            model.parent.mkdir()
            model.write_bytes(b'fixture')
            with patch.object(vb, 'MODEL_HASH', vb.hashlib.sha256(b'fixture').hexdigest()):
                vb.decompose(source, output)
        args = run.call_args.args[0]
        self.assertEqual(args[:5], ['/bin/echo', 'decompose', str(source), '-o', str(output)])
        for name in ('vlm', 'stems', 'asr', 'speakers', 'ocr', 'packaging', 'moments'):
            self.assertIn('--no-' + name, args)
        self.assertFalse(run.call_args.kwargs.get('shell'))
        env = run.call_args.kwargs['env']
        self.assertEqual(env['REA_VIDEO_HOME'], str(self.root))
        self.assertNotIn('OPENAI_API_KEY', env)
