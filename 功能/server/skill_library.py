"""Read-only skill packages and their separately registered demonstration media."""
import hashlib
import io
import re
import stat
import zipfile
import zlib
from pathlib import Path

from .project_library import project_id
from .store import Problem


SKILLS = {
    'wancai-clash': {
        'title': '万彩·交锋',
        'projectId': 'main',
        'package': '导出/万彩·交锋-Skill.zip',
        'files': ('SKILL.md', 'prompts/rift.md', 'prompts/tide.md', 'prompts/loom.md',
                  'prompts/yard.md', 'scripts/check.py', 'config.json', 'agents/openai.yaml'),
        'media': {}, 'videos': {}, 'requireAll': True,
    },
    'guoman-fight': {
        'title': '国漫打戏编导',
        'projectId': 'main',
        'package': '导出/国漫打戏编导-Skill.zip',
        'files': ('SKILL.md', 'references/story.md', 'references/boards.md',
                  'references/example.md', 'agents/openai.yaml'),
        'media': {}, 'videos': {}, 'requireAll': True,
    },
    'wancai-film': {
        'title': '雾林·万彩开天',
        'projectId': project_id('雾林·万彩开天'),
        'package': '导出/雾林·万彩开天-Skill.zip',
        'files': (
            'SKILL.md', 'references/generation.md', 'references/adaptation.md', 'references/post.md',
            'assets/prompt.md', 'assets/settings.json', 'assets/shots.json', 'assets/edit.json',
            'assets/expected.json', 'scripts/generate.py', 'scripts/render.py', 'scripts/rebuild.py',
            'scripts/common.py', 'scripts/review.py', 'scripts/make.cjs', 'scripts/wancai-foley.py',
            'scripts/wancai-fx.cpp', 'scripts/plume.cpp', 'agents/openai.yaml',
        ),
        'videos': {'master': '6023e5e9-e078-5122-aebb-b9ee749b4ccd', 'source': '649dca78-c885-434b-9d9e-ead7985b8e09'},
        'media': {'birds': '制作/后期/birds.mp4', 'music': '制作/后期/wancai-124.wav',
                  'foley': '制作/后期/wancai-foley.wav', 'board': '制作/V2-十二镜预览.jpg'},
    },
    'manju-authors': {
        'title': '四位作者的镜头写法',
        'projectId': 'main',
        'package': '导出/漫剧作者蒸馏-Skill.zip',
        'files': ('SKILL.md', 'prompts/lingling.md', 'prompts/ro.md', 'prompts/xiaobai.md',
                  'prompts/huaihuai.md', 'scripts/compose.py', 'config.json'),
        'media': {}, 'videos': {},
        'requireAll': True,
        'studies': {'lingling': '零零.md', 'ro': 'Ro.md',
                    'xiaobai': '新手小白.md', 'huaihuai': '坏坏AI.md'},
    },
    'moonstage-remix': {
        'title': '月下石台 · 视频复刻',
        'projectId': 'main', 'projectLink': False,
        'package': '导出/月下石台-复刻Skill.zip',
        'files': (
            'SKILL.md', 'references/example.json', 'references/source.md',
            'references/production.md', 'references/performance.md', 'references/performance.json',
            'scripts/prepare.py', 'scripts/reference.py', 'scripts/gr.py', 'scripts/review.py',
            'scripts/archive.py', 'scripts/finish.py', 'scripts/labels.swift', 'agents/openai.yaml',
        ),
        'media': {}, 'videos': {}, 'requireAll': True,
    },
}

MAX_BYTES = 1024 * 1024
DIRECTOR_ID = 'short-drama-storyboard'
DIRECTOR_PACKAGE = '导出/分镜导演-Skills.zip'
# Five sibling Skill roots and their MIT notices. Serve only this reviewed
# export. Never expose arbitrary files from a live installation over HTTP.
DIRECTOR_SHA = 'f5df3f0a0071f277b0612903b8e95635314237a96983c1d5a80b5a5aa6db2e5d'
PRIVATE = re.compile(
    r'[\x00-\x08\x0b\x0c\x0e-\x1f]|/(?:Users|home|private|tmp)/|[a-z]:[\\/]Users[\\/]'
    r'|\bBearer\s+[\w.-]{8,}|\bsk-[\w-]{12,}|-----BEGIN [A-Z ]*PRIVATE KEY'
    r"""|(?:api[_-]?key|access[_-]?token|password|secret)["']?\s*[:=]\s*["']?[\w.-]{6,}""", re.I | re.ASCII)


