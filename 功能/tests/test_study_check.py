import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import zipfile

from server.project_library import DATABASE, ProjectLibrary
from server.video_breakdown import VideoBreakdown
from study_check import audit, shared_packages


class StudyCheckTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.library = ProjectLibrary(self.root, self.root / 'samples')
        self.image = self.root / '资产/ref.png'
        self.image.parent.mkdir()
        self.image.write_bytes(b'pic')
        (self.root / '资产/cut.mp4').write_bytes(b'video')
        self.db = self.root / DATABASE
        self.db.parent.mkdir(parents=True)
        state = dict(projectName='临时项目', shots=[], script={}, assets=[
            dict(id='ref', type='image', title='图'), dict(id='cut', type='video', title='片', duration=2.042)])
        db = sqlite3.connect(self.db)
        with db:
            db.execute('CREATE TABLE project (id,revision,body)')
            db.execute('INSERT INTO project VALUES(1,1,?)', (json.dumps(state),))
            db.execute('CREATE TABLE media (asset_id,file,poster)')
            db.executemany('INSERT INTO media VALUES(?,?,NULL)', [('ref', '资产/ref.png'), ('cut', '资产/cut.mp4')])
        db.close()
        source = 'https://example.org/interview'
        self.manifest = dict(projectId='main', count=1, items=[
            dict(key='a', sourceUrl=source, assetId='ref', url='/api/projects/main/media/ref',
                 bytes=3, sha256=hashlib.sha256(b'pic').hexdigest())])
        self.case = dict(id='act', film='片', question='何时转身', fact='采访', check='对照',
                         scene='舞台', topic='转身', group='动作', kind='手稿', sceneText='向前', task='练习',
                         beats=[['起', '走步']], related=['对照', '#experience/look'],
                         sources=[['原文', source, '第 3 段']], pages=[['a', '图注']],
                         example=dict(title='走', script='向左', shots=[[1.25, '远景', '走', '无声']]))
        self.lesson = dict(id='look', film='片', topic='动作', title='转身', practice='走步', observation='停',
                           clips=[dict(project='main', video='cut', start=1, label='前段')], duration=1,
                           marks=[[.5, '停']])
        self.segment = dict(id='turn', label='转身', starts=[.1, .4], duration=.6, preview=.5,
                            marks=[[0, '起步'], [.3, '回头']], sides=['左转', '右转'], point='先转头再迈步')
        self.output = VideoBreakdown(self.library).paths('main', 'cut')[1]
        (self.output / 'shots').mkdir(parents=True)
        for i in (1, 2):
            (self.output / f'shots/shot_{i:03d}_first.jpg').write_bytes(b'frame')
        self.report = self.output / 'breakdown.json'
        self.shots = [dict(id='shot_001', start=0, end=1.083, duration=1.083),
                      dict(id='shot_002', start=1.083, end=2.042, duration=.958)]
        self.report.write_text(json.dumps(dict(shots=self.shots)))

    def run_check(self):
        text_only = dict(self.case, id='text', pages=[])
        return audit(self.library, self.manifest, {'a': {'id': 'ref'}}, [self.case, text_only], [self.lesson])

    def test_download_matches_reviewed_files_without_executing_code(self):
        spec = {'demo': {'projectId': 'main', 'requireAll': True, 'package': 'demo.zip',
                         'files': ('SKILL.md', 'example.py')}}
        folder = self.root / '资产/参考与展示/示范/Skill/demo'
        folder.mkdir(parents=True)
        with zipfile.ZipFile(self.root / 'demo.zip', 'w') as bundle:
            for file, text in [('SKILL.md', '方法'), ('example.py', 'raise RuntimeError()')]:
                (folder / file).write_text(text)
                bundle.writestr('demo/' + file, text)
        self.assertEqual(shared_packages(self.root, spec)[1], [])
        (folder / 'SKILL.md').write_text('工作稿有新改动')
        issues = shared_packages(self.root, spec)[1]
        self.assertEqual(len(issues), 1)
        self.assertIn('SKILL.md', issues[0])

    def test_read_only_single_shot_text_sources_and_rounded_durations(self):
        before = self.db.read_bytes()
        summary, issues = self.run_check()
        self.assertEqual(issues, [])
        self.assertIn('2 镜共 2.5 秒', summary[1])
        self.assertIn('2 段候选', summary[-1])
        self.assertEqual(self.db.read_bytes(), before)

    def test_segments_use_clip_offsets_and_their_own_marks(self):
        self.lesson['clips'].append(dict(project='main', video='cut', start=.5, label='另一处'))
        other = dict(self.segment, id='step', starts=[.5, 0], duration=.5, marks=[[.2, '停']])
        del other['preview']
        self.lesson['segments'] = [self.segment, other]
        summary, issues = self.run_check()
        self.assertEqual(issues, [])
        self.assertIn('2 个对照片段 · 3 个段内停点', summary[2])

    def test_invalid_segment_fields_are_located(self):
        self.lesson['clips'].append(dict(project='main', video='cut', start=.5, label='另一处'))
        for patch, clue in [
            (dict(id=' '), 'ID'), (dict(label=''), '名称'), (dict(point=' '), '结论'),
            (dict(starts=[.1]), '一一对应'), (dict(sides=['左转']), '一一对应'),
            (dict(sides='左右'), '一一对应'), (dict(sides=['左转', '']), '说明'),
            (dict(starts=[-.1, 0]), '第 1 路'), (dict(starts=[0, .401]), '第 2 路'),
            (dict(starts=[True, 0]), '第 1 路'), (dict(duration=0), '时长'),
            (dict(marks=[[.6, '超时']]), '停点'), (dict(marks=[[0, '']]), '停点'),
            (dict(preview=.6), '预览'), (dict(preview=-.1), '预览'),
        ]:
            with self.subTest(patch=patch):
                self.lesson['segments'] = [dict(self.segment, **patch)]
                _, issues = self.run_check()
                self.assertEqual(len(issues), 1, issues)
                self.assertIn('复盘 look · 第 1 个片段', issues[0])
                self.assertIn(clue, issues[0])

    def test_segments_must_be_a_list_with_unique_ids(self):
        self.lesson['segments'] = {}
        self.assertIn('segments 必须为数组', self.run_check()[1][0])
        single = dict(self.segment, starts=[0], sides=['右转'])
        self.lesson['segments'] = [single, single]
        self.assertIn('第 2 个片段 · 片段 ID 无效或重复', self.run_check()[1][0])

    def test_independent_errors_include_where_to_look(self):
        self.image.write_bytes(b'bad')
        self.case['pages'] = [['missing', '无图']]
        self.lesson['marks'] = [[1.5, '越界']]
        (self.output / 'shots/shot_002_first.jpg').unlink()
        _, issues = self.run_check()
        for clue in ('图片 a · SHA-256', '案例 act', '复盘 look · 停点', '反拆'):
            self.assertTrue(any(clue in line for line in issues), issues)

    def test_invalid_exercise_and_clip_timing_and_gap(self):
        self.case['example']['shots'][0][0] = -1
        self.lesson['clips'][0]['start'] = 1.5
        self.shots[1]['start'] = 1.2
        self.report.write_text(json.dumps(dict(shots=self.shots)))
        _, issues = self.run_check()
        for clue in ('第 1 镜', '片段超出', '第 2 镜前有空档'):
            self.assertTrue(any(clue in line for line in issues), issues)

    def test_mismatched_sources_missing_video_and_incomplete_coverage(self):
        self.manifest['items'][0]['sourceUrl'] = 'https://example.org/different'
        self.lesson['clips'][0]['video'] = 'missing'
        self.shots[1]['end'] = 2
        self.report.write_text(json.dumps(dict(shots=self.shots)))
        _, issues = self.run_check()
        for clue in ('出处不符', '未找到视频', '末镜'):
            self.assertTrue(any(clue in line for line in issues), issues)
