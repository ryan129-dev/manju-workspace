"""Read project manuscripts and registered media from the local workbench."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import threading
from urllib.parse import quote

from .store import IMAGE_TYPES, Problem, Store, ident
from .storyboard import storyboard_shots


DATABASE = Path('功能/data/studio.db')
PICTURE_SUFFIXES = {'.jpg', '.jpeg', '.png', '.webp'}


def project_id(name):
    return 'p-' + hashlib.sha256(name.encode()).hexdigest()[:20]


def creation_time(path):
    stat = path.stat()
    return getattr(stat, 'st_birthtime', stat.st_mtime)


class ProjectLibrary:
    def __init__(self, current, samples):
        self.current = Path(current).resolve()
        self.base = self.current
        if self.current.parent.name == '项目' and (self.current.parents[1] / DATABASE).is_file():
            self.base = self.current.parents[1]
        self.samples = Path(samples).resolve()
        self.cache = {}
        self.lock = threading.Lock()

    def roots(self):
        roots = {}
        directory = self.base / '项目'
        if directory.is_dir() and not directory.is_symlink():
            children = [p for p in directory.iterdir() if not p.name.startswith('.') and
                        not p.is_symlink() and p.is_dir() and (p / DATABASE).is_file()]
            children.sort(key=creation_time, reverse=True)
            roots.update((project_id(p.name), p) for p in children)
        roots['main'] = self.base
        return roots

    def root_for(self, key):
        if key == 'main':
            return self.base
        root = self.roots().get(key)
        if root is None:
            raise Problem('找不到这个项目', 404)
        return root

    @staticmethod
    def identity(root):
        path = (root / DATABASE).resolve()
        stat = path.stat()
        token = hashlib.sha256(f'{stat.st_dev}/{stat.st_ino}'.encode()).hexdigest()
        return {'database': token}

    def entries(self, port):
        projects = []
        current_id = 'main'
        for key, root in self.roots().items():
            if root == self.current:
                current_id = key
            try:
                index = self.index(key, root)
            except Problem:
                continue
            projects.append(self.summary(index, root, port))
        return {'currentId': current_id, 'projects': projects}

    def summary(self, index, root, port):
        return {**index['summary'], 'port': port if root == self.current else index['port']}

    def detail(self, key, port):
        root = self.root_for(key)
        index = self.index(key, root)
        return {**self.summary(index, root, port), **index['content']}

    def writable_store(self, key, current_store):
        root = self.root_for(key)
        if root == self.current:
            return current_store
        database = self.database_path(root)
        return Store(database, root, self.samples, initialize=False)

    @staticmethod
    def database_path(root):
        database = (root / DATABASE).resolve()
        if not database.is_relative_to(root) or not database.is_file():
            raise Problem('找不到项目数据库', 404)
        return database

    def index(self, key, root):
        database = self.database_path(root)
        # A gallery renders many thumbnails concurrently. Parse the large project body once
        # per committed revision, and never load job history or initialize another database.
        try:
            with self.lock, closing(sqlite3.connect(database.as_uri()+'?mode=ro', uri=True)) as db:
                db.execute('BEGIN')
                revision = db.execute('SELECT revision FROM project WHERE id=1').fetchone()
                if revision is None:
                    raise Problem('项目尚未初始化', 404)
                stat = database.stat()
                version = (stat.st_dev, stat.st_ino, revision[0])
                cached = self.cache.get(root)
                if cached and cached[0] == version:
                    return cached[1]
                state = json.loads(db.execute('SELECT body FROM project WHERE id=1').fetchone()[0])
                files = {aid: (file, poster) for aid, file, poster in db.execute('SELECT asset_id,file,poster FROM media')}
                index = self.build(key, root, state, files)
                self.cache[root] = (version, index)
                return index
        except Problem:
            raise
        except (sqlite3.Error, OSError, ValueError, KeyError, TypeError) as exc:
            raise Problem('无法读取项目数据库', 503) from exc

    def build(self, key, root, state, files):
        name = state.get('projectName') or (root.name if key != 'main' else state['script']['title'])
        port = next((p['port'] for p in state.get('localProjects', []) if p.get('name') == name
                     and type(p.get('port')) is int and 0 < p['port'] < 65536), None)
        if key == 'main' and port is None:
            port = 8791
        images, scripts, videos, media, video_inputs = [], [], [], {}, {}
        for asset in state['assets']:
            aid, kind = asset['id'], asset['type']
            if asset.get('trashed') or not ident(aid) or kind not in (*IMAGE_TYPES, '剧本', 'video'):
                continue
            poster = None
            if aid in files:
                allowed = root / '资产'
                if allowed.is_symlink():
                    continue
                filename, postername = files[aid]
                path = root / filename
                if postername:
                    poster = self.contained_file(root / postername, allowed, PICTURE_SUFFIXES)
            else:
                allowed = self.samples
                url = asset.get('url', '')
                if not url.startswith('/design-media/') or url != '/design-media/'+Path(url).name:
                    continue
                path = allowed / Path(url).name
                poster_url = asset.get('image', '')
                if poster_url == '/design-media/'+Path(poster_url).name:
                    poster = self.contained_file(allowed / Path(poster_url).name, allowed, PICTURE_SUFFIXES)
            allowed_suffixes = {'剧本': ('.md', '.txt'), 'video': ('.mp4',)}.get(kind, PICTURE_SUFFIXES)
            path = self.contained_file(path, allowed, allowed_suffixes)
            if path is None:
                continue
            base_url = '/api/projects/' + key + '/media/' + quote(aid, safe='')
            item = {'id': aid, 'title': asset['title'], 'url': base_url}
            media[aid] = (path, allowed, kind, poster)
            if kind == '剧本':
                filename = (asset.get('importSignature') or [path.name])[0]
                scripts.append({**item, 'importSignature': [filename]})
            elif kind == 'video':
                video_inputs[aid] = {k: asset[k] for k in ('generationInputs', 'videoParameters', 'enhancement')
                                     if k in asset}
                details = {field: asset[field] for field in
                           ('duration', 'width', 'height', 'fps', 'desc', 'shotId', 'model', 'tags') if field in asset}
                videos.append({**item, **details, 'posterUrl': base_url+'/poster' if poster else '',
                               'thumbUrl': base_url+'/thumb' if poster else ''})
            else:
                images.append({**item, 'thumbUrl': base_url+'/thumb', 'type': kind})
        script = {k: state['script'].get(k, '') for k in ('title', 'text')}
        shots = storyboard_shots(state, images)
        content = {'script': script, 'scripts': scripts, 'images': images, 'shots': shots, 'videos': videos[::-1]}
        summary = {'id': key, 'name': name, 'scriptCount': len(scripts) + bool(script['text'].strip()),
                   'imageCount': len(images), 'shotCount': len(shots), 'videoCount': len(videos),
                   'coverUrl': images[0]['thumbUrl'] if images else next(
                       (video['thumbUrl'] for video in reversed(videos) if video['thumbUrl']), '')}
        return {'summary': summary, 'content': content, 'media': media, 'port': port, 'video_inputs': video_inputs}

    @staticmethod
    def contained_file(path, allowed, suffixes):
        path = path.resolve()
        if path.is_relative_to(allowed) and path.suffix.lower() in suffixes and path.is_file():
            return path
        return None

    def media(self, key, aid, rendition):
        root = self.root_for(key)
        item = self.index(key, root)['media'].get(aid)
        if not item:
            raise Problem('找不到这项素材', 404)
        path, allowed, kind, poster = item
        if rendition == 'poster' or (kind == 'video' and rendition == 'thumb'):
            path = poster
        if (path is None or path.resolve() != path or not path.is_relative_to(allowed)
                or not path.is_file() or (rendition and kind == '剧本')):
            raise Problem('素材文件不存在', 404)
        return path
