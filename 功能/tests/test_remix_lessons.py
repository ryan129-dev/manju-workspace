import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from server.remix_lessons import RemixLessons
from server.store import Problem


BODY = dict(title='让风声先进入画面', observation='转身前已经能听到叶响。',
            method='将风声提前半拍。\n人物转头时再切景。', scope='人物先于观众发现异动',
            limit='场景持续高噪声时线索可能被掩盖。', kind='experience', approved=True)
EVIDENCE = dict(flowId='case-p-0123456789abcdef0000', projectId='p-0123456789abcdef0000',
                videoId='01a274f6-0955-7791-aedd-3e6e7a381c64', title='空庭 · V1', second=2.25, duration=8)


class LessonTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.library = RemixLessons(self.root)
        self.folder = self.root / '功能/data/remix-lessons'

    def test_reviewed_notes_are_deduplicated_and_scoped_by_version(self):
        self.assertEqual(self.library.listing(), {'items': []})
        self.assertFalse(self.folder.exists())
        first = self.library.save(dict(BODY, metadata='sensitive'), dict(EVIDENCE, internal='unused'))
        self.assertEqual(first, self.library.save(BODY, EVIDENCE))
        self.assertNotIn('metadata', first)
        self.assertEqual(first['evidence'], EVIDENCE)
        second = self.library.save(BODY, dict(EVIDENCE, videoId='v2'))
        self.assertEqual(RemixLessons(self.root).listing()['items'], [second, first])
        files = [p for p in self.root.rglob('*') if p.is_file()]
        self.assertEqual(set(files), {self.folder / (entry['id'] + '.json') for entry in (first, second)})
        with self.assertRaises(Problem) as caught:
            self.library.download(first['id'])
        self.assertEqual(caught.exception.status, 404)

    def test_standalone_skill_zip_has_valid_structure_and_preserves_evidence(self):
        item = self.library.save(dict(BODY, title='先声 "风"\n---\nname: other', kind='skill'), EVIDENCE)
        with zipfile.ZipFile(io.BytesIO(self.library.download(item['id']))) as archive:
            name, = archive.namelist()
            self.assertRegex(name, r'^[a-z0-9-]{1,63}/SKILL\.md$')
            doc = archive.read(name).decode()
            meta, text = doc[4:].split('\n---\n', 1)
            label, desc = meta.splitlines()
            self.assertEqual(label, 'name: ' + name.split('/')[0])
            self.assertIn(BODY['scope'], json.loads(desc.removeprefix('description: ')))
            for line in BODY['method'].splitlines() + [
                EVIDENCE['title'], EVIDENCE['videoId'], '2.25', BODY['observation'],
                BODY['scope'], BODY['limit'], '跨题试验', '待验证'
            ]:
                self.assertIn(line, text)
            self.assertNotIn(str(self.root), doc)
        self.assertEqual(len([p for p in self.root.rglob('*') if p.is_file()]), 1)

    def test_requires_confirmation_evidence_valid_fields_and_time_range(self):
        for updates in ({'approved': False}, {'approved': 1}, {'approved': 'true'}, {'observation': ' '},
                        {'method': 'x' * 4001}, {'kind': 'share'}, {'scope': None}, {'limit': ''}):
            with self.assertRaises(Problem):
                self.library.save(dict(BODY, **updates), EVIDENCE)
        for updates in ({'videoId': '../bad'}, {'projectId': ''}, {'duration': None}, {'second': float('nan')},
                        {'second': 8}, {'second': -1}, {'second': True}, {'duration': float('inf')}):
            with self.assertRaises(Problem):
                self.library.save(BODY, dict(EVIDENCE, **updates))
        self.assertFalse(self.folder.exists())

    def test_reject_private_text_and_do_not_publish_tampered_notes(self):
        for unsafe in ('https://example.invalid/?signature=secret', 'Bearer sample', 'ＡＰＩ＿ＫＥＹ：sample',
                       '令牌＝sample', 'sk-0123456789abcdef', '/Users/example/private', '测试\x00'):
            with self.assertRaises(Problem):
                self.library.save(dict(BODY, method=unsafe), EVIDENCE)
            with self.assertRaises(Problem):
                self.library.save(BODY, dict(EVIDENCE, title=unsafe))
        self.assertFalse(self.folder.exists())
        item = self.library.save(dict(BODY, kind='skill'), EVIDENCE)
        path = self.folder / (item['id'] + '.json')
        path.write_text(json.dumps(dict(item, approved=False)))
        self.assertEqual(self.library.listing(), {'items': []})
        with self.assertRaises(Problem):
            self.library.download(item['id'])
        with self.assertRaises(Problem):
            self.library.save(dict(BODY, kind='skill'), EVIDENCE)

    def test_refuses_links_and_directory_escape(self):
        item = self.library.save(dict(BODY, kind='skill'), EVIDENCE)
        path = self.folder / (item['id'] + '.json')
        hidden = self.root / 'elsewhere.json'
        path.rename(hidden)
        path.symlink_to(hidden)
        self.assertEqual(self.library.listing(), {'items': []})
        for key in (item['id'], '../elsewhere', str(hidden), None):
            with self.assertRaises(Problem):
                self.library.download(key)
        self.folder.rename(self.root / 'before')
        self.folder.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(Problem):
            self.library.save(BODY, EVIDENCE)
        self.assertEqual(list(self.root.glob('*.json')), [hidden])
