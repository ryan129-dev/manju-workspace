"""One local GPU queue for the project library. Independent of paid generation jobs."""
import hashlib
import json
import logging
from pathlib import Path
import tempfile
import threading
import uuid

from . import frame_enhancement as flow
from . import super_resolution as sr
from .media import probe
from .store import Problem, dump, ident, require


MODES = {'fps60': '60 帧增强', 'hd': '1080p 超分', 'hd60': '1080p 超分 + 60 帧'}


class Stopped(Exception):
    pass


def public(row):
    return {'id': row['id'], 'sourceId': row['source'], 'mode': row['mode'], 'status': row['status'],
            'progress': row['progress'], 'stage': row['stage'], 'error': row['error'],
            'resultId': row['id'] if row['status'] == 'succeeded' else ''}


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


class EnhancementQueue:
    def __init__(self, store, library):
        self.store = store
        self.library = library
        self.guard = threading.Lock()
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.thread = threading.Thread(target=self.run, name='manju-enhancement', daemon=True)
        with store.connect(True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS enhancements(
                  id TEXT PRIMARY KEY, project TEXT NOT NULL, identity TEXT NOT NULL, source TEXT NOT NULL,
                  status TEXT NOT NULL, progress INTEGER NOT NULL, stage TEXT NOT NULL, error TEXT NOT NULL)""")
            # All existing jobs were frame-rate conversions. Preserve IDs, request bindings and row order.
            if not any(r['name'] == 'mode' for r in db.execute('PRAGMA table_info(enhancements)')):
                db.execute("""ALTER TABLE enhancements ADD COLUMN mode TEXT NOT NULL
                              DEFAULT 'fps60' CHECK(mode IN ('fps60','hd','hd60'))""")
            db.execute("""CREATE TABLE IF NOT EXISTS enhancement_requests(
                  token TEXT PRIMARY KEY, job TEXT NOT NULL REFERENCES enhancements(id))""")

    def start(self):
        # Only the process holding the studio service lock starts a worker.
        with self.store.connect(True) as db:
            db.execute("UPDATE enhancements SET status='queued',progress=0,stage='等待恢复' WHERE status='running'")
        self.thread.start()

    def close(self):
        self.stop.set()
        self.wake.set()
        if self.thread.is_alive():
            self.thread.join()

    def project(self, key):
        root = self.library.root_for(key)
        videos = self.library.index(key, root)['content']['videos']
        return self.library.identity(root)['database'], {v['id']: v for v in videos}

    def listing(self, key):
        identity, videos = self.project(key)

        def unavailable(backend):
            try:
                backend.engine()
            except Problem as exc:
                return str(exc)
            return ''

        reason, hd_reason = unavailable(flow), unavailable(sr)
        with self.store.connect() as db:
            rows = db.execute('SELECT * FROM enhancements WHERE project=? AND identity=? ORDER BY rowid DESC',
                              (key, identity))
            jobs = [public(r) for r in rows if r['source'] in videos and
                    (r['status'] != 'succeeded' or r['id'] in videos)]
        return {'available': not reason, 'reason': reason, 'hdAvailable': not hd_reason,
                'hdReason': hd_reason, 'jobs': jobs}

    def submit(self, key, body):
        source = body.get('sourceId')
        require(ident(source), '请选择项目中的原视频')
        mode = body.get('mode', 'fps60')
        require(isinstance(mode, str) and mode in MODES, '请选择补帧、超分或超分加补帧')
        try:
            token = str(uuid.UUID(str(body.get('requestId'))))
        except ValueError:
            raise Problem('需要有效的请求编号') from None
        with self.guard:
            identity, videos = self.project(key)
            if source not in videos:
                raise Problem('找不到本项目的原视频', 404)
            original = self.library.media(key, source, None)
            # Retries of an existing request must work even when hardware is temporarily unavailable.
            with self.store.connect() as db:
                existing = db.execute('''SELECT j.* FROM enhancements j JOIN enhancement_requests r
                                         ON r.job=j.id WHERE r.token=?''', (token,)).fetchone()
            if existing:
                require((existing['project'], existing['identity'], existing['source'], existing['mode']) ==
                        (key, identity, source, mode), '同一请求编号不能用于不同视频或增强方式')
                return public(existing)
            video = videos[source]
            # Older entries may lack the dimensions or frame rate stored by newer importers.
            if not all(video.get(k) for k in ('width', 'height', 'fps')):
                video = probe(original, 'video')
            if mode != 'hd':
                require(float(video.get('fps', 0)) < 59.9, '原片已达到 60 帧，无需再次补帧')
            if mode != 'fps60':
                sr.output_size(video.get('width', 0), video.get('height', 0))
                sr.engine()
            if mode != 'hd':
                flow.engine()
            return self._enqueue(key, identity, videos, source, token, mode)

    def _enqueue(self, key, identity, videos, source, token, mode):
        with self.store.connect(True) as db:
            rows = db.execute("""SELECT * FROM enhancements WHERE project=? AND identity=? AND source=? AND mode=?
                                AND status IN ('queued','running','succeeded') ORDER BY rowid DESC""",
                              (key, identity, source, mode))
            row = next((r for r in rows if r['status'] != 'succeeded' or r['id'] in videos), None)
            if not row:
                jid = str(uuid.uuid4())
                db.execute("""INSERT INTO enhancements(id,project,identity,source,mode,status,progress,stage,error)
                              VALUES(?,?,?,?,?,'queued',0,'排队中','')""", (jid, key, identity, source, mode))
                row = db.execute('SELECT * FROM enhancements WHERE id=?', (jid,)).fetchone()
            db.execute('INSERT INTO enhancement_requests VALUES(?,?)', (token, row['id']))
        self.wake.set()
        return public(row)

    def cancel(self, key, jid):
        identity, _ = self.project(key)
        with self.guard, self.store.connect(True) as db:
            db.execute("""UPDATE enhancements SET status='cancelled',stage='已取消'
                          WHERE project=? AND identity=? AND id=? AND status IN ('queued','running')""",
                       (key, identity, jid))
            row = db.execute('SELECT * FROM enhancements WHERE project=? AND identity=? AND id=?',
                             (key, identity, jid)).fetchone()
            if not row:
                raise Problem('找不到本项目的增强任务', 404)
            return public(row)

    def run(self):
        while not self.stop.is_set():
            self.wake.clear()
            try:
                with self.store.connect(True) as db:
                    job = db.execute("SELECT * FROM enhancements WHERE status='queued' ORDER BY rowid LIMIT 1").fetchone()
                    if job:
                        db.execute("UPDATE enhancements SET status='running',stage='准备中' WHERE id=?", (job['id'],))
                if job:
                    self.execute(job)
                    continue
            except Exception:
                logging.exception('读取本机增强队列失败')
            self.wake.wait(5)

    def execute(self, job):
        key, source, jid, mode = job['project'], job['source'], job['id'], job['mode']

        def update(pct, label):
            if self.stop.is_set():
                raise Stopped()
            with self.store.connect(True) as db:
                if not db.execute("""UPDATE enhancements SET progress=?,stage=?
                                     WHERE id=? AND status='running'""", (pct, label, jid)).rowcount:
                    raise Stopped()

        def check():
            identity, videos = self.project(key)
            require(identity == job['identity'] and source in videos, '原片或项目已变更，请重新选择')
            return videos

        try:
            videos = check()
            if jid not in videos:
                store = self.library.writable_store(key, self.store)
                original = self.library.media(key, source, None)
                parent = store.root / '资产' / '工作台生成'
                require(parent.resolve() == parent, '项目的生成目录无效')
                parent.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(prefix='.flow-', dir=parent) as tmp:
                    bundle = Path(tmp) / 'bundle'
                    bundle.mkdir()
                    final = parent / jid
                    if final.exists():
                        # A service interruption can happen between the bundle rename and DB commit.
                        require(final.resolve()==final and all((final/f).is_file() and not (final/f).is_symlink()
                                for f in ('video.mp4','poster.jpg','meta.json')), '历史增强文件不完整')
                        asset = json.loads((final/'meta.json').read_text(encoding='utf-8'))
                        require(asset['id']==jid and asset['enhancement']['sourceId']==source
                                and asset['enhancement'].get('mode', 'fps60')==mode
                                and asset['enhancement'].get('sourceSha256')==sha(original)
                                and asset['importSignature'][-1]==sha(final/'video.mp4'), '无法恢复同一版本')
                    else:
                        before = original.stat()
                        if mode == 'fps60':
                            info, metrics = flow.enhance(original, bundle, update)
                        else:
                            info, metrics = sr.enhance(original, bundle, update, fps60=mode == 'hd60')
                        after = original.stat()
                        require((before.st_ino, before.st_mtime_ns, before.st_size)==
                                (after.st_ino, after.st_mtime_ns, after.st_size), '处理期间原片有变更')
                        title = videos[source]['title'][:150]+' · '+MODES[mode]+' · 待审'
                        url = '/api/media/'+jid
                        sound = '原音轨已核对' if metrics.get('audioTracks') else '原片无音轨'
                        tags = ['本机增强']
                        desc = ''
                        if mode != 'fps60':
                            tags.append('超分')
                            w, h = metrics['size']
                            ow, oh = metrics['outputSize']
                            desc = (f"原片 {w} × {h}，本机 {metrics['scaleFactor']:g} 倍超分，"
                                    f"适配至 {ow} × {oh}。")
                        if mode != 'hd':
                            tags.append('60 帧')
                            desc += f"共 {metrics['outputFrames']} 帧，其中 {metrics['insertedFrames']} 帧使用光流补帧。"
                        else:
                            desc += '保留原帧率。'
                        asset = dict(id=jid, type='video', title=title, url=url, image=url+'/poster',
                                     tags=[*tags,'待审'], desc=desc+sound+'。',
                                     importSignature=[title+'.mp4','video',sha(bundle/'video.mp4')],
                                     enhancement=dict(sourceId=source, requestId=jid, sourceSha256=sha(original),
                                                      method='VideoToolbox', mode=mode, metrics=metrics), **info)
                        (bundle/'meta.json').write_text(dump(asset), encoding='utf-8')
                    # Cancellation and asset installation have one ordering, even for a child project.
                    with self.guard:
                        update(99, '登记新版')
                        check()
                        require(self.library.media(key, source, None)==original, '原片路径有变更')
                        store.install_import(asset, bundle, 'video.mp4', 'poster.jpg')
                        self.finish(jid)
                        return
            self.finish(jid)
        except Stopped:
            # A cancelled row is already terminal. A running row resumes on restart.
            return
        except Exception as exc:
            logging.exception('增强任务失败 %s', jid)
            reason = str(exc) if isinstance(exc, ValueError) else '本机增强失败，请检查磁盘空间和视频文件'
            with self.store.connect(True) as db:
                db.execute("""UPDATE enhancements SET status='failed',stage='处理失败',error=?
                              WHERE id=? AND status='running'""", (reason[:260],jid))

    def finish(self, jid):
        with self.store.connect(True) as db:
            db.execute("""UPDATE enhancements SET status='succeeded',stage='已完成',progress=100
                          WHERE id=? AND status='running'""", (jid,))
