"""Offline HTTP tests for remix drafts, explicit submission, and review.

The request handler and on-disk state are real. Analysis and rendering use
test doubles. Background work advances only at explicit checkpoints.
"""
from contextlib import closing
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlencode
import uuid
import zipfile

from server.app import Context, SAMPLES
from server.remix import Remix
from server.remix_analysis import canonical_link
from server.remix_gallery import RemixGallery
from server.remix_render import RemixRender
import test_project_http
from test_remix_gallery import PNG
from test_remix_lessons import BODY


ROOT = '/api/remix'
LINK = 'https://www.douyin.com/video/1234567890123456789'
DONE = dict(status='completed', projectId='main', videoId='clip')


class RemixFlowTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.ctx = Context(self.root, providers={})
        self.server = SimpleNamespace(context=self.ctx, server_port=8791)
        self.flow = self.ctx.remix
        self.flow.gallery = RemixGallery(self.root / '创作工作区')
        self.queue = []
        self.flow._spawn = self.schedule
        self.render = self.flow.render = Mock(spec=RemixRender)
        self.render.preview.side_effect = lambda config: dict(prompt=config['prompt'], errors=[])
        self.render.prepare.side_effect = self.freeze
        self.render.submit.return_value = DONE
        self.render.status.return_value = DONE
        analyzer = patch('server.remix.remix_analysis', autospec=True)
        self.analysis = analyzer.start()
        self.addCleanup(analyzer.stop)
        self.analysis.canonical_link.side_effect = canonical_link
        self.analysis.import_link.side_effect = self.import_link
        self.analysis.analyze.side_effect = self.analyze
        self.analysis.copy_spec_assets.return_value = {}

    @staticmethod
    def import_link(_link, _workspace, output):
        output.write_bytes(b'local video')
        return {'url': LINK}

    @staticmethod
    def analyze(src, output, *, workspace, progress):
        progress('正在核对角色')
        content = src.read_bytes()
        (output / 'preview.mp4').write_bytes(content)
        (output / 'scene.png').write_bytes(PNG)
        return dict(sha256=hashlib.sha256(content).hexdigest(), duration=5.21, width=1024, height=576,
                    audio={'speech': 'no', 'music': 'yes'}, cast=[{'name': '甲'}, {'name': '乙'}],
                    scenes=[dict(name='竹林', frame='scene.png', start=0, end=5.21)],
                    timeline=[dict(start=0, text='走入画面')])

    @staticmethod
    def freeze(run, config):
        run.mkdir()
        (run / 'reference.mp4').write_bytes(b'silent reference')
        return dict(prompt=config['prompt'], planSha256=hashlib.sha256(run.name.encode()).hexdigest())

    def schedule(self, task, *args):
        self.queue.append((task, args))

    def advance(self):
        task, args = self.queue.pop(0)
        task(*args)

    def api(self, method, path, body=None, status=200, *, raw=False, **headers):
        if isinstance(body, bytes):
            headers.setdefault('Content-Type', 'application/octet-stream')
        code, content = test_project_http.ProjectHTTPTests.request(self, method, path, body, **headers)
        self.assertEqual(code, status, (method, path, content[:300]))
        if raw:
            return content
        self.assertNotIn(str(self.root), content.decode())
        return json.loads(content)

    def draft(self, source=b'local video'):
        data = self.api('POST', ROOT + '/upload', source, 202)
        path = ROOT + '/' + data['id']
        self.advance()
        self.assertEqual(self.api('GET', path)['state'], 'ready')
        return path

    def prepare(self, path):
        revision = self.api('GET', path)['revision']
        self.api('POST', path + '/prepare', {'revision': revision}, 202)
        self.advance()
        prepared = self.api('GET', path)
        self.assertEqual(prepared['state'], 'prepared')
        run = prepared['runs'][-1]
        return dict(revision=revision, confirmed=True, runId=run['id'], planSha256=run['preview']['planSha256'])

    def test_link_analysis_exposes_only_scoped_media_and_canonical_url(self):
        self.api('POST', ROOT, {'link': LINK}, 403, Origin='https://example.invalid')
        self.api('POST', ROOT, {'link': ''}, 400)
        data = self.api('POST', ROOT, {'link': LINK + '?token=do-not-keep', 'title': '试片'}, 202)
        path = ROOT + '/' + data['id']
        self.assertEqual(data['state'], 'analyzing')
        self.api('POST', path + '/images', PNG, 400)
        self.advance()
        draft = self.api('GET', path)
        self.assertEqual((draft['link'], draft['state']), (LINK, 'ready'))
        self.assertNotIn('do-not-keep', json.dumps(draft))
        self.assertNotIn('files', draft)
        config = draft['config']
        self.assertEqual((config['duration'], config['ratio'], config['voice'], config['bgm']),
                         (6, '16:9', False, True))
        self.assertEqual([c['name'] for c in config['cast']], ['甲', '乙'])
        self.assertEqual(config['scenes'][0]['name'], '竹林')
        self.assertEqual(self.api('GET', path + '/media/preview', raw=True), b'local video')
        frame = config['scenes'][0]['image']
        self.assertEqual(self.api('GET', path + '/media/' + frame, raw=True), PNG)
        self.api('GET', path + '/media/preview/thumb', status=400)
        self.api('GET', path + '/media/source', status=404)
        self.api('GET', path + '/media/%2E%2E%2Fstate.json', status=404)
        self.assertEqual(self.api('GET', ROOT)['drafts'][0]['id'], draft['id'])
        self.render.submit.assert_not_called()

    def test_failed_link_then_manual_upload_reuses_draft(self):
        self.analysis.import_link.side_effect = ValueError('https://private.invalid/?token=do-not-keep')
        key = self.api('POST', ROOT, {'link': LINK}, 202)['id']
        path = ROOT + '/' + key
        self.advance()
        failed = self.api('GET', path)
        self.assertEqual(failed['state'], 'needsSource')
        self.assertNotIn('do-not-keep', json.dumps(failed))
        self.api('POST', path + '/source', {}, 415)
        self.api('POST', path + '/source', b'', 413)
        self.assertEqual(self.api('POST', path + '/source', b'replacement', 202)['id'], key)
        self.api('POST', path + '/source', b'late', 400)
        self.advance()
        recovered = self.api('GET', path)
        self.assertEqual((recovered['state'], recovered['link']), ('ready', LINK))
        self.assertEqual(self.api('GET', path + '/media/preview', raw=True), b'replacement')
        self.api('POST', path + '/source', b'late', 400)
        self.analysis.import_link.assert_called_once()
        self.analysis.analyze.assert_called_once()
        self.render.submit.assert_not_called()

    def test_gallery_copy_is_persistent_and_private_to_current_draft(self):
        gallery = self.flow.gallery
        gallery.db.parent.mkdir(parents=True)
        image = gallery.root / '资产/image.png'
        image.parent.mkdir()
        image.write_bytes(PNG)
        with closing(sqlite3.connect(gallery.db)) as db, db:
            db.execute('CREATE TABLE assets (id, title, tags_json, image_path, width, height, '
                       'created_at, source_group, prompt)')
            db.execute('INSERT INTO assets VALUES(?,?,?,?,?,?,?,?,?)',
                       ('sample', '白衣', '["三视图"]', '资产/image.png', 1, 1, '2026', '导入', '白发'))
        path, other = self.draft(), self.draft(b'other')
        query = urlencode(dict(q='白发', offset=0, limit=1))
        item, = self.api('GET', ROOT + '/gallery?' + query)['items']
        self.assertEqual(self.api('GET', item['url'], raw=True), PNG)
        self.assertTrue(self.api('GET', item['thumbUrl'], raw=True).startswith(b'\xff\xd8'))
        self.api('POST', path + '/gallery', {'id': '../sample'}, 404)
        ref = self.api('POST', path + '/gallery', {'id': item['id']}, 201)['image']
        image.unlink()
        self.api('GET', item['url'], status=404)
        self.assertEqual(self.api('GET', path + '/media/' + ref, raw=True), PNG)
        self.api('GET', other + '/media/' + ref, status=404)
        second = self.api('POST', path + '/images', PNG, 201)['image']
        self.api('POST', path + '/images', b'not an image', 400)
        draft = self.api('GET', path)
        self.assertEqual(draft['gallery'][ref], item['id'])
        config = draft['config']
        config['cast'][0]['image'], config['cast'][1]['image'] = ref, second
        body = dict(revision=draft['revision'], config=config)
        self.api('PUT', other + '/config', body, 400)
        self.api('PUT', path + '/config', body)
        self.api('GET', path + '/preview')
        mapped = self.render.preview.call_args.args[0]['cast']
        for person in mapped:
            self.assertEqual(Path(person['image']).parent, self.flow.folder(draft['id']))
        self.assertEqual(self.api('GET', other + '/media/preview', raw=True), b'other')

    def test_image_finishing_during_prepare_cannot_change_locked_inputs(self):
        path = self.draft()
        original = self.api('GET', path)
        folder = self.flow.folder(original['id'])

        def lock_draft(*_):
            self.api('POST', path + '/prepare', {'revision': original['revision']}, 202)

        with patch('server.remix.probe', side_effect=lock_draft):
            self.api('POST', path + '/images', PNG, 409)
        self.advance()
        frozen = self.api('GET', path)
        self.assertEqual(frozen['state'], 'prepared')
        self.assertEqual(frozen['images'], original['images'])
        self.assertEqual(list(folder.glob('*.png')), [])

    def test_revision_lock_confirmation_and_run_identity(self):
        path = self.draft()
        first = self.prepare(path)
        readback = self.api('GET', path + '/preview')
        self.assertEqual(readback['planSha256'], first['planSha256'])
        self.assertEqual(self.api('GET', path + '/media/' + first['runId'], raw=True), b'silent reference')
        self.api('POST', path + '/submit', dict(first, confirmed=1), 400)
        self.api('POST', path + '/submit', dict(first, planSha256='0'*64), 400)
        self.api('POST', path + '/submit', dict(first, runId='0'*32), 400)
        self.render.submit.assert_not_called()
        config = self.api('GET', path)['config']
        edit = dict(revision=first['revision'], config=config)
        self.assertEqual(self.api('PUT', path + '/config', edit)['state'], 'prepared')
        config.update(prompt='新版表演', voice=True, voiceText='慢一点。')
        result = self.api('PUT', path + '/config', edit)
        self.assertEqual(result['revision'], first['revision'] + 1)
        self.assertEqual(result['state'], 'ready')
        self.api('PUT', path + '/config', edit, 409)
        self.api('POST', path + '/submit', first, 409)
        self.api('POST', path + '/submit', dict(first, revision=result['revision']), 400)
        self.assertEqual(self.api('GET', path + '/preview')['prompt'], config['prompt'])
        self.api('POST', path + '/prepare', result, 202)
        edit['revision'] = result['revision']
        self.api('PUT', path + '/config', edit, 400)
        self.api('POST', path + '/images', PNG, 400)
        self.api('POST', path + '/prepare', result, 400)
        self.advance()
        snapshot = self.api('GET', path)
        self.assertEqual([r['preview']['prompt'] for r in snapshot['runs']], ['', '新版表演'])
        latest = snapshot['runs'][-1]
        self.api('POST', path + '/submit', dict(first, revision=result['revision']), 400)
        confirm = dict(revision=result['revision'], runId=latest['id'], confirmed=True,
                       planSha256=latest['preview']['planSha256'])
        self.api('POST', path + '/submit', confirm, 202)
        self.api('POST', path + '/submit', confirm, 400)
        self.api('PUT', path + '/config', edit, 400)
        self.advance()
        self.render.submit.assert_called_once_with(
            self.flow.folder(snapshot['id']) / 'runs' / latest['id'], confirm['planSha256'])
        self.assertEqual(self.api('GET', path)['state'], 'completed')
        self.assertEqual(self.api('GET', ROOT)['drafts'][0]['runs'], 1)
        self.api('POST', path + '/submit', confirm, 400)
        self.assertFalse(self.queue)

    def test_unknown_receipt_can_be_resumed_without_submitting_again(self):
        path = self.draft()
        confirm = self.prepare(path)
        self.render.submit.side_effect = TimeoutError('https://private.invalid')
        self.render.status.side_effect = [dict(status='unknown'), DONE]
        self.api('POST', path + '/submit', confirm, 202)
        self.advance()
        draft = self.api('GET', path)
        self.assertEqual(draft['state'], 'interrupted')
        self.assertNotIn('private.invalid', str(draft))
        self.api('POST', path + '/submit', confirm, 400)
        self.api('POST', path + '/prepare', confirm, 400)
        self.api('POST', path + '/resume', confirm, 202)
        self.api('POST', path + '/resume', confirm, 400)
        self.advance()
        self.assertEqual(self.api('GET', path)['state'], 'completed')
        self.assertEqual(self.render.status.call_count, 2)
        self.render.submit.assert_called_once()
        self.assertFalse(self.queue)

    def test_restart_checks_receipt_instead_of_replaying_submit(self):
        path = self.draft()
        confirm = self.prepare(path)
        self.api('POST', path + '/submit', confirm, 202)
        self.queue.clear()  # Simulate shutdown before the next worker callback.
        restarted = self.ctx.remix = Remix(self.ctx)
        restarted._spawn = self.schedule
        with patch('server.remix.RemixRender', return_value=self.render):
            restarted.start(8791)
        self.advance()
        self.render.status.assert_called_once()
        self.render.submit.assert_not_called()
        self.assertEqual(self.api('GET', path)['state'], 'completed')

    def test_result_chain_and_review_bind_to_an_archived_version(self):
        path = self.draft()
        self.api('POST', path + '/submit', self.prepare(path), 202)
        self.advance()
        # Register a real derived video in the temporary project's existing library.
        video_id = str(uuid.uuid4())
        query = urlencode(dict(requestId=video_id, name='试片二版.mp4', type='video'))
        self.api('POST', '/api/projects/main/assets/file?' + query,
                 (SAMPLES / 'preview.mp4').read_bytes(), 201)
        self.api('PUT', '/api/projects/main/videos/' + video_id + '/prompt',
                 {'kind': 'edited', 'sources': [{'videoId': 'clip'}]})
        videos = {v['id']: v for v in self.api('GET', path + '/results')['videos']}
        self.assertEqual(set(videos), {video_id, 'clip'})
        self.assertTrue(videos['clip']['direct'])
        self.assertFalse(videos[video_id]['direct'])
        self.assertEqual(videos[video_id]['runId'], videos['clip']['runId'])
        review = dict(BODY, projectId='main', videoId=video_id, second=0.25,
                      evidence={'title': '不可信的客户端片名'})
        for update in ({'approved': False}, {'videoId': 'missing'}, {'projectId': 'other'},
                       {'second': videos[video_id]['duration']}, {'second': -0.1}):
            self.api('POST', path + '/lessons', dict(review, **update), 400)
        self.api('POST', self.draft(b'unrelated') + '/lessons', review, 400)
        self.assertEqual(self.api('GET', ROOT + '/lessons')['items'], [])
        saved = self.api('POST', path + '/lessons', review, 201)
        self.assertEqual(saved['evidence'], dict(
            flowId=path.split('/')[-1], videoId=video_id, projectId='main',
            second=0.25, title=videos[video_id]['title'], duration=videos[video_id]['duration']))
        self.api('GET', ROOT + '/lessons/' + saved['id'] + '/download', status=404)
        skill = self.api('POST', path + '/lessons', dict(review, kind='skill'), 201)
        self.assertEqual(self.api('GET', ROOT + '/lessons')['items'], [skill, saved])
        payload = self.api('GET', ROOT + '/lessons/' + skill['id'] + '/download', raw=True)
        with zipfile.ZipFile(io.BytesIO(payload)) as package:
            name, = package.namelist()
            self.assertTrue(name.endswith('/SKILL.md'))
            self.assertIn(video_id, package.read(name).decode())
