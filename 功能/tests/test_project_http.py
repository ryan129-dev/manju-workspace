"""Exercise the HTTP contract through a request stream without opening a listening socket."""
import base64
import io
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from server.app import Context, Handler, SAMPLES


class MemorySocket:
    def __init__(self, request):
        self.request = io.BytesIO(request)
        self.response = bytearray()

    def makefile(self, *args):
        return self.request

    def sendall(self, data):
        self.response.extend(data)


class ProjectHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.server = SimpleNamespace(context=Context(self.root), server_port=8791)

    def request(self, method, path, body=None, **headers):
        payload = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else b''
        headers.setdefault('Content-Type','application/json')
        headers.update({'Host':'127.0.0.1:8791','Content-Length':str(len(payload))})
        lines = [f'{method} {path} HTTP/1.0', *(f'{k}: {v}' for k,v in headers.items())]
        socket = MemorySocket(('\r\n'.join(lines)+'\r\n\r\n').encode() + payload)
        Handler(socket, ('127.0.0.1',12345), self.server)
        header, content = bytes(socket.response).split(b'\r\n\r\n',1)
        return int(header.split()[1]), content

    def test_project_cold_start_and_stale_write(self):
        _, raw = self.request('GET','/api/project')
        old = json.loads(raw)
        edit = json.loads(raw)
        state = edit['state']
        state['script']['text'] = '外景，云海。金环落入水面。'
        state['shots'][1]['desc'] = '近景，涟漪向外散去。'
        state['graphs'][1]['nodes'][0]['x'] = -70
        state['graphs'][1]['edges'].pop()
        code, saved = self.request('PUT','/api/project',edit)
        self.assertEqual(code,200)
        self.server.context = Context(self.root)
        self.assertEqual(self.request('GET','/api/project'),(200,saved))
        code, conflict = self.request('PUT','/api/project',old)
        self.assertEqual(code,409)
        self.assertEqual(json.loads(conflict)['state'],json.loads(saved)['state'])

    def upload(self, filename, kind, data, token):
        from urllib.parse import urlencode
        path='/api/assets/file?'+urlencode({'type':kind,'name':filename,'requestId':token})
        code,raw=self.request('POST',path,data,**{'Content-Type':'application/octet-stream'})
        return code,json.loads(raw)

    def test_empty_storyboard_persists_and_accepts_a_new_first_shot(self):
        _, raw = self.request('GET','/api/project')
        original = json.loads(raw)
        packet = json.loads(raw)
        state = packet['state']
        state['shots'] = []
        self.assertEqual(self.request('PUT','/api/project',packet)[0],400)
        state['graphs'] = []
        state['nodePrompts'] = {}
        code, raw = self.request('PUT','/api/project',packet)
        self.assertEqual(code,200)
        self.server.context = Context(self.root)
        self.assertEqual(self.request('GET','/api/project'),(200,raw))
        self.assertEqual(self.request('PUT','/api/project',original)[0],409)

        packet = json.loads(raw)
        self.assertEqual(packet['state']['assets'],original['state']['assets'])
        shot = {**original['state']['shots'][0], 'id':'new-first'}
        graph = {**original['state']['graphs'][0], 'shotId':shot['id']}
        packet['state']['shots'].append(shot)
        packet['state']['graphs'].append(graph)
        code, raw = self.request('PUT','/api/project',packet)
        self.assertEqual(code,200)
        self.assertEqual(json.loads(raw)['state']['shots'],[shot])

    def test_file_import_retry_original_and_thumbnail(self):
        raw=(SAMPLES/'scene.webp').read_bytes()
        token=str(uuid.uuid4())
        code,packet=self.upload('云海.webp','场景',raw,token)
        self.assertEqual(code,201)
        self.assertEqual(self.upload('云海.webp','场景',raw,token),(201,packet))
        self.assertEqual(self.upload('other.webp','image',raw,token)[0],400)
        self.assertEqual(self.upload('broken.png','image',b'bad',str(uuid.uuid4()))[0],400)
        self.assertEqual(len(list((self.root/'资产/本地导入').iterdir())),1)
        asset=json.loads(self.request('GET','/api/project')[1])['state']['assets'][-1]
        self.assertEqual(packet['id'],asset['id'])
        self.assertEqual(self.request('GET',asset['url']),(200,raw))
        code,preview=self.request('GET',asset['url']+'/thumb')
        self.assertEqual(code,200)
        self.assertTrue(preview.startswith(bytes.fromhex('ffd8ff')))

    def test_video_capability_checks_the_saved_project_profile(self):
        image, video = Mock(), Mock()
        image.capability.return_value = video.capability.return_value = {'available':False}
        self.server.context.providers = {'image':image, 'video':video}
        self.assertEqual(self.request('GET','/api/providers')[0], 200)
        video.capability.assert_called_once_with()
        packet = json.loads(self.request('GET','/api/project')[1])
        packet['state']['videoProfile'] = 'gr-seedance-2.5'
        self.assertEqual(self.request('PUT','/api/project',packet)[0], 200)
        self.assertEqual(self.request('GET','/api/providers')[0], 200)
        video.capability.assert_called_with('gr-seedance-2.5')
        image.capability.assert_called_with()

    def test_script_and_video_import(self):
        raw='外景，云海。'.encode()
        code,packet=self.upload('场记.md','剧本',raw,str(uuid.uuid4()))
        self.assertEqual(code,201)
        a=json.loads(self.request('GET','/api/project')[1])['state']['assets'][-1]
        self.assertEqual(packet['id'],a['id'])
        self.assertEqual((a['type'],a['image']),('剧本',''))
        self.assertEqual(self.request('GET',a['url']),(200,raw))
        video=(SAMPLES/'preview.mp4').read_bytes()
        code,packet=self.upload('预演.mp4','video',video,str(uuid.uuid4()))
        self.assertEqual(code,201)
        a=json.loads(self.request('GET','/api/project')[1])['state']['assets'][-1]
        self.assertEqual(packet['id'],a['id'])
        self.assertEqual(self.request('GET',a['url']),(200,video))
        self.assertTrue(self.request('GET',a['image'])[1].startswith(bytes.fromhex('ffd8ff')))

    def test_bulk_edit_trash_and_restore_keep_shot_references(self):
        packet=json.loads(self.request('GET','/api/project')[1])
        stale=json.loads(json.dumps(packet))
        selected=packet['state']['assets'][:2]
        graphs=packet['state']['graphs']
        for a in selected:
            a.update(trashed=True,type='道具',starred=True,tags=['新标签'])
        code,raw=self.request('PUT','/api/project',packet)
        self.assertEqual(code,200)
        self.assertEqual(self.request('PUT','/api/project',stale)[0],409)
        self.server.context=Context(self.root)
        saved=json.loads(self.request('GET','/api/project')[1])
        self.assertEqual(saved['state']['graphs'],graphs)
        for a in saved['state']['assets'][:2]:
            self.assertTrue(a['trashed'])
            self.assertEqual(a['tags'],['新标签'])
            a['trashed']=False
        self.assertEqual(self.request('PUT','/api/project',saved)[0],200)
        saved=json.loads(self.request('GET','/api/project')[1])
        self.assertFalse(any(a.get('trashed') for a in saved['state']['assets']))
        saved['state']['assets'][0]['type']='video'
        self.assertEqual(self.request('PUT','/api/project',saved)[0],400)

    def test_sample_ranges_upload_and_key_privacy(self):
        path = SAMPLES/'preview.mp4'
        code, content = self.request('GET','/design-media/preview.mp4',Range='bytes=4-19')
        self.assertEqual((code,content),(206,path.read_bytes()[4:20]))
        self.assertEqual(self.request('GET','/design-media/preview.mp4',Range='bytes=999999999-')[0],416)
        image = (SAMPLES/'scene.webp').read_bytes()
        code, packet = self.request('POST','/api/assets/import',{'type':'场景','name':'雷池.webp','data':base64.b64encode(image).decode()})
        self.assertEqual(code,201)
        asset = json.loads(packet)['state']['assets'][-1]
        self.assertEqual(self.request('GET',asset['url']),(200,image))
        self.assertEqual(self.request('POST','/api/settings/video',{'apiKey':'demo-key'})[0],200)
        self.assertEqual(self.request('GET','/globalrouter.key')[0],404)
        self.assertNotIn(b'demo-key',self.request('GET','/api/project')[1])
