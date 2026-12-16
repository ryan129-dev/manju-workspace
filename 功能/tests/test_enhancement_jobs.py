"""Exercise the local enhancement queue through its real HTTP handler and SQLite stores."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

from server.app import Context, SAMPLES
from server.asset_files import import_file
from server.enhancement_jobs import Stopped, flow, sr
from server.media import make_poster, probe
from server.project_library import DATABASE, project_id
from server.store import Problem, Store

if __package__:
    from . import test_project_http
else:
    import test_project_http


def uid():
    return str(uuid.uuid4())


class EnhancementJobTests(unittest.TestCase):
    request = test_project_http.ProjectHTTPTests.request

    @classmethod
    def setUpClass(cls):
        # Playable H.264 fixtures in two sizes and frame rates. No hardware backend or server socket.
        cls.hd_clips = {}
        with tempfile.TemporaryDirectory() as tmp:
            for fps in (24, 60):
                path = Path(tmp) / f'{fps}.mp4'
                subprocess.run([shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg',
                                '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                                f'testsrc2=s=64x48:r={fps}:d=0.5', '-pix_fmt', 'yuv420p',
                                '-c:v', 'libx264', '-preset', 'ultrafast', str(path)],
                               check=True, timeout=30)
                if fps == 24:
                    cls.original = path.read_bytes()
                else:
                    cls.rendered = path.read_bytes()
                    cls.info = probe(path, 'video')
                    poster = Path(tmp) / 'poster.jpg'
                    make_poster(path, poster)
                    cls.poster = poster.read_bytes()
                hd_path = Path(tmp) / f'{fps}hd.mp4'
                subprocess.run([shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg',
                                '-nostdin', '-v', 'error', '-i', str(path),
                                '-vf', 'scale=128:96', '-c:v', 'libx264', '-preset', 'ultrafast',
                                str(hd_path)], check=True, timeout=30)
                cls.hd_clips[fps] = hd_path.read_bytes(), probe(hd_path, 'video')

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.child = self.root / '项目' / '试片'
        self.store = Store(self.child / DATABASE, self.child, SAMPLES)
        self.key = project_id(self.child.name)
        self.base = f'/api/projects/{self.key}'
        self.url = self.base + '/enhancements'
        self.source = self.upload(self.store)
        self.token = uid()
        self.body = {'sourceId': self.source, 'requestId': self.token}
        self.engine = self.mock_flow('engine')
        self.enhance = self.mock_flow('enhance')
        self.enhance.side_effect = self.render
        self.sr_engine = self.mock_flow('engine', sr)
        self.sr_enhance = self.mock_flow('enhance', sr)
        self.sr_enhance.side_effect = self.render_hd
        self.sr_size = self.mock_flow('output_size', sr)
        self.sr_size.return_value = (128, 96)
        self.open_context()

    def open_context(self):
        self.ctx = Context(self.root, providers={})
        self.server = SimpleNamespace(server_port=8791, context=self.ctx)
        self.queue = self.ctx.enhancements
        self.addCleanup(self.queue.close)

    def mock_flow(self, name, backend=flow):
        mock = patch.object(backend, name)
        self.addCleanup(mock.stop)
        return mock.start()

    def upload(self, store, token=None):
        return import_file(store, '源片.mp4', 'video', token or uid(),
                           io.BytesIO(self.original), len(self.original))['id']

    def render(self, path, bundle, update, recipe=None):
        update(40, '本地渲染')
        (bundle / 'video.mp4').write_bytes(self.rendered)
        (bundle / 'poster.jpg').write_bytes(self.poster)
        return dict(self.info), {'targetFps': 60, 'insertedFrames': 18, 'outputFrames': 30}

    def render_hd(self, path, bundle, update, *, fps60):
        update(40, '本地超分')
        fps = 60 if fps60 or path.read_bytes() == self.rendered else 24
        raw, info = self.hd_clips[fps]
        (bundle / 'video.mp4').write_bytes(raw)
        (bundle / 'poster.jpg').write_bytes(self.poster)
        return dict(info), {'targetFps': fps, 'insertedFrames': 18 if fps60 else 0,
                            'outputFrames': fps//2, 'size': [64, 48], 'outputSize': [128, 96],
                            'scaleFactor': 2, 'audioTracks': 0, 'sameAudio': True}

    def api(self, method='GET', path=None, body=None, expected=200):
        code, data = self.request(method, path or self.url, body)
        self.assertEqual(code, expected, data[:500])
        return json.loads(data)

    def submit(self, **options):
        return self.api('POST', self.url, {**self.body, **options}, 202)['job']

    def cancel(self, jid):
        return self.api('POST', f'{self.url}/{jid}/cancel', {})['job']

    def wait_for(self, jid, status):
        deadline = time.monotonic() + 5
        while True:
            jobs = self.api()['jobs']
            for job in jobs:
                if job['id'] == jid and job['status'] == status:
                    return job
            if time.monotonic() >= deadline:
                self.fail(f'expected {jid} to be {status}, got {jobs!r}')
            time.sleep(.01)

    def videos(self):
        return {v['id']: v for v in self.api(path=self.base)['videos']}

    def test_http_validation_and_unavailable_engine(self):
        self.assertEqual(self.api()['jobs'], [])
        self.api('POST', self.url, {}, 400)
        self.api('POST', self.url, {**self.body, 'requestId': 'not-a-uuid'}, 400)
        self.api('POST', self.url, {**self.body, 'sourceId': uid()}, 404)
        self.api('GET', f'{self.url}/{uid()}/cancel', expected=405)
        self.assertEqual(self.request('POST', self.url, self.body, **{'Sec-Fetch-Site': 'cross-site'})[0], 403)
        self.engine.side_effect = Problem('硬件不可用', 503)
        status = self.api()
        self.assertFalse(status['available'])
        self.assertEqual(status['reason'], '硬件不可用')
        self.api('POST', self.url, self.body, 503)
        self.assertEqual(self.api()['jobs'], [])
        self.enhance.assert_not_called()

    def test_modes_isolated_and_linked_to_original_with_correct_specs(self):
        jobs = {mode: self.submit(mode=mode, requestId=uid()) for mode in ('hd', 'hd60', 'fps60')}
        self.assertEqual(len({j['id'] for j in jobs.values()}), 3)
        self.assertEqual(self.submit()['id'], jobs['fps60']['id'])
        self.api('POST', self.url, {**self.body, 'mode': 'hd'}, 400)
        self.queue.start()
        for mode, job in jobs.items():
            self.assertEqual(job['mode'], mode)
            self.assertEqual(self.wait_for(job['id'], 'succeeded')['mode'], mode)
            self.assertEqual(self.submit(mode=mode, requestId=uid())['id'], job['id'])
        self.queue.close()
        self.enhance.assert_called_once()
        self.assertEqual([c.kwargs for c in self.sr_enhance.call_args_list], [{'fps60':False}, {'fps60':True}])
        videos = self.videos()
        prompts = {v['id']: v['record'] for v in self.api(path='/api/video-prompts')['videos']
                   if v['projectId'] == self.key}
        for mode, job in jobs.items():
            video = videos[job['id']]
            record = prompts[job['id']]
            self.assertEqual(record['kind'], 'edited')
            self.assertEqual(record['sources'][0]['videoId'], self.source)
            self.assertEqual(video['fps'], 24 if mode == 'hd' else 60)
            self.assertEqual(video['width'], 64 if mode == 'fps60' else 128)
            self.assertEqual('60 帧' in record['note'], mode != 'hd')
            self.assertEqual('超分' in record['note'], mode != 'fps60')
            self.assertEqual('超分' in video['title'], mode != 'fps60')
            if mode != 'fps60':
                self.assertIn('128 × 96', record['note'])
                self.assertIn('2 倍', record['note'])
        self.assertEqual(self.request('GET', videos[self.source]['url']), (200, self.original))

    def test_hd_eligibility_and_engine_independence(self):
        for mode in ('4k', None, [], 60):
            self.api('POST', self.url, {**self.body, 'mode': mode}, 400)
        self.sr_engine.side_effect = Problem('超分不可用', 503)
        self.assertFalse(self.api()['hdAvailable'])
        self.assertEqual(self.api()['hdReason'], '超分不可用')
        self.api('POST', self.url, {**self.body, 'mode': 'hd'}, 503)
        self.api('POST', self.url, {**self.body, 'mode': 'hd60'}, 503)
        self.assertTrue(self.api()['available'])
        self.submit()
        self.sr_engine.side_effect = None
        self.engine.side_effect = Problem('补帧不可用', 503)
        self.assertTrue(self.api()['hdAvailable'])
        self.api('POST', self.url, {**self.body, 'mode': 'hd60', 'requestId': uid()}, 503)
        self.assertTrue(self.submit(mode='hd', requestId=uid())['id'])
        self.sr_size.side_effect = Problem('尺寸已足够')
        self.api('POST', self.url, {**self.body, 'mode': 'hd', 'requestId': uid()}, 400)
        self.sr_size.assert_called_with(64, 48)

    def test_60fps_input_accepts_only_hd_and_keeps_source_fps(self):
        aid = import_file(self.store, '60.mp4', 'video', uid(),
                          io.BytesIO(self.rendered), len(self.rendered))['id']
        for mode in ('fps60','hd60'):
            self.api('POST', self.url, {**self.body, 'sourceId': aid, 'mode': mode}, 400)
        job = self.submit(mode='hd', sourceId=aid)
        self.queue.start()
        self.wait_for(job['id'], 'succeeded')
        self.assertEqual(self.videos()[job['id']]['fps'], 60)
        self.enhance.assert_not_called()
        self.assertFalse(self.sr_enhance.call_args.kwargs['fps60'])

    def test_hd_legacy_entry_without_video_specs_reads_actual_input(self):
        with self.store.connect(True) as db:
            _, state = self.store._read(db)
            source = next(a for a in state['assets'] if a['id'] == self.source)
            for k in ('width', 'height', 'fps'):
                source.pop(k)
            self.store._write(db, state)
        self.assertEqual(self.submit(mode='hd')['mode'], 'hd')
        self.sr_size.assert_called_once_with(64, 48)

    def test_mode_cancellation_and_restart_are_isolated(self):
        hd = self.submit(mode='hd')
        both = self.submit(mode='hd60', requestId=uid())
        self.cancel(hd['id'])
        with self.ctx.store.connect(True) as db:
            db.execute("UPDATE enhancements SET status='running' WHERE id=?", (both['id'],))
        self.open_context()
        self.queue.start()
        self.assertEqual(self.wait_for(both['id'], 'succeeded')['mode'], 'hd60')
        self.assertEqual(self.submit(mode='hd')['status'], 'cancelled')
        self.assertNotIn(hd['id'], self.videos())
        self.sr_enhance.assert_called_once()
        self.assertTrue(self.sr_enhance.call_args.kwargs['fps60'])

    def test_upgrade_legacy_queue_keeps_request_bindings(self):
        identity, _ = self.queue.project(self.key)
        first = uid()
        with self.ctx.store.connect(True) as db:
            db.execute('ALTER TABLE enhancements DROP COLUMN mode')
            db.execute("INSERT INTO enhancements VALUES(?,?,?,?,'queued',0,'排队中','')",
                       (first, self.key, identity, self.source))
            db.execute("INSERT INTO enhancement_requests VALUES(?,?)", (self.token, first))
        self.open_context()
        self.assertEqual(self.api()['jobs'][0]['mode'], 'fps60')
        self.assertEqual(self.submit()['id'], first)
        self.assertNotEqual(self.submit(mode='hd', requestId=uid())['id'], first)
        self.api('POST', self.url, {**self.body, 'mode': 'hd'}, 400)

    def test_concurrent_submits_idempotency_and_project_isolation(self):
        original = self.submit()
        self.assertEqual(original['status'], 'queued')
        with ThreadPoolExecutor(max_workers=4) as pool:
            replies = list(pool.map(lambda t: self.submit(requestId=t), [self.token, uid(), uid(), uid()]))
        self.assertEqual({job['id'] for job in replies}, {original['id']})
        self.assertEqual(len(self.api()['jobs']), 1)
        main = '/api/projects/main/enhancements'
        self.assertEqual(self.api(path=main)['jobs'], [])
        self.api('POST', main, {**self.body, 'requestId': uid()}, 404)
        self.api('POST', main + '/' + original['id'] + '/cancel', {}, 404)
        self.upload(self.ctx.store, self.source)
        self.api('POST', main, self.body, 400)
        elsewhere = self.api('POST', main, {**self.body, 'requestId': uid()}, 202)['job']
        self.assertNotEqual(elsewhere['id'], original['id'])
        self.assertEqual(self.cancel(original['id'])['status'], 'cancelled')
        self.assertEqual(self.submit()['status'], 'cancelled')
        self.assertEqual(self.api(path=main)['jobs'][0]['status'], 'queued')
        self.enhance.assert_not_called()

    def test_cancel_queued_job_and_reject_reusing_token_for_another_source(self):
        other = self.upload(self.store)
        jid = self.submit()['id']
        self.api('POST', self.url, {**self.body, 'sourceId': other}, 400)
        self.assertEqual(self.cancel(jid)['status'], 'cancelled')
        second = self.submit(sourceId=other, requestId=uid())
        self.queue.start()
        self.wait_for(second['id'], 'succeeded')
        self.queue.close()
        self.assertEqual(self.submit()['status'], 'cancelled')
        self.enhance.assert_called_once()
        self.assertEqual(self.enhance.call_args.args[0], self.ctx.library.media(self.key, other, None))
        self.assertNotIn(jid, self.videos())

    def test_result_readable_and_original_unchanged(self):
        before = self.videos()
        original_file = self.ctx.library.media(self.key, self.source, None)
        original_stat = original_file.stat()
        jid = self.submit()['id']
        self.queue.start()
        result = self.wait_for(jid, 'succeeded')
        self.assertEqual((result['progress'], result['resultId']), (100, jid))
        self.assertEqual(self.submit()['id'], jid)
        self.assertEqual(self.submit(requestId=uid())['id'], jid)
        self.assertEqual(self.cancel(jid)['status'], 'succeeded')
        self.enhance.assert_called_once()
        videos = self.videos()
        self.assertEqual(set(videos) - set(before), {jid})
        self.assertEqual(before[self.source], videos[self.source])
        self.assertEqual(original_file.read_bytes(), self.original)
        self.assertEqual(original_file.stat().st_mtime_ns, original_stat.st_mtime_ns)
        video = videos[jid]
        self.assertEqual(video['fps'], 60)
        self.assertEqual(self.request('GET', video['url']), (200, self.rendered))
        self.assertEqual(self.request('GET', video['url'], Range='bytes=8-31'), (206, self.rendered[8:32]))
        self.assertEqual(self.request('GET', video['posterUrl']), (200, self.poster))
        self.assertTrue(self.request('GET', video['thumbUrl'])[1].startswith(b'\xff\xd8'))
        self.assertEqual(self.request('GET', f'/api/projects/main/media/{jid}')[0], 404)
        asset = next(a for a in self.store.snapshot()['state']['assets'] if a['id'] == jid)
        self.assertEqual(asset['enhancement']['sourceId'], self.source)
        self.assertEqual(asset['enhancement']['sourceSha256'], hashlib.sha256(self.original).hexdigest())
        self.assertEqual(asset['enhancement']['metrics']['insertedFrames'], 18)
        self.assertEqual(self.ctx.store.snapshot(True)['jobs'], [])

    def test_cancel_at_render_completion_blocks_install(self):
        rendered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        def paused(*args, **kwargs):
            result = self.render(*args, **kwargs)
            rendered.set()
            self.assertTrue(release.wait(5))
            return result

        self.enhance.side_effect = paused
        jid = self.submit()['id']
        self.queue.start()
        self.assertTrue(rendered.wait(5))
        self.assertEqual(self.submit(requestId=uid())['id'], jid)
        self.assertEqual(self.cancel(jid)['status'], 'cancelled')
        self.assertEqual(self.cancel(jid)['resultId'], '')
        release.set()
        retry = self.submit(requestId=uid())
        self.assertNotEqual(retry['id'], jid)
        self.wait_for(retry['id'], 'succeeded')
        self.queue.close()
        self.assertNotIn(jid, self.videos())
        folders = self.child / '资产' / '工作台生成'
        self.assertFalse((folders / jid).exists())
        self.assertFalse(list(folders.glob('.flow-*')))
        self.assertEqual(self.submit()['status'], 'cancelled')

    def test_failure_is_retryable_only_with_a_fresh_token(self):
        def fail(path, bundle, update, *args, **kwargs):
            (bundle / 'video.mp4').write_bytes(b'partial')
            raise RuntimeError('internal details')

        before = self.videos()
        self.enhance.side_effect = fail
        jid = self.submit()['id']
        with self.assertLogs(level='ERROR'):
            self.queue.start()
            error = self.wait_for(jid, 'failed')
        self.assertTrue(error['error'])
        self.assertNotIn('internal details', error['error'])
        self.assertEqual(self.videos(), before)
        self.assertEqual(self.submit()['id'], jid)
        self.enhance.side_effect = self.render
        retry = self.submit(requestId=uid())
        self.assertNotEqual(retry['id'], jid)
        self.wait_for(retry['id'], 'succeeded')
        self.assertEqual(self.enhance.call_count, 2)

    def interrupt_after_rename(self):
        jid = self.submit()['id']
        renamed = threading.Event()

        def interrupt(store, asset, bundle, *args, **kwargs):
            bundle.rename(bundle.parent.parent / asset['id'])
            renamed.set()
            raise Stopped()

        with patch.object(Store, 'install_import', autospec=True, side_effect=interrupt):
            self.queue.start()
            self.assertTrue(renamed.wait(5))
            self.queue.close()
        self.assertEqual(self.api()['jobs'][0]['status'], 'running')
        self.assertNotIn(jid, self.videos())
        self.open_context()
        return jid

    def test_recover_bundle_renamed_before_database_commit(self):
        jid = self.interrupt_after_rename()
        self.queue.start()
        self.wait_for(jid, 'succeeded')
        self.assertEqual(self.submit()['id'], jid)
        self.assertEqual(self.request('GET', self.videos()[jid]['url']), (200, self.rendered))
        self.enhance.assert_called_once()

    def test_recovery_refuses_staged_output_if_source_changed(self):
        jid = self.interrupt_after_rename()
        self.ctx.library.media(self.key, self.source, None).write_bytes(self.rendered)
        with self.assertLogs(level='ERROR'):
            self.queue.start()
            self.wait_for(jid, 'failed')
        self.assertNotIn(jid, self.videos())
        self.enhance.assert_called_once()

    def test_recovery_refuses_different_enhancement_mode(self):
        jid = self.interrupt_after_rename()
        path = self.child / '资产' / '工作台生成' / jid / 'meta.json'
        data = json.loads(path.read_bytes())
        data['enhancement']['mode'] = 'hd'
        path.write_text(json.dumps(data), encoding='utf-8')
        with self.assertLogs(level='ERROR'):
            self.queue.start()
            self.wait_for(jid, 'failed')
        self.assertNotIn(jid, self.videos())
        self.sr_enhance.assert_not_called()

    def test_project_recreated_under_same_name_does_not_inherit_job(self):
        jid = self.submit()['id']
        self.child.rename(self.root / '旧副本')
        replacement = Store(self.child / DATABASE, self.child, SAMPLES)
        self.upload(replacement, self.source)
        self.assertEqual(self.api()['jobs'], [])
        self.api('POST', self.url + '/' + jid + '/cancel', {}, 404)
        self.api('POST', self.url, self.body, 400)
        with self.assertLogs(level='ERROR'):
            self.queue.start()
            new = self.submit(requestId=uid())
            self.wait_for(new['id'], 'succeeded')
        self.assertNotIn(jid, self.videos())
        self.enhance.assert_called_once()

    def test_install_wins_late_cancel_and_resubmit(self):
        entering, proceed = threading.Event(), threading.Event()
        original = Store.install_import
        jid = self.submit()['id']

        def pause(store, *args, **kwargs):
            entering.set()
            self.assertTrue(proceed.wait(5))
            return original(store, *args, **kwargs)

        with patch.object(Store, 'install_import', autospec=True, side_effect=pause):
            self.queue.start()
            self.assertTrue(entering.wait(5))
            with ThreadPoolExecutor(max_workers=2) as pool:
                cancel = pool.submit(self.cancel, jid)
                submit = pool.submit(self.submit, requestId=uid())
                proceed.set()
                for reply in (cancel.result(timeout=5), submit.result(timeout=5)):
                    self.assertEqual((reply['id'], reply['status']), (jid, 'succeeded'))
        self.assertIn(jid, self.videos())
        self.enhance.assert_called_once()

    def test_shutdown_preserves_unfinished_job_without_publishing(self):
        jid = self.submit()['id']
        started = threading.Event()

        def incomplete(path, bundle, update, *args, **kwargs):
            update(29, '处理中')
            started.set()
            self.assertTrue(self.queue.stop.wait(5))
            update(42, '收到退出通知')
            self.fail('queue shutdown should interrupt the worker')

        self.enhance.side_effect = incomplete
        self.queue.start()
        self.assertTrue(started.wait(5))
        self.queue.close()
        self.assertNotIn(jid, self.videos())
        self.open_context()
        self.enhance.side_effect = self.render
        self.queue.start()
        self.wait_for(jid, 'succeeded')
        self.assertEqual(self.enhance.call_count, 2)
        self.assertEqual(self.submit()['id'], jid)
