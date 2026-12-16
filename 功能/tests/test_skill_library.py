import json
import stat
import tempfile
import unittest
import zipfile
from unittest.mock import patch
from email.parser import BytesParser
from pathlib import Path
from types import SimpleNamespace

from server.app import Context, Handler, SAMPLES
from server.project_library import project_id
from server.skill_library import DIRECTOR_ID, DIRECTOR_PACKAGE, SKILLS
from server.store import Store, dump
from test_project_http import MemorySocket


SLUG = 'wancai-film'
BASE = '/api/skills/' + SLUG
SPEC = SKILLS[SLUG]


class SkillLibraryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.server = SimpleNamespace(context=Context(self.root, providers={}), server_port=8791)
        self.assertEqual(self.catalog(), [])
        self.sub = self.root / '项目' / SPEC['title']
        self.key = project_id(self.sub.name)
        self.store = Store(self.sub / '功能/data/studio.db', self.sub, SAMPLES)
        with self.store.connect(True) as db:
            state = {'projectName': self.sub.name, 'script': {'text': ''}, 'shots': [], 'assets': []}
            (self.sub / '资产').mkdir(exist_ok=True)
            for role, aid in SPEC['videos'].items():
                state['assets'].append({'id': aid, 'type': 'video', 'title': role, 'desc': 'private-note'})
                video, poster = '资产/' + role + '.mp4', '资产/' + role + '.jpg'
                (self.sub / video).write_bytes(role.encode())
                (self.sub / poster).write_bytes(b'poster')
                db.execute('INSERT INTO media VALUES(?,?,?)', (aid, video, poster))
            db.execute('UPDATE project SET body=?', (dump(state),))
        for path in SPEC['media'].values():
            target = self.sub / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b'0123456789')
        self.zip = self.sub / SPEC['package']
        self.zip.parent.mkdir()

    def request(self, path, method='GET', extra=''):
        raw = f'{method} {path} HTTP/1.0\r\nHost: 127.0.0.1:8791\r\n{extra}\r\n'
        sock = MemorySocket(raw.encode())
        Handler(sock, ('127.0.0.1', 123), self.server)
        header, body = bytes(sock.response).split(b'\r\n\r\n', 1)
        status, fields = header.split(b'\r\n', 1)
        return int(status.split()[1]), BytesParser().parsebytes(fields), body

    def catalog(self):
        status, _, body = self.request('/api/skills')
        self.assertEqual(status, 200)
        self.assertNotIn(str(self.root).encode(), body)
        self.assertNotIn(b'private-note', body)
        return json.loads(body)['skills']

    def test_package_and_project_links(self):
        with zipfile.ZipFile(self.zip, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name in reversed(SPEC['files']):
                archive.writestr(SLUG+'/'+name, 'Bearer 认证及下表协议时使用')
        skill, = self.catalog()
        self.assertEqual((skill['id'], skill['projectId']), (SLUG, self.key))
        self.assertEqual([x['path'] for x in skill['files']], list(SPEC['files']))
        self.assertEqual(skill['packageBytes'], self.zip.stat().st_size)
        self.assertEqual(skill['packageUrl'], BASE+'/download')
        code, headers, body = self.request(skill['packageUrl'])
        self.assertEqual((code, body), (200, self.zip.read_bytes()))
        self.assertEqual(headers['Content-Disposition'], 'attachment; filename="wancai-film.zip"')
        code, headers, body = self.request(skill['packageUrl'], 'HEAD')
        self.assertEqual((code, int(headers['Content-Length']), body), (200, skill['packageBytes'], b''))
        project = json.loads(self.request('/api/projects/'+self.key)[2])
        self.assertEqual(project['skills'], [{'id': SLUG, 'title': SPEC['title']}])
        self.assertNotIn('skills', json.loads(self.request('/api/projects/main')[2]))

    def test_workspace_author_skill_is_portable_and_separate_from_project(self):
        slug = 'manju-authors'
        target = self.root / '导出/漫剧作者蒸馏-Skill.zip'
        target.parent.mkdir(exist_ok=True)
        names = ('SKILL.md', 'prompts/lingling.md', 'prompts/ro.md', 'prompts/xiaobai.md',
                 'prompts/huaihuai.md', 'scripts/compose.py', 'config.json')
        url = '/api/skills/manju-authors/download'

        def write_zip(folder, files):
            with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as archive:
                for name in files:
                    archive.writestr(folder + '/' + name, '示例')

        def absent():
            self.assertEqual([s['id'] for s in self.catalog()], [SLUG])
            self.assertNotIn('skills', json.loads(self.request('/api/projects/main')[2]))
            self.assertEqual(self.request(url)[0], 404)

        absent()
        for folder, files in [(SLUG, names), (slug, names[:-1]), (slug, (*names, 'secret.md')),
                              (slug, (*names[:-1], '../config.json'))]:
            with self.subTest(folder=folder, files=files):
                write_zip(folder, files)
                absent()
        write_zip(slug, names)
        self.server.context = Context(self.sub, providers={})
        catalog = {s['id']: s for s in self.catalog()}
        self.assertEqual(set(catalog), {SLUG, slug})
        item = catalog[slug]
        self.assertEqual((item['projectId'], item['title'], item['media']), ('main', '四位作者的镜头写法', []))
        self.assertEqual([f['path'] for f in item['files']], list(names))
        self.assertEqual(item['packageUrl'], url)
        directory = self.root / '资产/参考与展示/作者蒸馏'
        directory.mkdir(parents=True)
        (directory / '零零.md').write_text('仅在本机展示的场景分析', encoding='utf-8')
        (directory / 'Ro.md').write_text('Bearer abcdefghijkl', encoding='utf-8')
        (directory / '新手小白.md').symlink_to(directory / '零零.md')
        (directory / '坏坏AI.md').write_bytes(b'a' * 65537)
        (directory / 'other.md').write_text('不在展示清单内', encoding='utf-8')
        profile = next(x for x in self.catalog() if x['id'] == slug)
        self.assertEqual(profile['studies'], {'lingling': '仅在本机展示的场景分析'})
        self.assertEqual([f['text'] for f in profile['files']], ['示例'] * len(names))
        code, headers, body = self.request(url)
        self.assertEqual((code, body), (200, target.read_bytes()))
        self.assertEqual(headers['Content-Disposition'], 'attachment; filename="manju-authors.zip"')
        self.assertEqual(self.request('/api/skills/manju-authors/media/music')[0], 404)
        self.assertEqual(self.request('/api/skills/manju-authors%2f../download')[0], 404)
        self.assertEqual(json.loads(self.request('/api/projects/main')[2])['skills'],
                         [{'id': slug, 'title': item['title']}])
        self.assertEqual(json.loads(self.request('/api/projects/'+self.key)[2])['skills'],
                         [{'id': SLUG, 'title': SPEC['title']}])
        target.unlink()
        absent()

    def test_director_bundle_never_serves_local_edits_or_global_skill_contents(self):
        dest = self.root / DIRECTOR_PACKAGE
        dest.parent.mkdir(exist_ok=True)
        export = Path(__file__).resolve().parents[2] / DIRECTOR_PACKAGE
        dest.write_bytes(export.read_bytes())
        url = '/api/skills/' + DIRECTOR_ID + '/download'
        home = self.root / 'user'
        with patch('server.skill_library.Path.home', return_value=home):
            def listing():
                return {x['id']: x for x in self.catalog()}
            pending = listing()
            self.assertNotIn('rea-video', pending)
            self.assertEqual(len(pending[DIRECTOR_ID]['unmatched']), 5)
            with zipfile.ZipFile(dest) as bundle:
                self.assertEqual(len(bundle.namelist()), 68)
                self.assertEqual(sum(p.endswith('/LICENSE') for p in bundle.namelist()), 5)
                bundle.extractall(self.root / '.agents/skills')
            self.assertEqual(listing()[DIRECTOR_ID]['unmatched'], [])
            for location in ('.codex/skills/rea-video/SKILL.md', '.local/bin/rea-video'):
                path = home / location
                path.parent.mkdir(parents=True)
                path.write_text('private-note')
            path = self.root / '.agents/skills' / DIRECTOR_ID / 'SKILL.md'
            path.write_text('private-note')
            current = listing()
            self.assertEqual(current[DIRECTOR_ID]['unmatched'], [DIRECTOR_ID])
            self.assertEqual(len(current[DIRECTOR_ID]['files']), 5)
            refs = '/api/skills/short-drama-storyboard/references'
            references = json.loads(self.request(refs)[2])['files']
            self.assertEqual(len(references), 48)
            self.assertTrue(all(f['path'].endswith('.md') and '/references/' in f['path']
                                and f['text'].strip() for f in references))
            self.assertEqual(current['rea-video']['files'], [])
            self.assertEqual(self.request(url)[2], export.read_bytes())
            self.assertEqual(self.request('/api/skills/rea-video/download')[0], 404)
            dest.write_bytes(dest.read_bytes() + b'extra')
            self.assertEqual(self.request(url)[0], 404)
            self.assertEqual(self.request(refs)[0], 404)
            self.assertNotIn(DIRECTOR_ID, listing())

    def test_clash_has_an_independent_complete_text_package(self):
        key = 'wancai-clash'
        spec = SKILLS[key]
        dest = self.root / spec['package']
        dest.parent.mkdir(exist_ok=True)
        download = '/api/skills/wancai-clash/download'
        def build(paths):
            with zipfile.ZipFile(dest, 'w', zipfile.ZIP_DEFLATED) as output:
                for path in paths:
                    output.writestr(key + '/' + path, '独立示例')
        for bad in (spec['files'][:-1], (*spec['files'][:-1], 'preview.mp4')):
            build(bad)
            self.assertEqual(self.request(download)[0], 404)
            self.assertNotIn(key, [entry['id'] for entry in self.catalog()])
        build(spec['files'])
        clash, previous = self.catalog()
        self.assertEqual((clash['id'], previous['id']), (key, SLUG))
        self.assertEqual((clash['projectId'], clash['media']), ('main', []))
        self.assertEqual(len([f for f in clash['files'] if f['path'].startswith('prompts/')]), 4)
        self.assertEqual(self.request(download)[2], dest.read_bytes())
        self.assertEqual(self.request('/api/skills/wancai-clash/media/master')[0], 404)

    def test_guoman_fight_requires_both_methods_and_example_in_reading_order(self):
        slug = 'guoman-fight'
        names = ('SKILL.md', 'references/story.md', 'references/boards.md',
                 'references/example.md', 'agents/openai.yaml')
        dest = self.root / '导出/国漫打戏编导-Skill.zip'
        dest.parent.mkdir(exist_ok=True)
        url = '/api/skills/guoman-fight/download'
        for omitted in (*names, None):
            with self.subTest(omitted=omitted):
                with zipfile.ZipFile(dest, 'w', zipfile.ZIP_DEFLATED) as archive:
                    for name in reversed(names):
                        if name != omitted:
                            archive.writestr(slug + '/' + name, '文字稿 ' + name)
                listed = {item['id']: item for item in self.catalog()}
                if omitted:
                    self.assertNotIn(slug, listed)
                    self.assertEqual(self.request(url)[0], 404)
                    continue
                item = listed[slug]
                self.assertEqual((item['title'], item['projectId'], item['media']), ('国漫打戏编导', 'main', []))
                self.assertEqual([f['path'] for f in item['files']], list(names))
                self.assertEqual(item['packageUrl'], url)
                self.assertEqual(self.request(url)[2], dest.read_bytes())

    def test_remix_only_serves_the_complete_approved_export_without_project_tabs(self):
        slug = 'moonstage-remix'
        url = '/api/skills/moonstage-remix/download'
        target = self.root / '导出/月下石台-复刻Skill.zip'
        target.parent.mkdir(exist_ok=True)
        pending = target.with_name('月下石台-独立选角布景配乐-待审.zip')
        files = SKILLS[slug]['files']

        def build(dest, names, content):
            with zipfile.ZipFile(dest, 'w', zipfile.ZIP_DEFLATED) as archive:
                for name in reversed(names):
                    archive.writestr(slug + '/' + name, content + name)

        build(pending, files, 'private-note')
        self.assertEqual(self.request(url)[0], 404)
        self.assertNotIn(slug, [s['id'] for s in self.catalog()])
        for names in (files[:-1], (*files, 'reference.mp4')):
            build(target, names, '示例')
            self.assertEqual(self.request(url)[0], 404)
            self.assertNotIn(slug, [s['id'] for s in self.catalog()])
        build(target, files, '正式版')
        item = next(s for s in self.catalog() if s['id'] == slug)
        self.assertEqual(item['packageUrl'], url)
        self.assertEqual(item['packageBytes'], target.stat().st_size)
        self.assertEqual(item['files'], [{'path': p, 'text': '正式版' + p} for p in files])
        self.assertEqual(self.request(url)[2], target.read_bytes())
        self.assertEqual(self.request('/api/skills/moonstage-remix/media/source')[0], 404)
        self.assertNotIn('skills', json.loads(self.request('/api/projects/main')[2]))
        self.assertEqual(json.loads(self.request('/api/projects/'+self.key)[2])['skills'],
                         [{'id': SLUG, 'title': SPEC['title']}])

    def test_post_toolbox_is_local_metadata_only(self):
        slug = 'manju-video-toolbox'
        target = self.root / '.agents/skills/manju-video-toolbox/SKILL.md'
        target.parent.mkdir(parents=True)
        private = self.root / 'local-note.md'
        private.write_text('private-note')
        target.symlink_to(private)
        self.assertNotIn(slug, [s['id'] for s in self.catalog()])
        target.unlink()
        target.write_text('private-note')
        item = next(s for s in self.catalog() if s['id'] == slug)
        self.assertEqual((item['files'], item['media'], item['packageUrl'], item['packageBytes']),
                         ([], [], '', 0))
        self.assertEqual(self.request('/api/skills/manju-video-toolbox/download')[0], 404)
        self.assertNotIn('skills', json.loads(self.request('/api/projects/main')[2]))

    def test_scoped_media_ranges_and_existing_project_links(self):
        skill, = self.catalog()
        media = {m['id']: m for m in skill['media']}
        self.assertEqual(set(media), {'master', 'source', 'birds', 'music', 'foley', 'board'})
        for role, aid in SPEC['videos'].items():
            self.assertEqual(media[role]['url'], f'/api/projects/{self.key}/media/{aid}')
            self.assertEqual(self.request(media[role]['posterUrl'])[2], b'poster')
            self.assertEqual(self.request(media[role]['url'])[2], role.encode())
        for role in SPEC['media']:
            url = media[role]['url']
            self.assertEqual(media[role]['bytes'], 10)
            code, headers, data = self.request(url, extra='Range: bytes=3-5\r\n')
            self.assertEqual((code, headers['Content-Range'], data), (206, 'bytes 3-5/10', b'345'))
            self.assertEqual(self.request(url, extra='Range: bytes=10-\r\n')[0], 416)
            self.assertEqual(self.request(url, 'HEAD')[2], b'')
        for path in ('/media/master', '/media/%2e%2e%2fmusic', '/media/foley.wav', '/download/file'):
            self.assertEqual(self.request(BASE+path)[0], 404)
        self.assertEqual(self.request('/api/skills/other/download')[0], 404)
        self.assertEqual(self.request(BASE+'/download', 'POST')[0], 405)

    def test_invalid_packages_are_never_sent_and_keep_media(self):
        def unavailable():
            item, = self.catalog()
            self.assertEqual((item['packageUrl'], item['packageBytes'], item['files']), ('', 0, []))
            self.assertEqual(len(item['media']), 6)
            self.assertEqual(self.request(BASE+'/download')[0], 404)
        unavailable()
        self.zip.write_bytes(b'bad archive')
        unavailable()
        with zipfile.ZipFile(self.zip, 'w') as archive:
            archive.writestr(SLUG+'/SKILL.md', 'Example')
            archive.comment = b'private note'
        unavailable()
        with zipfile.ZipFile(self.zip, 'w') as archive:
            archive.writestr(SLUG+'/SKILL.md', 'Example')
        self.zip.write_bytes(b'private data' + self.zip.read_bytes())
        unavailable()
        link = zipfile.ZipInfo(SLUG+'/assets/prompt.md')
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for name, data in [(link, b'outside'), ('../SKILL.md', b'outside'), ('bad.md', b'private'),
                           ('assets/V1.mp4', b'video'), ('assets/prompt.md', b'\xff'),
                           ('assets/shots.json', b'{"apiKey":"private-test"}'),
                           ('assets/prompt.md', b'/Users/someone/secret'),
                           ('scripts/common.py', b'x' * (1024*1024+1))]:
            with self.subTest(name=name), zipfile.ZipFile(self.zip, 'w', zipfile.ZIP_DEFLATED) as archive:
                archive.writestr(SLUG+'/SKILL.md', 'Example')
                archive.writestr(SLUG+'/'+name if isinstance(name, str) else name, data)
            unavailable()

    def test_symlinks_and_missing_examples(self):
        outside = self.root / 'outside.zip'
        with zipfile.ZipFile(outside, 'w') as archive:
            archive.writestr(SLUG+'/SKILL.md', 'Example')
        self.zip.symlink_to(outside)
        board = self.sub / SPEC['media']['board']
        board.unlink()
        board.symlink_to(outside)
        post = self.sub / '制作/后期'
        post.rename(self.sub / 'hidden')
        post.symlink_to(self.sub / 'hidden', target_is_directory=True)
        (self.sub / '资产/master.mp4').unlink()
        (self.sub / '资产/source.jpg').unlink()
        item, = self.catalog()
        self.assertEqual(item['files'], [])
        self.assertEqual([m['id'] for m in item['media']], ['source'])
        self.assertNotIn('posterUrl', item['media'][0])
        self.assertEqual(self.request(BASE+'/download')[0], 404)
        for role in SPEC['media']:
            self.assertEqual(self.request(BASE+'/media/'+role)[0], 404)
