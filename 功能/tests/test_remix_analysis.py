"""Offline ingestion and analysis. No service, external network or project mutations."""
import io
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from server import remix_analysis as ra

WORK_ID = '7707983827809589922'
MODAL = f'https://www.douyin.com/user/self?modal_id={WORK_ID}&showTab=like'
CANONICAL = f'https://www.douyin.com/video/{WORK_ID}'


def response(code, payload=b'', **headers):
    conn = MagicMock()
    reply = conn.getresponse.return_value.__enter__.return_value
    reply.getheader.side_effect = headers.get
    reply.status = code
    reply.length = len(payload)
    reply.read1.side_effect = io.BytesIO(payload).read1
    return conn


class RemixAnalysisTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.target = self.root/'source.mp4'
        self.out = self.root/'analysis'

    def test_canonical_no_credential_or_signature_storage(self):
        self.assertEqual(ra.canonical_link('复制此链接 ' + MODAL + ' 打开抖音'), CANONICAL)
        self.assertEqual(ra.canonical_link(CANONICAL + '?token=unused'), CANONICAL)
        self.assertEqual(ra.canonical_link('https://example.com/vid.mp4?auth=unused'), '')
        for invalid in [f'{CANONICAL}?modal_id=7000000000000000000', MODAL + ' ' + CANONICAL,
                        'ftp://127.0.0.1', 'https://user:pass@example.com/video', 'http://example.org:9999/video']:
            with self.subTest(url=invalid), self.assertRaises(ValueError):
                ra.canonical_link(invalid)

    def test_redirect_to_private_network_refused(self):
        addresses = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443)),
                     (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 443))]
        with patch.object(socket, 'getaddrinfo', return_value=addresses), self.assertRaisesRegex(ValueError, '公网'):
            ra.import_link('https://example.com/clip', self.root, self.target)
        redirect = response(302, Location='https://[::1]/admin')
        with patch.object(ra, '_connection', side_effect=[redirect, ValueError('公网')]) as connect:
            with self.assertRaisesRegex(ValueError, '公网'):
                ra.import_link('https://example.com/clip', self.root, self.target)
            self.assertEqual(connect.call_args.args[0].hostname, '::1')
        for private in ('127.0.0.1', '0.0.0.0', '224.1.2.3', '10.1.1.2', '169.254.169.254',
                        '::1', '::ffff:127.0.0.1', '64:ff9b::127.0.0.1', 'fc00::1'):
            with self.subTest(address=private), self.assertRaises(ValueError):
                ra._endpoint(private, 443)
        self.assertFalse(self.target.exists())

    def test_direct_video_limits_and_anonymous_fetch(self):
        link = 'https://cdn.example.org/视频.mp4?token=short-lived'
        conn = response(200, b'0000ftyp'+b'0'*50)
        with patch.object(ra, '_connection', return_value=conn), patch.object(ra, 'MAX_BYTES', 40):
            with self.assertRaisesRegex(ValueError, '512'):
                ra.import_link(link, self.root, self.target)
        self.assertFalse(self.target.exists())
        html = response(200, b'<html>login</html>', **{'Content-Type': 'text/html'})
        with patch.object(ra, '_connection', return_value=html), self.assertRaisesRegex(ValueError, '补传'):
            ra.import_link(link, self.root, self.target)
        self.clip(self.root/'clip.mp4')
        conn = response(200, (self.root/'clip.mp4').read_bytes())
        with patch.object(ra, '_connection', return_value=conn):
            info = ra.import_link(link, self.root, self.target)
        self.assertEqual(info, dict(origin='direct', sourceId='', url=''))
        self.assertFalse({'cookie', 'authorization', 'referer'} & {k.lower() for k in conn.request.call_args.kwargs['headers']})
        self.assertIn('%E8%A7%86%E9%A2%91.mp4', conn.request.call_args.args[1])

    def test_stale_work_and_draft_reuse_without_network(self):
        draft = self.root/'功能/data/remix'/('a'*32)
        draft.mkdir(parents=True)
        source = draft/'source.mp4'
        source.write_bytes(b'archived')
        data = dict(link=CANONICAL, analysis=dict(sha256=ra._sha(source)))
        (draft/'state.json').write_text(json.dumps(data))
        with patch.object(ra, '_connection', side_effect=AssertionError):
            self.assertEqual(ra.import_link(MODAL, self.root, self.target)['sourceId'], WORK_ID)
            self.assertEqual(self.target.read_bytes(), b'archived')
            source.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, '补传'):
                ra.import_link(MODAL, self.root, self.root/'copy.mp4')

    def clip(self, path):
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'color=white:s=320x256:d=2',
                        '-f', 'lavfi', '-i', 'color=black:s=320x256:d=2',
                        '-filter_complex', '[0:v][1:v]concat=n=2:v=1:a=0', '-c:v', 'libx264', path],
                       check=True, timeout=20)

    def test_real_video_and_scene_boundaries(self):
        self.clip(self.target)
        def frames(paths):
            return [dict(labels=['forest'] if i < len(paths)//2 else ['office'], faces=2,
                         centers=[.2, .8]) for i in range(len(paths))]
        with patch.object(ra, '_visual', side_effect=frames):
            data = ra.analyze(self.target, self.out, workspace=self.root)
        self.assertEqual((data['width'], data['height'], data['duration']), (320, 256, 4.0))
        self.assertEqual(data['audio']['speech'], 'no')
        self.assertEqual([x['start'] for x in data['timeline']], [0, 2])
        self.assertEqual([x['name'] for x in data['scenes']], ['树林', '办公室'])
        self.assertEqual(len(data['cast']), 2)
        self.assertIn('画左', data['cast'][0]['track'])
        self.assertTrue((self.out/data['preview']).is_file())
        for row in data['scenes'] + data['timeline']:
            self.assertTrue((self.out/row['frame']).read_bytes().startswith(b'\xff\xd8'))

    def test_spec_reuse_requires_matching_sha_and_local_files(self):
        run = self.root/'项目/旧版/制作/复刻运行/V1'
        run.mkdir(parents=True)
        self.clip(run/'source.mp4')
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-i', run/'source.mp4',
                        '-frames:v', '1', run/'scene.jpg'], check=True, timeout=20)
        digest = ra._sha(run/'source.mp4')
        spec = dict(source='source.mp4', link=CANONICAL, sourceSha256=digest,
                    scene=dict(name='雪地', image='scene.jpg', look='白色'),
                    cast=[dict(name='访客', look='长发', track='入场', image='scene.jpg')],
                    timeline=[dict(start=0, text='保留入场动作')])
        (run/'spec.json').write_text(json.dumps(spec))
        self.assertEqual(ra.import_link(MODAL, self.root, self.target)['origin'], 'archive')
        data = ra.analyze(self.target, self.out, workspace=self.root)
        self.assertEqual(data['cast'][0]['name'], '访客')
        self.assertEqual(data['timeline'][0]['text'], '保留入场动作')
        images = ra.copy_spec_assets(digest, self.root, self.out)
        self.assertEqual((self.out/images['scene']).read_bytes(), (run/'scene.jpg').read_bytes())
        spec['scene']['image'] = '../V1/scene.jpg'
        (run/'spec.json').write_text(json.dumps(spec))
        self.assertFalse(ra.copy_spec_assets(digest, self.root, self.out))
        (run/'source.mp4').write_bytes(b'changed')
        self.assertFalse(ra._matching_spec(self.root, digest)[1])

    def test_audio_reports_uncertainty_separately(self):
        with patch.object(ra, '_inspect', return_value=[dict(start=0, labels={'music': .9})]):
            sound = ra._sound(self.target, True)
            self.assertEqual((sound['speech'], sound['music']), ('unknown', 'yes'))
        with patch.object(ra, '_inspect', return_value=[dict(start=2.5, labels={'speech': .82})]):
            sound = ra._sound(self.target, True)
            self.assertEqual((sound['speech'], sound['music']), ('yes', 'unknown'))

    def test_reject_playlist_before_invoking_decoders(self):
        self.target.write_bytes(b'#EXTM3U\nfile:///etc/passwd\n')
        with patch.object(ra, '_run') as decode, self.assertRaises(ValueError):
            ra.analyze(self.target, self.out, workspace=self.root)
        decode.assert_not_called()
