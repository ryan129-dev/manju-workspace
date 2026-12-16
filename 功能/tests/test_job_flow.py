"""Exercise the real job store, worker, media codecs and asset registry without upstream calls."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from server.app import Context, SAMPLES
from server.media import probe
from server.store import Problem


class SampleProvider:
    def __init__(self, image):
        self.image = image
        self.submissions = []
        self.polls = []
        self.error = None
        self.waiting = False

    def submit(self, job, refs):
        self.submissions.append((job.copy(), list(refs)))
        return 'remote-' + job['id']

    def poll(self, remote_id, job, output_dir):
        self.polls.append(remote_id)
        if self.error:
            raise self.error
        if self.waiting:
            return None
        source = self.image if job['kind'] == 'image' else SAMPLES/'preview.mp4'
        file = output_dir / ('download' + source.suffix)
        shutil.copyfile(source, file)
        return {'file': file, 'model': 'controlled-' + job['kind']}


class TestJobFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.png = Path(temp.name) / 'frame.png'
        subprocess.run([shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg', '-v', 'error', '-nostdin',
                        '-protocol_whitelist', 'file,pipe', '-i', str(SAMPLES/'shot01.webp'),
                        '-frames:v', '1', str(cls.png)], check=True, timeout=30)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.provider = SampleProvider(self.png)
        self.providers = {'image': self.provider, 'video': self.provider}
        self.ctx = Context(self.root, self.providers, interval=.02)
        self.store = self.ctx.store
        self.initial = self.store.snapshot()['state']
        self.request = {'requestId': 'image-request', 'shotId': 'SH-01', 'origin': 'shot', 'source': 'shot',
                        'kind': 'image', 'prompt': '镜头保持低机位，神修在云海之上。'}

    def row(self, jid):
        return next(r for r in self.store.pending() if r['id'] == jid)

    def job(self, jid):
        return next(j for j in self.store.snapshot(True)['jobs'] if j['id'] == jid)

    def test_image_then_video_use_original_shot_and_keyframe(self):
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs = list(pool.map(self.store.create_job, [self.request] * 3))
        jid = jobs[0]['id']
        self.assertEqual({j['id'] for j in jobs}, {jid})
        with self.assertRaises(Problem):
            self.store.create_job({**self.request, 'prompt': '不同内容不应复用请求编号'})

        snapshot = self.store.snapshot()
        state = snapshot['state']
        graph = state['graphs'][0]
        graph['edges'] = [e for e in graph['edges'] if e != {'from': 'ref-b', 'to': 'shot'}]
        self.store.save(snapshot['revision'], state)
        queued = self.row(jid)
        self.ctx.worker.step(queued)
        self.ctx.worker.step(queued)
        self.assertEqual(len(self.provider.submissions), 1)
        spec, references = self.provider.submissions[0]
        self.assertEqual(spec['refs'], ['scene', 'character'])
        self.assertEqual(references, [SAMPLES/'scene.webp', SAMPLES/'character.webp'])

        # Reorder and rename while the original job is running.
        snapshot = self.store.snapshot()
        state = snapshot['state']
        state['shots'][0]['title'] = '取雷·调整镜头'
        for group in (state['shots'], state['graphs']):
            group.append(group.pop(0))
        self.store.save(snapshot['revision'], state)
        running = self.row(jid)
        self.provider.waiting = True
        self.ctx.worker.step(running)
        self.assertEqual(self.job(jid)['status'], 'running')
        self.provider.waiting = False
        self.ctx.worker.step(running)
        rev = self.store.snapshot()['revision']
        self.ctx.worker.step(running)
        self.assertEqual(self.store.snapshot()['revision'], rev)
        self.assertEqual(len(self.provider.polls), 2)
        self.assertEqual(self.store.create_job(self.request)['id'], jid)

        saved = self.store.snapshot()['state']
        self.assertEqual(len(saved['assets']), len(self.initial['assets']) + 1)
        image_asset = next(a for a in saved['assets'] if a['id'] == jid)
        self.assertEqual(image_asset['generationInputs'], self.job(jid)['inputs'])
        self.assertEqual(image_asset['generationInputs']['refs'], ['scene', 'character'])
        self.assertEqual(image_asset['generationInputs']['prompt'], self.request['prompt'])
        self.assertEqual((image_asset['shotId'], image_asset['shotIndex'], image_asset['model']),
                         ('SH-01', 3, 'controlled-image'))
        result_node = self.job(jid)['result']
        self.assertEqual(self.job(jid)['index'], 3)
        for shot, graph in zip(saved['shots'], saved['graphs']):
            if shot['id'] == 'SH-01':
                self.assertIn({'from': 'shot', 'to': result_node}, graph['edges'])
                self.assertEqual(next(n['ref'] for n in graph['nodes'] if n['id'] == result_node), jid)
            else:
                self.assertNotIn(result_node, [n['id'] for n in graph['nodes']])
        archived = self.store.media_path(jid)
        self.assertEqual(archived.parent.parent, self.root/'资产'/'工作台生成')
        self.assertEqual(archived.read_bytes(), self.png.read_bytes())
        self.assertEqual((archived.parent/'prompt.txt').read_text(), self.request['prompt'])
        meta = json.loads((archived.parent/'meta.json').read_text())
        self.assertEqual((meta['title'],meta['refs'],meta['remoteId'],meta['media']),
                         ('取雷',['scene','character'],'remote-'+jid,'image.png'))

        video = self.store.create_job({**self.request, 'kind': 'video', 'requestId': 'video-request',
                                       'source': result_node, 'origin': 'shot', 'prompt': '镜头慢慢推近'})
        vid = video['id']
        self.ctx.worker.step(self.row(vid))
        self.assertEqual(self.provider.submissions[-1][1], [archived])
        self.assertEqual(self.provider.submissions[-1][0]['refs'], [jid])
        self.ctx.worker.step(self.row(vid))
        self.assertEqual(self.job(vid)['status'], 'completed')
        clip = self.store.media_path(vid)
        cover = self.store.media_path(vid, poster=True)
        self.assertEqual(probe(clip, 'video'), {'width':1280,'height':720,'duration':12.,'fps':24.})
        self.assertEqual(probe(cover, 'image'), {'width':1280,'height':720})
        snapshot = self.store.snapshot()['state']
        self.assertEqual(len(snapshot['assets']), len(self.initial['assets']) + 2)
        asset = next(a for a in snapshot['assets'] if a['id'] == vid)
        self.assertEqual(asset['generationInputs'], {'refs': [jid], 'prompt': '镜头慢慢推近', 'exact': True})
        self.assertEqual((asset['image'], asset['url'], asset['shotId']), ('/api/media/'+vid+'/poster','/api/media/'+vid,'SH-01'))
        self.assertIn({'from': result_node, 'to': self.job(vid)['result']},snapshot['graphs'][3]['edges'])
        self.assertEqual(json.loads((clip.parent/'meta.json').read_text())['refs'], [jid])
        self.assertEqual((clip.parent/'prompt.txt').read_text(), '镜头慢慢推近')

    def test_failure_does_not_publish_assets_or_leave_partial_bundle(self):
        jid = self.store.create_job(self.request)['id']
        self.ctx.worker.step(self.row(jid))
        self.provider.error = ConnectionError('轮询暂时不可用')
        self.ctx.worker.step(self.row(jid))
        self.assertEqual(self.job(jid)['status'], 'running')
        self.provider.error = RuntimeError('供应商返回明确失败')
        self.ctx.worker.step(self.row(jid))
        self.assertEqual(self.job(jid)['status'], 'failed')
        self.assertIn('明确失败', self.job(jid)['error'])
        self.assertEqual(self.store.snapshot()['state']['assets'], self.initial['assets'])
        self.assertEqual(list(self.ctx.worker.generated.iterdir()), [])
        self.assertEqual(self.store.pending(), [])
        self.assertEqual(len(self.provider.submissions), 1)

    def test_gr25_bound_references_survive_project_changes_and_worker_restart(self):
        snapshot = self.store.snapshot()
        state = snapshot['state']
        state['videoProfile'] = 'gr-seedance-2.5'
        graph = state['graphs'][0]
        for i, aid in enumerate(('prop', 'aspect', 'scene')):
            node_id = 'extra-ref-' + str(i)
            graph['nodes'].append({'id': node_id, 'kind':'asset', 'ref':aid, 'x':10, 'y':500+i*160, 'w':210})
            graph['edges'].append({'from':node_id, 'to':'shot'})
        self.store.save(snapshot['revision'], state)

        refs = ['scene', 'character', 'prop', 'aspect']
        preview = {'refs':refs, 'prompt':'守画人甩笔，朱线横过木桥',
                   'videoProfile':'gr-seedance-2.5', 'videoInputMode':'reference'}
        request = {**self.request, 'kind':'video', 'requestId':'refs-video',
                   'prompt':preview['prompt'], 'preview':preview}
        job = self.store.create_job(request)
        self.assertEqual(job['inputs'], {**preview, 'exact':True})
        self.assertEqual(self.store.create_job({**request, 'requestId':'other-tab'})['id'], job['id'])
        with self.assertRaises(Problem):
            self.store.create_job({**request, 'preview':{**preview, 'videoInputMode':'first_frame'}})

        # A worker started after the graph or project route changes uses the queued snapshot.
        snapshot = self.store.snapshot()
        state = snapshot['state']
        state.pop('videoProfile')
        state['graphs'][0]['edges'].reverse()
        self.store.save(snapshot['revision'], state)
        self.assertEqual(self.store.create_job(request)['id'], job['id'])
        with self.assertRaises(Problem):
            self.store.create_job({**request, 'requestId':'wrong-project-route'})
        restored = Context(self.root, self.providers)
        restored.worker.step(self.row(job['id']))
        spec, paths = self.provider.submissions[0]
        self.assertEqual((spec['videoProfile'], spec['videoInputMode']), ('gr-seedance-2.5','reference'))
        self.assertEqual(paths, [self.store.media_path(aid) for aid in refs])
        restored.worker.step(self.row(job['id']))
        clip = self.store.media_path(job['id'])
        meta = json.loads((clip.parent/'meta.json').read_text())
        self.assertEqual((meta['refs'],meta['videoProfile'],meta['videoInputMode']), (refs,'gr-seedance-2.5','reference'))
        saved = self.store.snapshot()['state']
        asset = next(a for a in saved['assets'] if a['id'] == job['id'])
        self.assertEqual(asset['generationInputs'], job['inputs'])
        self.assertIn({'from':'shot', 'to':self.job(job['id'])['result']}, saved['graphs'][0]['edges'])

    def test_restarted_worker_recovers_remote_and_installed_jobs(self):
        # Known upstream remote with no local media yet.
        pending_id = self.store.create_job(self.request)['id']
        self.ctx.worker.step(self.row(pending_id))
        # Simulated crash between atomic file installation and DB registration.
        installed_id = self.store.create_job({**self.request, 'requestId': 'installed', 'prompt': '云海散开，露出山门'})['id']
        self.ctx.worker.step(self.row(installed_id))
        with patch.object(self.store, 'finish', side_effect=SystemExit('interrupted after rename')):
            with self.assertRaises(SystemExit):
                self.ctx.worker.step(self.row(installed_id))
        self.assertEqual(self.job(installed_id)['status'], 'running')
        self.assertTrue((self.ctx.worker.generated/installed_id/'meta.json').exists())
        # Lost submission acknowledgement must not cause a fresh remote job.
        uncertain_id = self.store.create_job({**self.request, 'requestId': 'uncertain', 'prompt': '逆光下，雷光渐暗'})['id']
        self.store.transition(uncertain_id, 'queued', 'submitting')
        replacement = Context(self.root, self.providers, interval=.02)
        replacement.worker.start()
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                jobs = replacement.store.snapshot(True)['jobs']
                if all(j['done'] for j in jobs):
                    break
                time.sleep(.02)
        finally:
            replacement.worker.close()
        observed = {j['id']:j for j in replacement.store.snapshot(True)['jobs']}
        self.assertEqual({jid:j['status'] for jid,j in observed.items()},
                         {pending_id:'completed', installed_id:'completed', uncertain_id:'failed'})
        self.assertIn('未知', observed[uncertain_id]['error'])
        self.assertCountEqual(self.provider.polls, ['remote-'+installed_id,'remote-'+pending_id])
        self.assertEqual(len(self.provider.submissions), 2)
        self.assertEqual(len(replacement.store.snapshot()['state']['assets']), len(self.initial['assets'])+2)
