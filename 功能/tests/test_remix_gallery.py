import base64
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from server.remix_gallery import RemixGallery
from server.store import Problem


PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')


class GalleryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / '创作 工作区 #1'
        self.gallery = RemixGallery(self.root)
        self.db = self.gallery.db
        self.db.parent.mkdir(parents=True)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('''CREATE TABLE assets (
                id TEXT PRIMARY KEY, title TEXT, tags_json TEXT, image_path TEXT, width INTEGER,
                height INTEGER, created_at TEXT, source_group TEXT, prompt TEXT)''')
            for key, tags in [('one', ['三视图', '试穿']), ('two', ['三视图']), ('other', ['三视图练习'])]:
                self.add_image(db, key, tags)

    def add_image(self, db, key, tags):
        rel = Path('资产') / '工作台生成' / key / 'image.png'
        path = self.root / rel
        path.parent.mkdir(parents=True)
        path.write_bytes(PNG)
        db.execute('INSERT INTO assets VALUES(?,?,?,?,?,?,?,?,?)',
                   (key, '蓝色' + key, json.dumps(tags, ensure_ascii=False), str(rel),
                    1, 1, '2026-01-01', '导入', '白发 100% 私有提示词'))
        return path

    def test_paged_search_and_no_writes_or_leaked_details(self):
        before = self.db.stat()
        first = self.gallery.list(limit='1')
        self.assertEqual((first['total'], first['offset'], first['limit']), (2, 0, 1))
        item, = first['items']
        self.assertEqual((item['id'], item['url'], item['thumbUrl']),
                         ('two', '/api/remix/gallery/two', '/api/remix/gallery/two/thumb'))
        self.assertEqual(self.gallery.list(offset=1)['items'][0]['id'], 'one')
        self.assertEqual(self.gallery.list('试穿')['total'], 1)
        self.assertEqual(self.gallery.list('ONE')['total'], 1)
        self.assertEqual(self.gallery.list('白发 100%')['total'], 2)
        self.assertEqual(self.gallery.list('100_')['total'], 0)
        self.assertEqual(self.gallery.list("' OR 1=1 --")['total'], 0)
        for private in ('私有提示词', '工作台生成', 'image.png'):
            self.assertNotIn(private, json.dumps(first, ensure_ascii=False))
        self.assertEqual(self.gallery.path('one').read_bytes(), PNG)
        self.assertEqual(before.st_mtime_ns, self.db.stat().st_mtime_ns)
        self.assertEqual(list(self.db.parent.iterdir()), [self.db])

    def test_only_valid_images_in_exact_category(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            self.add_image(db, 'broken', ['三视图']).write_text('text')
            self.add_image(db, 'missing', ['三视图']).unlink()
            escaped = self.root / 'outside.png'
            escaped.write_bytes(PNG)
            link = self.add_image(db, 'linked', ['三视图'])
            link.unlink()
            link.symlink_to(escaped)
            self.add_image(db, 'outside', ['三视图'])
            db.execute("UPDATE assets SET image_path='资产/../outside.png' WHERE id='outside'")
            self.add_image(db, 'json', ['三视图'])
            db.execute("UPDATE assets SET tags_json='{bad' WHERE id='json'")
            self.add_image(db, 'obj', {'tag': '三视图'})
        self.assertEqual(self.gallery.list(limit=1)['total'], 2)
        for bad in ('other', 'missing', 'broken', '../one', 'linked', 'outside', 'obj', 'json', None):
            with self.assertRaises(Problem) as caught:
                self.gallery.path(bad)
            self.assertEqual(caught.exception.status, 404)

    def test_changes_while_the_creative_app_has_a_live_wal(self):
        self.assertEqual(self.gallery.list()['total'], 2)
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("UPDATE assets SET tags_json='[]' WHERE id='one'")
            db.execute("DELETE FROM assets WHERE id='two'")
            self.add_image(db, 'new', ['三视图'])
            db.commit()
            self.assertEqual([a['id'] for a in self.gallery.list()['items']], ['new'])
            for old in ('one', 'two'):
                with self.assertRaises(Problem):
                    self.gallery.path(old)

    def test_invalid_inputs_and_offline_library(self):
        for args in ({'limit': 'bad'}, {'query': '长' * 129}, {'offset': None}):
            with self.assertRaises(Problem):
                self.gallery.list(**args)
        self.assertEqual(self.gallery.list(limit=990)['limit'], 48)
        other = RemixGallery(self.root / 'missing')
        with self.assertRaises(Problem) as caught:
            other.list()
        self.assertEqual(caught.exception.status, 503)
        self.assertFalse(other.root.exists())
