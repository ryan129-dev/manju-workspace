import json
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

from server.app import Context, Handler, SAMPLES
from server.project_library import ProjectLibrary, project_id
from server.store import Store, dump
from test_project_http import MemorySocket


class ProjectLibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.ctx = Context(self.root, providers={})
        self.sub = self.root / '项目' / '门神'
        self.store = Store(self.sub / '功能/data/studio.db', self.sub, SAMPLES)
        self.key = project_id(self.sub.name)
        self.raw = '# 门神\n\n阿满推开门。'.encode()
        with self.store.connect(True) as db:
            state = {'projectName': '门神', 'localProjects': [{'name': '门神', 'port': 8794}],
                     'script': {'title': '门神', 'text': '拍摄工作稿'}, 'shots': [], 'assets': []}
            db.execute('UPDATE project SET body=?', (dump(state),))
        script_args = urlencode({'name': '门神.md', 'type': '剧本', 'requestId': str(uuid.uuid4())})
        status, body = self.request('POST', f'/api/projects/{self.key}/assets/file?{script_args}', self.raw,
                                    **{'Content-Type': 'application/octet-stream'})
        self.assertEqual(status, 201)
        self.script = json.loads(body)['id']

    def request(self, method, path, data=b'', **headers):
        headers.update({'Host': '127.0.0.1:8791', 'Content-Length': len(data)})
        lines = [f'{method} {path} HTTP/1.0', *(f'{k}: {v}' for k, v in headers.items())]
        sock = MemorySocket(('\r\n'.join(lines)+'\r\n\r\n').encode() + data)
        Handler(sock, ('127.0.0.1', 123), SimpleNamespace(context=self.ctx, server_port=8791))
        header, content = bytes(sock.response).split(b'\r\n\r\n', 1)
        return int(header.split()[1]), content

    def get(self, path):
        return self.request('GET', path)

    def test_offline_and_scoped_readers(self):
        (self.root / '项目' / '只有目录').mkdir()
        (self.root / '项目' / '别名').symlink_to(self.sub, target_is_directory=True)
        catalog = json.loads(self.get('/api/projects')[1])
        self.assertEqual(catalog['currentId'], 'main')
        self.assertEqual([p['id'] for p in catalog['projects']], [self.key, 'main'])
        summary = catalog['projects'][0]
        self.assertEqual((summary['scriptCount'], summary['imageCount'], summary['shotCount']), (2, 0, 0))
        details = json.loads(self.get('/api/projects/'+self.key)[1])
        self.assertNotIn('editorUrl', details)
        self.assertEqual(details['script']['text'], '拍摄工作稿')
        original = details['scripts'][0]
        self.assertEqual(original['importSignature'], ['门神.md'])
        self.assertEqual(self.get(original['url']), (200, self.raw))
        self.assertEqual(self.get(original['url']+'/thumb')[0], 404)
        self.assertEqual(self.get('/api/projects/main/media/'+self.script)[0], 404)
        self.assertEqual(self.get('/api/projects/'+self.key+'/media/scene')[0], 404)
        self.assertEqual(ProjectLibrary(self.sub, SAMPLES).entries(8794)['currentId'], self.key)

    def test_project_cache_tracks_new_revisions_and_hidden_assets(self):
        base = '/api/projects/'+self.key
        self.get(base+'/media/'+self.script)
        with self.store.connect(True) as db:
            _, state = self.store._read(db)
            state['assets'][0]['trashed'] = True
            self.store._write(db, state)
        self.assertEqual(self.get(base+'/media/'+self.script)[0], 404)
        details = json.loads(self.get('/api/projects/main')[1])
        self.assertNotIn('editorUrl', details)
        scene = next(a for a in details['images'] if a['id'] == 'scene')
        self.assertEqual(self.get(scene['url']), (200, (SAMPLES/'scene.webp').read_bytes()))
        status, preview = self.get(scene['thumbUrl'])
        self.assertEqual(status, 200)
        self.assertTrue(preview.startswith(b'\xff\xd8'))
        self.assertNotIn('clip', [a['id'] for a in details['images']])

    def test_video_archives_and_plays_in_the_selected_project(self):
        base = '/api/projects/'+self.key
        self.assertEqual(json.loads(self.get(base)[1])['videos'], [])
        data = (SAMPLES / 'preview.mp4').read_bytes()
        args = urlencode({'name': '第一版.mp4', 'type': 'video', 'requestId': str(uuid.uuid4())})
        upload = base+'/assets/file?'+args
        headers = {'Content-Type': 'application/octet-stream'}
        status, packet = self.request('POST', upload, data, **headers)
        self.assertEqual(status, 201)
        self.assertEqual(self.request('POST', upload, data, **headers), (201, packet))

        details = json.loads(self.get(base)[1])
        self.assertEqual(details['videoCount'], 1)
        video, = details['videos']
        self.assertEqual((video['id'], video['title']), (json.loads(packet)['id'], '第一版'))
        self.assertGreater(video['duration'], 0)
        self.assertEqual(self.request('GET', video['url'], Range='bytes=0-31'), (206, data[:32]))
        self.assertTrue(self.get(video['posterUrl'])[1].startswith(b'\xff\xd8'))
        self.assertTrue(self.get(video['thumbUrl'])[1].startswith(b'\xff\xd8'))
        self.assertEqual(self.get('/api/projects/main/media/'+video['id'])[0], 404)
        self.assertEqual(self.get('/api/media/'+video['id'])[0], 404)
        missing = '/api/projects/'+project_id('不存在')+'/assets/file?'+args
        self.assertEqual(self.request('POST', missing, data, **headers)[0], 404)

    def test_registered_media_cannot_escape_its_project(self):
        outside = self.root / 'private.md'
        outside.write_text('private')
        with self.store.connect(True) as db:
            db.execute('UPDATE media SET file=? WHERE asset_id=?', (str(outside), self.script))
        self.assertEqual(self.get('/api/projects/'+self.key+'/media/'+self.script)[0], 404)
