"""Video input snapshots are separate from editable scripts, notes and output metadata."""
import json
import os
import tempfile
from pathlib import Path

from .enhancement_jobs import MODES as ENHANCEMENT_MODES
from .store import Problem, ident, numeric, require


DIRECTORY = Path('制作/视频Prompt')
MAX_BYTES = 1024 * 1024
TEXT_FIELDS = ('note', 'prompt', 'model', 'provider', 'ratio', 'resolution', 'taskId', 'mode')


def validate(record):
    """Allow only archived, portable metadata. Never forward a provider response or a file URL."""
    require(isinstance(record, dict), '需要视频生成记录')
    kind = record.get('kind')
    require(kind in ('generated', 'draft', 'edited', 'local'), '生成记录的类型无效')
    require(set(record) <= {'kind', *TEXT_FIELDS, 'audio', 'duration', 'refs', 'sources', 'evidence'},
            '生成记录包含未支持的字段')
    for field in TEXT_FIELDS:
        if field in record:
            value = record[field]
            require(isinstance(value, str) and '\0' not in value, '生成记录需要文本字段')
    if 'duration' in record:
        require(numeric(record['duration']) and record['duration'] > 0, '请求时长无效')
    if 'audio' in record:
        require(type(record['audio']) is bool, '声音选项无效')
    require(record.get('mode', 'unknown') in ('unknown', 'text', 'first_frame', 'reference'), '输入方式无效')
    evidence = record.get('evidence', [])
    require(isinstance(evidence, list) and all(isinstance(s, str) and not s.startswith('/')
            and '://' not in s and '..' not in s.split('/') for s in evidence), '请用相对文件名标注记录来源')
    if kind == 'local':
        require(set(record) <= {'kind', 'note', 'evidence'} and record.get('note', '').strip(),
                '本机制作请注明制作方式')
    elif kind == 'edited':
        require(set(record) <= {'kind', 'note', 'sources', 'evidence'}, '后期版请关联原片')
        sources = record.get('sources')
        require(isinstance(sources, list) and sources, '缺少原片')
        for src in sources:
            require(isinstance(src, dict) and set(src) <= {'videoId', 'projectId', 'label'}
                    and ident(src.get('videoId')) and ident(src.get('projectId', 'main'))
                    and isinstance(src.get('label', ''), str), '原片关联无效')
    else:
        require('sources' not in record and record.get('prompt', '').strip(), '缺少提示词')
        refs = record.get('refs', [])
        require(isinstance(refs, list) and not (refs and record.get('mode') == 'text'), '参考图列表无效')
        for ref in refs:
            require(isinstance(ref, dict) and ref and set(ref) <= {'assetId', 'resourceId', 'title'}
                    and all(ident(ref[f]) for f in ('assetId', 'resourceId') if f in ref)
                    and isinstance(ref.get('title', ''), str), '参考图关联无效')
    raw = json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False).encode('utf-8') + b'\n'
    require(len(raw) <= MAX_BYTES, '生成记录超过 1 MB')
    return raw


def snapshot(root, video, inputs):
    enhancement = inputs.get('enhancement')
    if enhancement:
        label = ENHANCEMENT_MODES[enhancement.get('mode', 'fps60')]
        return {'kind': 'edited', 'sources': [{'videoId': enhancement['sourceId'], 'label': '增强前的原片'}],
                'note': f'本机 {label}。' + video.get('desc', ''), 'evidence': ['工作台增强记录']}
    job = inputs.get('generationInputs')
    if job:
        return {'model': video.get('model', ''), 'mode': job.get('videoInputMode', 'first_frame'),
                **inputs.get('videoParameters', {}), 'kind': 'generated' if job.get('exact') is True else 'draft',
                'refs': [{'assetId': aid} for aid in job['refs']], 'prompt': job['prompt'],
                'evidence': ['工作台生成队列']}
    path = root / DIRECTORY / (video['id'] + '.json')
    if path.resolve() != path:
        raise Problem('无效的档案路径')
    if not path.exists():
        return None
    require(path.is_file() and path.stat().st_size <= MAX_BYTES, '无效的档案')
    return json.loads(path.read_bytes())


def read_record(root, video, inputs, images):
    try:
        record = snapshot(root, video, inputs)
        if record is None:
            return {'kind': 'missing', 'note': '尚未登记生成记录。'}
        validate(record)
        if 'refs' in record:
            refs = []
            for ref in record['refs']:
                image = images.get(ref.get('assetId'))
                refs.append({'title': image['title'], **ref, 'url': image['url'], 'thumbUrl': image['thumbUrl']}
                            if image else ref)
            record = {**record, 'refs': refs}
        return record
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RuntimeError):
        return {'kind': 'missing', 'note': '生成记录无法读取，请检查档案格式与关联。'}