def local_file(root, relative):
    """Only registry literals reach this function. Reject links even inside the project."""
    path = root / relative
    try:
        if path.resolve(strict=True) == path and path.is_file() and path.stat().st_size:
            return path
    except (OSError, RuntimeError):
        pass
    raise Problem('找不到这项资源', 404)


def package(root, slug, spec):
    """Fail closed for the whole download. A broken package must not hide its examples."""
    try:
        path = local_file(root, spec['package'])
        with path.open('rb') as src:
            raw = src.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            return b'', []
        allowed = {slug + '/' + name: name for name in spec['files']}
        texts = {}
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            members = archive.infolist()
            if spec.get('requireAll') and len(members) != len(allowed):
                return b'', []
            if archive.comment or len(members) > len(allowed) or sum(m.file_size for m in members) > MAX_BYTES:
                return b'', []
            # Plain ZIP only. Account for both headers, the ASCII name twice, data and
            # the 22-byte end record so no orphan files or private metadata can ride along.
            if len(raw) != 22 + sum(30 + 46 + 2*len(m.orig_filename) + m.compress_size for m in members):
                return b'', []
            for m in members:
                name = allowed.get(m.orig_filename)
                if (not name or name in texts or m.comment or m.extra or m.flag_bits
                        or stat.S_IFMT(m.external_attr >> 16) not in (0, stat.S_IFREG)
                        or m.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                    return b'', []
                text = archive.read(m).decode('utf-8')
                if PRIVATE.search(text):
                    return b'', []
                texts[name] = text
        if texts.get('SKILL.md', '').strip():
            return raw, [{'path': n, 'text': texts[n]} for n in spec['files'] if n in texts]
    except (ValueError, OSError, RuntimeError, EOFError, zipfile.BadZipFile, zlib.error):
        pass
    return b'', []


def author_studies(root, spec):
    """Read only the four reviewed workbench notes. These stay out of the portable ZIP."""
    result = {}
    for key, name in spec.get('studies', {}).items():
        try:
            path = local_file(root, '资产/参考与展示/作者蒸馏/' + name)
            with path.open('rb') as src:
                raw = src.read(65537)
            text = raw.decode('utf-8')
            if len(raw) <= 65536 and not PRIVATE.search(text):
                result[key] = text
        except (Problem, OSError, UnicodeError):
            continue
    return result


def director_package(root):
    try:
        with local_file(root, DIRECTOR_PACKAGE).open('rb') as f:
            raw = f.read(MAX_BYTES + 1)
        if len(raw) <= MAX_BYTES and hashlib.sha256(raw).hexdigest() == DIRECTOR_SHA:
            return raw
    except (Problem, OSError):
        pass
    return b''


def director_entry(root, raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as bundle:
        files = [{'path': name, 'text': bundle.read(name).decode('utf-8')}
                 for name in bundle.namelist() if name.endswith('/SKILL.md')]
        # Report mismatches without returning any locally changed text.
        missing = set()
        for item in bundle.infolist():
            try:
                p = local_file(root, '.agents/skills/' + item.filename)
                if p.stat().st_size == item.file_size:
                    with p.open('rb') as f:
                        if f.read(item.file_size + 1) == bundle.read(item):
                            continue
            except (Problem, OSError):
                pass
            missing.add(item.filename.split('/')[0])
    return {'id': DIRECTOR_ID, 'title': '分镜导演', 'projectId': 'main', 'media': [],
            'packageUrl': '/api/skills/' + DIRECTOR_ID + '/download', 'packageBytes': len(raw),
            'files': files, 'unmatched': sorted(missing)}


class SkillLibrary:
    def __init__(self, library):
        self.library = library

    def for_project(self, key):
        return [{'id': slug, 'title': spec['title']} for slug, spec in SKILLS.items()
                if spec['projectId'] == key and spec.get('projectLink', True)
                and (spec['media'] or spec['videos'] or package(self.library.root_for(key), slug, spec)[0])]

    def lookup(self, slug):
        if slug not in SKILLS:
            raise Problem('找不到这项技能', 404)
        spec = SKILLS[slug]
        return self.library.root_for(spec['projectId']), spec

    def download(self, slug):
        if slug == DIRECTOR_ID:
            raw = director_package(self.library.root_for('main'))
        else:
            root, spec = self.lookup(slug)
            raw, _ = package(root, slug, spec)
        if not raw:
            raise Problem('没有可下载的技能包', 404)
        return raw

    def director_references(self):
        raw = self.download(DIRECTOR_ID)
        with zipfile.ZipFile(io.BytesIO(raw)) as bundle:
            return {'files': [{'path': name, 'text': bundle.read(name).decode('utf-8')}
                              for name in bundle.namelist()
                              if '/references/' in name and name.endswith('.md')]}

    def media(self, slug, role):
        root, spec = self.lookup(slug)
        if role not in spec['media']:
            raise Problem('找不到这项素材', 404)
        return local_file(root, spec['media'][role])

    def examples(self, root, key, base, spec):
        if not spec['videos'] and not spec['media']:
            return
        try:
            videos = {v['id']: v for v in self.library.index(key, root)['content']['videos']}
        except Problem:
            videos = {}
        for role, aid in spec['videos'].items():
            video = videos.get(aid)
            if not video:
                continue
            try:
                size = self.library.media(key, aid, None).stat().st_size
            except (Problem, OSError, RuntimeError):
                continue
            item = {'id': role, 'url': video['url'], 'bytes': size}
            if video['posterUrl']:
                try:
                    self.library.media(key, aid, 'poster')
                    item['posterUrl'] = video['posterUrl']
                except (Problem, OSError, RuntimeError):
                    pass
            yield item
        for role, relative in spec['media'].items():
            try:
                size = local_file(root, relative).stat().st_size
                yield {'id': role, 'url': base + '/media/' + role, 'bytes': size}
            except (Problem, OSError):
                continue

    def listing(self):
        skills = []
        roots = self.library.roots()
        for slug, spec in SKILLS.items():
            key = spec['projectId']
            if key not in roots:
                continue
            root, base = roots[key], '/api/skills/' + slug
            raw, files = package(root, slug, spec)
            media = list(self.examples(root, key, base, spec))
            if not raw and not (spec['media'] or spec['videos']):
                continue
            skills.append({'id': slug, 'title': spec['title'], 'projectId': key,
                           'packageUrl': base + '/download' if raw else '', 'packageBytes': len(raw),
                           'files': files, 'media': media})
            if spec.get('studies'):
                skills[-1]['studies'] = author_studies(root, spec)
        if 'main' in roots:
            bundle = director_package(roots['main'])
            if bundle:
                skills.insert(1, director_entry(roots['main'], bundle))
            local_ui = roots['main'] / '功能/web/video-breakdown.js'
            if ((local_ui.is_file() or bundle) and (Path.home() / '.codex/skills/rea-video/SKILL.md').is_file()
                    and (Path.home() / '.local/bin/rea-video').is_file()):
                skills.append({'id': 'rea-video', 'title': '成片反拆', 'projectId': 'main',
                               'files': [], 'media': [], 'packageUrl': '', 'packageBytes': 0})
            # The local toolbox is callable in this workspace, not a distributable archive.
            try:
                local_file(roots['main'], '.agents/skills/manju-video-toolbox/SKILL.md')
            except Problem:
                pass
            else:
                skills.append({'id': 'manju-video-toolbox', 'title': '视频后期工具箱', 'projectId': 'main',
                               'files': [], 'media': [], 'packageUrl': '', 'packageBytes': 0})
        return {'skills': skills}
