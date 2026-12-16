"""Offline production-path checks with in-memory local HTTP and a stubbed video provider."""
import io
import json
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import uuid

from server import media
from server.remix_render import Archive, Problem, RemixRender, _video


class RemixRenderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.draft = self.root / '功能/data/remix' / uuid.uuid4().hex
        self.draft.mkdir(parents=True)
        self.run_dir = self.draft / 'runs' / uuid.uuid4().hex
        self.render = RemixRender(self.root, 8791)
        self.provider = Mock()
        stub = patch.object(RemixRender, '_gateway', return_value=self.provider)
        self.gateway = stub.start()
        self.addCleanup(stub.stop)
        self.config = dict(title='第一版', projectName='测试项目', source=str(self.draft / 'source.mp4'),
                           start=1, duration=2, ratio='16:9', resolution='480p', audio=True, voice=True,
                           voiceText='留步', bgm=True, music='弦乐', instructions='保持光色',
                           cast=[dict(name='阿星', look='红衣', track='最先抬手的人', image=self.image('red'))],
                           scenes=[dict(name='不出现', start=0, end=.9),
                                   dict(name='庭院', start=.9, end=2, image=self.image('green')),
                                   dict(name='回廊', start=2, end=4, image=self.image('blue'))],
                           timeline=[dict(start=0, end=.8, text='片头'),
                                     dict(start=.9, end=1.5, text='停步'), dict(start=1.5, end=3.2, text='转身')])
        media._run('ffmpeg', ['-nostdin', '-f', 'lavfi', '-i', 'testsrc2=s=480x270:r=24:d=3.5',
                              '-f', 'lavfi', '-i', 'sine=d=3.5', '-c:v', 'libx264', '-preset', 'ultrafast',
                              '-c:a', 'aac', '-pix_fmt', 'yuv420p', self.config['source']], 30)

    def image(self, color):
        path = str(self.draft / (color + '.png'))
        media._run('ffmpeg', ['-nostdin', '-f', 'lavfi', '-i', f'color={color}:s=320x320',
                              '-frames:v', '1', path], 30)
        return path

    def test_preview_and_prepare_stay_local_clip_timeline_and_mute(self):
        initial = self.render.preview(self.config)
        self.assertEqual(initial['errors'], [])
        self.assertEqual(initial['billableSeconds'], 4)
        self.assertIn('0.00–0.50 秒　停步', initial['prompt'])
        self.assertIn('0.50–2.00 秒　转身', initial['prompt'])
        self.assertNotIn('片头', initial['prompt'])
        self.assertIn('留步', initial['prompt'])
        self.assertIn('弦乐', initial['prompt'])
        self.assertEqual([i['title'] for i in initial['refs'][:-1]], ['阿星', '庭院', '回廊'])
        self.assertEqual([i['slot'] for i in initial['refs'][:-1]], [0, 1, 2])
        same_scene = dict(self.config['scenes'][1], start=2.8, end=3.5)
        repeat = self.render.preview(dict(self.config, scenes=self.config['scenes'] + [same_scene]))
        self.assertEqual(initial['refs'], repeat['refs'])
        self.assertEqual(repeat['prompt'].count('@图2'), 2)
        self.assertTrue(self.render.preview(dict(self.config, start=1.9))['errors'])
        self.assertTrue(_video(Path(self.config['source']))['audio'])
        frozen = self.render.prepare(self.run_dir, self.config)
        self.assertEqual(frozen['payload'], initial['payload'])
        self.assertEqual(frozen['status'], 'prepared')
        self.assertEqual(frozen['frames'], 60)
        self.assertFalse(_video(self.run_dir / 'reference.mp4')['audio'])
        self.assertFalse((self.root / '项目').exists())
        with self.assertRaises(Problem):
            self.render.submit(self.run_dir, '0'*64)
        (self.run_dir / 'inputs/01.png').write_bytes(b'changed')
        with self.assertRaises(Problem):
            self.render.submit(self.run_dir, frozen['planSha256'])
        self.gateway.assert_not_called()

    def test_missing_still_custom_prompt_and_escape_prevention(self):
        self.config['cast'][0]['image'] = ''
        initial = self.render.preview(self.config)
        self.assertIn('@图1', initial['prompt'])
        self.assertFalse(initial['refs'][0]['ready'])
        self.assertTrue(initial['errors'])
        with self.assertRaises(Problem):
            self.render.prepare(self.run_dir, self.config)
        self.config.update(prompt='不完整的 @视频1')
        self.assertTrue(any('编号' in e for e in self.render.preview(self.config)['errors']))
        outside = self.root / 'external.png'
        shutil.copyfile(self.draft / 'red.png', outside)
        linked = self.draft / 'linked.png'
        linked.symlink_to(outside)
        self.config.update(prompt='@图1、@图2、@图3，跟随 @视频1')
        for invalid in (outside, linked):
            self.config['cast'][0]['image'] = str(invalid)
            with self.assertRaises(Problem):
                self.render.prepare(self.run_dir, self.config)
        self.config['cast'][0]['image'] = str(self.draft / 'red.png')
        with self.assertRaises(Problem):
            self.render.prepare(self.root / 'outside', self.config)
        with self.assertRaisesRegex(Problem, '原片与分析'):
            self.render.prepare(self.run_dir, dict(self.config, sourceSha256='a'*64))
        self.gateway.assert_not_called()

    def test_timeout_keeps_durable_guard_against_resubmit_and_sibling(self):
        self.config.update(audio=False, resolution='720p', duration=4, start=0, cast=[], scenes=[])
        a = self.render.prepare(self.run_dir, self.config)
        self.assertEqual(a['tailAdjustment'], .5)
        self.assertFalse(a['payload']['generate_audio'])
        self.assertNotIn('弦乐', a['prompt'])
        other = self.run_dir.with_name(uuid.uuid4().hex)
        b = self.render.prepare(other, self.config)
        self.provider._json.side_effect = [dict(url='https://example.com/private'),
                                           TimeoutError('https://example.com/private')]
        with patch.object(Archive, 'inputs'):
            status = self.render.submit(self.run_dir, a['planSha256'])
            self.assertEqual(status['status'], 'unknown')
            self.assertNotIn('private', (self.run_dir / 'receipt.json').read_text())
            self.assertEqual(self.render.submit(self.run_dir, a['planSha256'])['status'], 'unknown')
            self.assertEqual(self.render.poll(self.run_dir)['status'], 'unknown')
            with self.assertRaises(Problem):
                self.render.submit(other, b['planSha256'])
        self.assertEqual(self.provider._json.call_count, 2)

    def test_confirmed_http_rejection_is_safe_and_never_replayed(self):
        cfg = dict(self.config, cast=[], scenes=[])
        frozen = self.render.prepare(self.run_dir, cfg)
        self.provider._json.side_effect = [dict(url='https://example.com/private'),
                                           RuntimeError('GlobalRouter HTTP 422（模型不接受当前参数或参考图） · private')]
        with patch.object(Archive, 'inputs'):
            result = self.render.submit(self.run_dir, frozen['planSha256'])
            self.assertEqual(result['status'], 'failed')
            self.assertIn('422', result['warning'])
            self.assertNotIn('private', result['warning'])
            self.assertEqual(result, self.render.submit(self.run_dir, frozen['planSha256']))
        self.assertEqual(self.provider._json.call_count, 2)

    def _mock_http(self):
        from server.app import Context, Handler
        server = SimpleNamespace(context=Context(self.root), server_port=8791)

        def request(method, path, data, headers):
            data = data or b''
            head = (f'{method} {path} HTTP/1.0\r\nHost: 127.0.0.1:8791\r\nContent-Length: {len(data)}\r\n'
                    f'Content-Type: {headers["Content-Type"]}\r\n\r\n')
            response = bytearray()
            sock = SimpleNamespace(makefile=lambda *args: io.BytesIO(head.encode() + data), sendall=response.extend)
            Handler(sock, ('127.0.0.1', 12345), server)
            head, body = bytes(response).split(b'\r\n\r\n', 1)
            http.getresponse.return_value = SimpleNamespace(status=int(head.split()[1]), read=lambda: body)

        http = Mock()
        http.request.side_effect = request
        stub = patch('server.remix_render_archive.http.client.HTTPConnection', return_value=http)
        stub.start()
        self.addCleanup(stub.stop)
        return server.context

    def test_mocked_submission_order_price_recovery_and_archived_prompt(self):
        ctx = self._mock_http()
        prompt = '参考 @图1 @图2 @图3 及 @视频1。保留脚步声。'
        self.config['prompt'] = prompt
        frozen = self.render.prepare(self.run_dir, self.config)
        urls = [f'https://example.com/{n}?token=private' for n in range(4)]
        self.provider._json.side_effect = [
            *[dict(url=url) for url in urls], dict(id='task_123'),
            dict(status='running'), dict(status='completed', id='task_123', response='private',
                usage=dict(input_duration=2, output_duration=2, billable_duration=4, cost=.96,
                           currency='CNY', account='private', secret=123))]
        self.provider._download.side_effect = lambda _, file: shutil.copyfile(self.run_dir / 'reference.mp4', file)
        sent = self.render.submit(self.run_dir, frozen['planSha256'])
        self.assertEqual(sent['status'], 'accepted')
        wire = self.provider._json.call_args
        self.assertEqual(wire.args[0], '/videos')
        self.assertEqual(wire.kwargs['job_id'], sent['requestId'])
        payload = json.loads(wire.kwargs['body'])
        self.assertEqual(payload['prompt'], prompt)
        self.assertEqual([r[r['type']]['url'] for r in payload['input_references']], urls)
        self.assertEqual(self.render.submit(self.run_dir, frozen['planSha256'])['id'], 'task_123')
        self.assertEqual(self.render.poll(self.run_dir)['status'], 'processing')
        with patch.object(Archive, 'result', side_effect=ConnectionError('disconnect')):
            with self.assertRaises(Problem):
                self.render.poll(self.run_dir)
        recovered = RemixRender(self.root, 8791)
        self.assertEqual(recovered.status(self.run_dir)['status'], 'archiving')
        result = recovered.poll(self.run_dir)
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['types'], ['image_url'] * 3 + ['video_url'])
        self.assertEqual(result['usage'], dict(input_duration=2, output_duration=2, billable_duration=4,
                                               cost=.96, currency='CNY'))
        self.assertEqual(result, recovered.poll(self.run_dir))
        self.assertEqual(self.provider._json.call_count, 7)
        self.provider._download.assert_called_once()
        pid = result['projectId']
        detail = ctx.library.detail(pid, 8791)
        self.assertEqual(detail['videos'][0]['id'], result['videoId'])
        self.assertEqual(len(detail['images']), 3)
        self.assertEqual(len(detail['scripts']), 1)
        record = next(v['record'] for v in ctx.prompts.listing()['videos'] if v['id'] == result['videoId'])
        self.assertEqual(record['prompt'], prompt)
        self.assertEqual(record['refs'][1]['title'], '图2 · 庭院')
        self.assertTrue(record['refs'][-1]['resourceId'].startswith('video-'))
        for path in self.root.rglob('*.json'):
            self.assertNotIn('private', path.read_text())

    def test_same_name_collision_and_retry_after_upload_interruption(self):
        ctx = self._mock_http()
        self.config.update(cast=[], scenes=[])
        frozen = self.render.prepare(self.run_dir, self.config)
        other = self.run_dir.with_name(uuid.uuid4().hex)
        also_new = self.render.prepare(other, self.config)
        self.provider._json.side_effect = [TimeoutError('private'), dict(url='https://example.com/private'),
                                           dict(id='task_456'), dict(id='task_456', status='failed')]
        with self.assertRaisesRegex(Problem, 'TimeoutError'):
            self.render.submit(self.run_dir, frozen['planSha256'])
        self.assertEqual(self.render.status(self.run_dir)['status'], 'prepared')
        with self.assertRaisesRegex(Problem, '同名项目'):
            self.render.submit(other, also_new['planSha256'])
        new_run = self.run_dir.with_name(uuid.uuid4().hex)
        with self.assertRaisesRegex(Problem, '选择已有项目'):
            self.render.prepare(new_run, self.config)
        saved = self.render.submit(self.run_dir, frozen['planSha256'])
        self.assertEqual(saved['id'], 'task_456')
        self.assertEqual(self.render.poll(self.run_dir)['status'], 'failed')
        self.assertEqual(len(ctx.library.detail(saved['projectId'], 8791)['scripts']), 1)
        explicit = self.render.prepare(new_run, dict(self.config, projectId=saved['projectId']))
        self.assertEqual(saved['projectId'], explicit['projectId'])
