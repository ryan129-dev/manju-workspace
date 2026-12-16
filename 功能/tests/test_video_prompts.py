"""Video provenance from the HTTP boundary through a local, offline worker."""
import json
import shutil
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlencode

from server import video_provider
from server.app import Context, Handler, SAMPLES
from server.project_library import DATABASE, project_id
from server.store import Store
from server.video_prompts import DIRECTORY, MAX_BYTES
from test_project_http import MemorySocket


class VideoPromptTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.ctx = Context(self.root)
        # Both projects start with a video named "clip" and the same image IDs.
        self.sub = self.root / '项目' / '短片'
        self.key = project_id(self.sub.name)
        self.store = Store(self.sub / DATABASE, self.sub, SAMPLES)
        self.base = f'/api/projects/{self.key}/videos/clip/prompt'
        self.main = '/api/projects/main/videos/clip/prompt'

    def api(self, method, path, body=None, status=200):
        binary = isinstance(body, bytes)
        payload = body if binary else (json.dumps(body).encode() if body is not None else b'')
        mime = 'application/octet-stream' if binary else 'application/json'
        headers = (f'{method} {path} HTTP/1.0\r\nHost: 127.0.0.1:8791\r\n'
                   f'Content-Type: {mime}\r\nContent-Length: {len(payload)}\r\n\r\n')
        sock = MemorySocket(headers.encode() + payload)
        Handler(sock, ('127.0.0.1', 123), SimpleNamespace(context=self.ctx, server_port=8791))
        head, data = bytes(sock.response).split(b'\r\n\r\n', 1)
        self.assertEqual(int(head.split()[1]), status, data[:300])
        return json.loads(data)

    def listing(self):
        data = self.api('GET', '/api/video-prompts')
        self.assertEqual(data['unavailable'], [])
        return {(v['projectId'], v['id']): v for v in data['videos']}

    def test_review_points_project_scope_and_record_isolation(self):
        path = self.sub / '制作/视频复核/clip.json'
        path.parent.mkdir(parents=True)
        before = self.listing()
        point = {'start': 0, 'text': '开场'}
        path.write_text(json.dumps([{**point, 'extra': 'hidden'}, {'start': -1, 'text': 'invalid'},
                                    {'start': 100000, 'text': 'after video'}]))
        after = self.listing()
        self.assertEqual(after[self.key, 'clip'].pop('reviewPoints'), [point])
        self.assertEqual(before, after)
        path.write_text('{')
        self.assertEqual(self.listing(), before)
        path.unlink()
        external = self.root / 'other.json'
        external.write_text(json.dumps([point]))
        path.symlink_to(external)
        self.assertEqual(self.listing(), before)

    def test_external_archive_is_immutable_and_preserves_reference_order(self):
        aid = str(uuid.uuid4())
        query = urlencode({'name': '试片.mp4', 'type': 'video', 'requestId': aid})
        saved = self.api('POST', f'/api/projects/{self.key}/assets/file?{query}',
                         (SAMPLES / 'preview.mp4').read_bytes(), 201)
        self.assertEqual(saved['id'], aid)
        self.assertEqual(self.listing()[self.key, aid]['record']['kind'], 'missing')
        path = f'/api/projects/{self.key}/videos/{aid}/prompt'
        record = {'kind': 'generated', 'prompt': '  镜头推近。\n\n' + '云动。' * 4000 + '\n',
                  'mode': 'reference', 'audio': False, 'duration': 8, 'ratio': '16:9',
                  'refs': [{'assetId': 'character', 'title': '人物'}, {'assetId': 'scene'},
                           {'resourceId': 'remote-03', 'title': '远景'}],
                  'evidence': ['第1段/提交参数.json']}
        self.api('PUT', path.replace(self.key, 'main'), record, 404)
        receipt = self.api('PUT', path, record)
        self.assertEqual(receipt, {'id': aid, 'kind': 'generated'})
        self.assertEqual(self.api('PUT', path, record), receipt)
        self.api('PUT', path, {**record, 'prompt': '另一版本'}, 409)
        self.assertEqual(json.loads((self.sub / DIRECTORY / f'{aid}.json').read_bytes()), record)
        self.ctx = Context(self.root)
        archived = self.listing()[self.key, aid]['record']
        refs = archived.pop('refs')
        self.assertEqual(archived, {k: v for k, v in record.items() if k != 'refs'})
        for i, image in enumerate(('character', 'scene')):
            self.assertEqual(refs[i]['url'], f'/api/projects/{self.key}/media/{image}')
            self.assertEqual(refs[i]['thumbUrl'], refs[i]['url'] + '/thumb')
        self.assertEqual(refs[0]['title'], '人物')
        self.assertEqual(refs[-1], record['refs'][-1])

    def test_reject_invalid_fields_references_and_non_video_assets(self):
        record = {'kind': 'generated', 'prompt': '镜头推近'}
        self.api('PUT', self.base.replace('/clip/', '/scene/'), record, 404)
        for change in ({'prompt': '  '}, {'prompt': '云' * (MAX_BYTES // 3 + 1)},
                       {'apiKey': 'private'}, {'duration': True}, {'audio': 1},
                       {'evidence': ['../private']}, {'evidence': ['https://invalid.example/']},
                       {'refs': [{'assetId': 'absent'}]}, {'refs': [{'assetId': 'clip'}]},
                       {'refs': [{'url': 'https://invalid.example/'}]},
                       {'mode': 'text', 'refs': [{'assetId': 'scene'}]}):
            with self.subTest(fields=list(change)):
                self.api('PUT', self.base, {**record, **change}, 400)
        self.assertFalse((self.sub / DIRECTORY / 'clip.json').exists())

    def test_bad_or_missing_sidecars_do_not_disclose_data_or_hide_other_projects(self):
        record = {'kind': 'generated', 'prompt': '主项目的原文'}
        self.api('PUT', self.main, record)
        path = self.sub / DIRECTORY / 'clip.json'
        path.parent.mkdir(parents=True)
        for data in (None, b'{', b'{"kind":"generated","private":"secret"}', b'x' * (MAX_BYTES + 1)):
            if data is not None:
                path.write_bytes(data)
            videos = self.listing()
            self.assertEqual(videos['main', 'clip']['record'], record)
            self.assertEqual(videos[self.key, 'clip']['record']['kind'], 'missing')
            self.assertNotIn('prompt', videos[self.key, 'clip']['record'])
            self.assertNotIn('desc', videos[self.key, 'clip'])
        path.unlink()
        path.write_bytes(b'{')
        self.api('PUT', self.base, record, 409)
        path.unlink()
        path.symlink_to(self.root / DIRECTORY / 'clip.json')
        self.assertEqual(self.listing()[self.key, 'clip']['record']['kind'], 'missing')
        self.api('PUT', self.base, record, 409)

    def test_redirected_archive_directory_is_not_writable(self):
        directory = self.sub / DIRECTORY
        directory.parent.mkdir(parents=True)
        other = self.root / DIRECTORY
        other.mkdir(parents=True)
        directory.symlink_to(other, target_is_directory=True)
        self.api('PUT', self.base, {'kind': 'generated', 'prompt': '不能写到另一项目'}, 400)
        self.assertEqual(list(other.iterdir()), [])

    def test_unavailable_project_does_not_prevent_listing(self):
        broken = self.root / '项目' / '损坏的项目' / DATABASE
        broken.parent.mkdir(parents=True)
        broken.write_bytes(b'bad database')
        data = self.api('GET', '/api/video-prompts')
        self.assertEqual(data['unavailable'], ['损坏的项目'])
        self.assertCountEqual([v['projectId'] for v in data['videos']], ['main', self.key])

    def test_edit_links_are_project_scoped_and_must_target_registered_videos(self):
        source = {'projectId': 'main', 'videoId': 'clip', 'label': '开场'}
        edited = {'kind': 'edited', 'note': '重新混音', 'sources': [source]}
        self.api('PUT', self.base, {**edited, 'sources': [{'videoId': 'clip'}]}, 400)
        self.api('PUT', self.base, {**edited, 'sources': [{'videoId': 'scene'}]}, 404)
        self.api('PUT', self.base, {**edited, 'prompt': '这不是新生成'}, 400)
        self.api('PUT', self.main, {'kind': 'draft', 'prompt': '只找到作者草稿'})
        self.api('PUT', self.base, edited)
        videos = self.listing()
        self.assertEqual(videos[self.key, 'clip']['record'], edited)
        self.assertEqual(videos['main', 'clip']['record']['kind'], 'draft')

    def test_favorites_persist_across_servers_and_are_scoped_to_project_and_video(self):
        path = self.base + '-favorite'
        self.api('PUT', path, {'favorite': 'false'}, 400)
        self.api('PUT', path.replace('/clip/', '/absent/'), {'favorite': True}, 404)
        for _ in range(2):
            self.assertEqual(self.api('PUT', path, {'favorite': True}), {'favorite': True})
        self.ctx = Context(self.sub)
        videos = self.listing()
        self.assertTrue(videos[self.key, 'clip']['favorite'])
        self.assertFalse(videos['main', 'clip']['favorite'])
        self.api('PUT', path, {'favorite': False})
        self.ctx = Context(self.root)
        self.assertFalse(self.listing()[self.key, 'clip']['favorite'])
        with self.store.connect(True) as db:
            _, state = self.store._read(db)
            next(a for a in state['assets'] if a['id'] == 'clip')['trashed'] = True
            self.store._write(db, state)
        self.assertNotIn((self.key, 'clip'), self.listing())
        self.api('PUT', path, {'favorite': True}, 404)

    def test_cross_project_cycle_rejected_and_local_render_has_no_model_prompt(self):
        self.api('PUT', self.base, {'kind': 'edited', 'sources': [{'projectId': 'main', 'videoId': 'clip'}]})
        self.api('PUT', self.main, {'kind': 'edited', 'sources': [{'projectId': self.key, 'videoId': 'clip'}]}, 400)
        local = {'kind': 'local', 'note': '本地逐帧绘制', 'evidence': ['动画/绘制.py']}
        self.api('PUT', self.main, {**local, 'prompt': '误填剧本'}, 400)
        self.api('PUT', self.main, local)
        self.assertEqual(self.listing()['main', 'clip']['record'], local)

    def test_legacy_queue_draft_and_enhancement_take_precedence_over_files(self):
        for store in (self.ctx.store, self.store):
            with store.connect(True) as db:
                _, state = store._read(db)
                clip = next(a for a in state['assets'] if a['id'] == 'clip')
                if store is self.store:
                    clip['enhancement'] = {'sourceId': 'original'}
                else:
                    clip['generationInputs'] = {'refs': ['scene'], 'prompt': '旧稿', 'exact': False}
                store._write(db, state)
            directory = store.root / DIRECTORY
            directory.mkdir(parents=True)
            (directory / 'clip.json').write_text('{"kind":"generated","prompt":"wrong"}')
        videos = self.listing()
        draft = videos['main', 'clip']['record']
        self.assertEqual((draft['kind'], draft['prompt']), ('draft', '旧稿'))
        enhanced = videos[self.key, 'clip']['record']
        self.assertEqual(enhanced['kind'], 'edited')
        self.assertEqual(enhanced['sources'][0]['videoId'], 'original')

    def test_queue_retains_actual_submission_after_restart_without_upload_urls(self):
        key_path = self.root / '功能/data/globalrouter.key'

        def download(remote, directory, *, key_file):
            self.assertEqual(key_file, key_path)
            return {'file': shutil.copyfile(SAMPLES / 'preview.mp4', directory / 'video.mp4')}

        packet = self.ctx.store.snapshot()
        packet['state']['videoProfile'] = video_provider.PROFILE_SD25
        self.ctx.store.save(packet['revision'], packet['state'])
        for source, mode, ratio, refs in [('frame', 'first_frame', 'adaptive', ['frame0']),
                                          ('shot', 'reference', '16:9', ['scene', 'character'])]:
            body = {'requestId': source, 'shotId': 'SH-01', 'origin': 'shot', 'source': source,
                    'kind': 'video', 'prompt': '  云动。\n\n  水面泛起涟漪。 \n'}
            task = 'task-' + source
            # Keep submitted input distinct from the editable description and authored text.
            final = '电影质感。\n' + body['prompt'].strip()
            with (
                self.subTest(mode=mode),
                patch('server.store.submitted_prompt', return_value=final),
                patch.object(video_provider, '_key'),
                patch.object(video_provider, '_upload', return_value='https://invalid.example/?signed') as uploads,
                patch.object(video_provider, '_json', side_effect=[{'id': task}, {'status': 'completed'}]) as api,
                patch.object(video_provider, '_save_video', side_effect=download),
            ):
                aid = self.api('POST', '/api/jobs', body, 202)['job']['id']
                self.ctx.worker.step(self.ctx.store.pending()[0])
                sent = json.loads(api.call_args.kwargs['body'])
                self.assertEqual(api.call_args.kwargs['key_file'], key_path)
                for call in uploads.call_args_list:
                    self.assertEqual(call.kwargs['key_file'], key_path)
                self.assertEqual([c.args[0] for c in uploads.call_args_list],
                                 [self.ctx.store.media_path(aid) for aid in refs])
                self.ctx = Context(self.root)
                retry = self.ctx.store.create_job({**body, 'requestId': source + '-retry'})
                self.assertEqual(retry['id'], aid)
                self.ctx.worker.step(self.ctx.store.pending()[0])
                self.assertEqual(api.call_args.kwargs['key_file'], key_path)
                video = self.listing()['main', aid]
                record = video['record']
                self.assertEqual(record['kind'], 'generated')
                self.assertEqual(record['prompt'], sent['prompt'])
                self.assertEqual(record['prompt'], final)
                self.assertEqual([r['assetId'] for r in record['refs']], refs)
                self.assertEqual((record['mode'], record['ratio'], record['duration']), (mode, ratio, 4))
                self.assertEqual(record['duration'], sent['duration'])
                self.assertNotEqual(record['duration'], video['duration'])
                self.assertEqual(record['provider'], sent['provider']['provider_id'])
                self.assertEqual(record['audio'], sent['generate_audio'])
                self.assertEqual(record['resolution'], sent['resolution'])
                self.assertEqual(record['model'], sent['model'])
                self.assertEqual(record['taskId'], task)
                self.assertNotIn('signed', json.dumps(video))
                self.api('PUT', f'/api/projects/main/videos/{aid}/prompt',
                         {'kind': 'generated', 'prompt': '覆盖'}, 409)