def review_points(root, video):
    """Optional viewing notes are separate from the immutable model input."""
    path = root / '制作/视频复核' / (video['id'] + '.json')
    try:
        if not path.is_file() or path.resolve() != path or path.stat().st_size > 16384:
            return []
        points = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(points, list) or len(points) > 50:
            return []
        valid = []
        for point in points:
            t, text = point['start'], point['text']
            if (numeric(t) and 0 <= t < video['duration'] and isinstance(text, str)
                    and text.strip() and len(text) <= 150):
                valid.append({'start': t, 'text': text.strip()})
        return sorted(valid, key=lambda p: p['start'])
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RuntimeError):
        return []


class VideoPrompts:
    def __init__(self, library, store):
        self.library = library
        self.store = store

    def collection_store(self):
        return self.library.writable_store('main', self.store)

    def listing(self):
        with self.collection_store().connect() as db:
            exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='prompt_favorites'").fetchone()
            favorites = {tuple(row) for row in db.execute('SELECT project, video FROM prompt_favorites')} if exists else set()
        videos, unavailable = [], []
        for key, root in self.library.roots().items():
            try:
                index = self.library.index(key, root)
            except Problem:
                unavailable.append(root.name)
                continue
            images = {item['id']: item for item in index['content']['images']}
            for video in index['content']['videos']:
                aid = video['id']
                record = read_record(root, video, index['video_inputs'][aid], images)
                output = {k: v for k, v in video.items() if k not in ('desc', 'model', 'tags')}
                if points := review_points(root, video):
                    output['reviewPoints'] = points
                videos.append({**output, 'projectId': key, 'projectName': index['summary']['name'],
                               'record': record, 'favorite': (key, aid) in favorites})
        return {'videos': videos, 'unavailable': unavailable}

    def video(self, key, aid):
        root = self.library.root_for(key)
        index = self.library.index(key, root)
        if not ident(aid) or aid not in index['video_inputs']:
            raise Problem('找不到已登记的视频', 404)
        return root, index

    def favorite(self, key, aid, body):
        self.video(key, aid)
        selected = body.get('favorite')
        require(type(selected) is bool, '请指定是否收藏')
        with self.collection_store().connect(write=True) as db:
            db.execute('''CREATE TABLE IF NOT EXISTS prompt_favorites(
                          project TEXT, video TEXT, PRIMARY KEY(project, video))''')
            if selected:
                db.execute('INSERT OR IGNORE INTO prompt_favorites VALUES (?,?)', (key, aid))
            else:
                db.execute('DELETE FROM prompt_favorites WHERE project=? AND video=?', (key, aid))
        return {'favorite': selected}

    def check_sources(self, key, aid, sources):
        pending = [(src.get('projectId', key), src['videoId']) for src in sources]
        visited = set()
        while pending:
            project, video = pending.pop()
            require((project, video) != (key, aid), '原片关联不能形成循环')
            if (project, video) in visited:
                continue
            visited.add((project, video))
            root, index = self.video(project, video)
            item = next(v for v in index['content']['videos'] if v['id'] == video)
            record = read_record(root, item, index['video_inputs'][video], {})
            pending.extend((src.get('projectId', project), src['videoId']) for src in record.get('sources', []))

    def register(self, key, aid, record):
        """Serialize source checks with publication, even across different project servers."""
        raw = validate(record)
        with self.collection_store().connect(write=True):
            return self.install(key, aid, record, raw)

    def install(self, key, aid, record, raw):
        root, index = self.video(key, aid)
        if index['video_inputs'][aid]:
            raise Problem('工作台已保存此视频的生成记录', 409)
        for ref in record.get('refs', []):
            if 'assetId' in ref:
                require(any(i['id'] == ref['assetId'] for i in index['content']['images']), '参考图尚未入库')
        self.check_sources(key, aid, record.get('sources', []))
        directory = root / DIRECTORY
        require(directory.resolve() == directory, '生成记录目录无效')
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / (aid + '.json')
        with tempfile.NamedTemporaryFile(dir=directory) as tmp:
            tmp.write(raw)
            tmp.flush()
            try:
                os.link(tmp.name, path)
            except FileExistsError:
                try:
                    same = (not path.is_symlink() and path.is_file() and path.stat().st_size <= MAX_BYTES
                            and json.loads(path.read_bytes()) == record)
                except (OSError, ValueError, RecursionError):
                    same = False
                if not same:
                    raise Problem('已登记其他生成记录，原文已保留', 409) from None
        return {'id': aid, 'kind': record['kind']}
