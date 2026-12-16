import tempfile
import unittest
from pathlib import Path

from server.storyboard import storyboard_shots
from server.store import Problem, Store


def asset(aid, kind='image', **details):
    return {'id': aid, 'type': kind, 'title': aid, 'image': '/api/media/' + aid, **details}


def catalog(*assets):
    return [{'id': a['id'], 'type': a['type'], 'title': a['title'],
             'url': '/api/projects/p-test/media/' + a['id']} for a in assets]


class StoryboardTest(unittest.TestCase):
    def test_explicit_shots_reuse_scene_and_timing_without_graphs(self):
        scene_ref = asset('bridge-grid', '场景')
        frame = asset('first-frame')
        shots = [{'id': 'SH-01', 'title': '进入桥头', 'duration': 1.2,
                  'frameAssetId': frame['id'], 'sceneId': 'bridge', 'sound': '雨声'},
                 {'id': 'SH-02', 'title': '走向栏杆', 'duration': '2.1',
                  'sceneId': 'bridge', 'frameAssetId': 'unavailable'}]
        state = {'assets': [scene_ref, frame], 'shots': shots, 'storyboardScenes': [
            {'id': 'bridge', 'title': '桥头', 'referenceAssetId': scene_ref['id'], 'fourGrid': True}]}

        first, second = storyboard_shots(state, catalog(scene_ref, frame))
        self.assertEqual((first['start'], first['end'], second['start'], second['end']), (0, 1.2, 1.2, 3.3))
        self.assertEqual(second['duration'], 2.1)
        self.assertEqual(first['frame']['url'], '/api/projects/p-test/media/first-frame')
        self.assertIsNone(second['frame'])
        self.assertEqual(first['scene'], second['scene'])
        self.assertEqual(first['scene']['id'], 'bridge')
        self.assertEqual(first['scene']['title'], '桥头')
        self.assertEqual(first['scene']['reference']['id'], scene_ref['id'])
        self.assertTrue(first['scene']['fourGrid'])
        self.assertEqual(first['sound'], '雨声')

    def test_legacy_media_links_do_not_promote_a_candidate_or_a_scene(self):
        scene_ref = asset('bridge-grid', '场景', tags=['四宫格'])
        other_scene = asset('woods', '场景')
        first = asset('first')
        alt = asset('alt')
        assets = [scene_ref, other_scene, first, alt]
        shot = {'id': 'SH-01', 'title': '过桥', 'duration': 5, 'image': first['image']}
        graph = {'nodes': [{'id': 'location', 'ref': scene_ref['id'], 'kind': 'asset'},
                           {'id': 'unused', 'ref': other_scene['id'], 'kind': 'asset'},
                           {'id': 'primary', 'ref': first['id'], 'kind': 'image'},
                           {'id': 'candidate', 'ref': alt['id'], 'kind': 'image'}],
                 'edges': [{'from': 'location', 'to': 'shot'}, {'from': 'shot', 'to': 'primary'},
                           {'from': 'shot', 'to': 'candidate'}]}
        state = {'assets': assets, 'shots': [shot], 'graphs': [graph]}

        preview, = storyboard_shots(state, catalog(*assets))
        self.assertEqual(preview['frame']['id'], first['id'])
        self.assertEqual(preview['scene']['reference']['id'], scene_ref['id'])
        self.assertTrue(preview['scene']['fourGrid'])

        graph['edges'].append({'from': 'unused', 'to': 'shot'})
        del shot['image']
        preview, = storyboard_shots(state, catalog(*assets))
        self.assertIsNone(preview['frame'])
        self.assertIsNone(preview['scene'])

        graph['videoFrameNodeId'] = 'candidate'
        preview, = storyboard_shots(state, catalog(*assets))
        self.assertEqual(preview['frame']['id'], alt['id'])

        # A saved selection whose file is unavailable stays visibly unresolved.
        preview, = storyboard_shots(state, catalog(scene_ref, other_scene, first))
        self.assertIsNone(preview['frame'])

    def test_write_storyboard_keeps_legacy_graphs_and_checks_bindings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = Store(root/'功能/data/studio.db', root, root)
            packet = store.snapshot()
            state = packet['state']
            old_graphs = {g['shotId']: g for g in state.pop('graphs')}
            state['storyboardScenes'] = [{
                'id': 'bridge', 'title': '桥头', 'referenceAssetId': 'scene', 'fourGrid': True}]
            state['shots'].reverse()
            state['shots'].append({'id': 'SH-05', 'title': '新增镜头', 'duration': 4,
                                   'sceneId': 'bridge', 'frameAssetId': 'frame0'})

            saved = store.save(**packet)
            graphs = saved['state']['graphs']
            self.assertEqual(graphs[:-1], [old_graphs[s['id']] for s in state['shots'][:-1]])
            self.assertEqual(graphs[-1]['shotId'], 'SH-05')
            self.assertEqual(graphs[-1]['edges'], [])
            self.assertEqual(graphs[-1]['nodes'][0]['kind'], 'shot')
            self.assertEqual(saved['state']['shots'][-1]['frameAssetId'], 'frame0')

            bad = store.snapshot()
            bad['state']['shots'][-1]['frameAssetId'] = 'clip'
            with self.assertRaisesRegex(Problem, '分镜关键帧未入库'):
                store.save(**bad)
            bad = store.snapshot()
            bad['state']['storyboardScenes'][0]['referenceAssetId'] = 'clip'
            with self.assertRaisesRegex(Problem, '分镜场景参考图未入库'):
                store.save(**bad)
            bad = store.snapshot()
            bad['state']['shots'][-1]['sceneId'] = 'missing'
            with self.assertRaisesRegex(Problem, '找不到镜头对应的分镜场景'):
                store.save(**bad)
            self.assertEqual(store.snapshot(), saved)
