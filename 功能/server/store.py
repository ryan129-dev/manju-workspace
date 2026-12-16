"""Durable project edits, job snapshots and media associations."""
import contextlib
import json
import math
import re
import sqlite3
import time
import uuid
from pathlib import Path
from . import video_provider
from .generation_prompt import submitted_prompt


class Problem(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class Conflict(Problem):
    def __init__(self, snapshot):
        super().__init__('项目已有更新，请合并后保存', 409)
        self.snapshot = snapshot


SEED = Path(__file__).with_name('project_seed.json')
EDGES = {'script': {'shot'}, 'asset': {'shot', 'image', 'video'}, 'shot': {'image', 'video'},
         'image': {'video'}, 'video': set()}
ID = re.compile(r'^[A-Za-z0-9_.:-]{1,140}$')
ACTIVE = ('queued', 'submitting', 'running')
IMAGE_TYPES = ('image', '角色', '场景', '道具')
def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def require(test, message):
    if not test:
        raise Problem(message)


def ident(value):
    return isinstance(value, str) and bool(ID.fullmatch(value))


def numeric(value):
    return type(value) in (int, float) and math.isfinite(value)


def generation_inputs(spec):
    # Older jobs recorded the authored prompt, but not the provider's final wording.
    inputs = {'refs': spec['refs'], 'prompt': spec.get('submittedPrompt', spec['prompt']),
              'exact': 'submittedPrompt' in spec}
    if 'videoProfile' in spec:
        inputs.update(videoProfile=spec['videoProfile'], videoInputMode=spec['videoInputMode'])
    return inputs


def check_preview(preview, spec):
    if preview is None:
        return
    require(isinstance(preview, dict), '请刷新节点生成预览')
    require(spec['refs'], '请先添加参考图')
    final_prompt = spec.get('submittedPrompt') or submitted_prompt(spec['kind'], spec['prompt'], spec['ratio'])
    require(preview.get('refs') == spec['refs'] and preview.get('prompt') == final_prompt,
            '节点输入已更新，请核对参考图和 Prompt 后再生成')
    for field in ('videoProfile', 'videoInputMode'):
        require(field not in preview or preview[field] == spec.get(field), '视频生成设置已更新，请刷新后核对输入')


def check_storyboard_scenes(scenes, pictures):
    require(isinstance(scenes, list), '分镜场景必须是列表')
    ids = set()
    for scene in scenes:
        require(isinstance(scene, dict) and ident(scene.get('id')) and scene['id'] not in ids,
                '分镜场景编号重复或无效')
        require(isinstance(scene.get('title'), str) and scene['title'].strip(), '请填写分镜场景名称')
        require(isinstance(scene.get('fourGrid', False), bool), '分镜场景的四宫格标记无效')
        reference = scene.get('referenceAssetId')
        require(reference is None or (ident(reference) and reference in pictures), '分镜场景参考图未入库')
        ids.add(scene['id'])
    return ids


def check_project(state, old):
    """Media bytes/locations are exclusively registered by an import or generation."""
    require(isinstance(state, dict), '缺少项目数据')
    script = state.get('script')
    require(isinstance(script, dict) and all(isinstance(script.get(k), str) for k in ('title', 'text')), '剧本数据不完整')
    assets = state.get('assets')
    require(isinstance(assets, list) and all(isinstance(a, dict) and ident(a.get('id')) for a in assets), '资产字段无效')
    previous = {a['id']: a for a in old['assets']}
    require(len(assets) == len(previous) and {a['id'] for a in assets} == set(previous), '资产列表已变化，请刷新')
    editable = {'title', 'tags', 'starred', 'desc', 'type', 'trashed'}
    for a in assets:
        saved = previous[a['id']]
        require(a.get('type') == saved.get('type') or
                (saved.get('image') and saved['type'] not in ('video','剧本') and a.get('type') in IMAGE_TYPES),
                '只能调整图片的资产分类')
        require(isinstance(a.get('trashed', False), bool) and isinstance(a.get('starred', False), bool), '资产状态无效')
        require({k:v for k,v in a.items() if k not in editable} == {k:v for k,v in saved.items() if k not in editable}, '文件关联由资产库管理')
        require(isinstance(a.get('title'), str) and a['title'].strip() and isinstance(a.get('desc',''), str), '资产名称或描述无效')
        require(isinstance(a.get('tags',[]), list) and all(isinstance(t, str) for t in a.get('tags',[])), '标签无效')
    shots = state.get('shots')
    require(isinstance(shots, list), '剧本分镜必须是列表')
    pictures = {asset['id'] for asset in assets if asset['type'] in IMAGE_TYPES}
    scene_ids = check_storyboard_scenes(state.get('storyboardScenes', []), pictures)
    ids = set()
    media_urls = {'', None} | {a.get('image') for a in assets}
    for s in shots:
        require(isinstance(s,dict) and ident(s.get('id')) and s['id'] not in ids, '镜号重复或无效')
        ids.add(s['id'])
        require(isinstance(s.get('title'),str) and s['title'].strip() and isinstance(s.get('desc',''),str) and isinstance(s.get('camera',''),str), '镜头内容无效')
        require(numeric(s.get('duration')) and 0 < s['duration'] <= 3600, '镜头时长应在 0 到 3600 秒之间')
        require(s.get('image') in media_urls, '镜头参考图未入库')
        frame = s.get('frameAssetId')
        scene = s.get('sceneId')
        require(frame is None or (ident(frame) and frame in pictures), '分镜关键帧未入库')
        require(scene is None or (ident(scene) and scene in scene_ids), '找不到镜头对应的分镜场景')

    if 'graphs' not in state:
        # Preview writers submit shot data. Keep the older editor and job records addressable.
        existing = {g.get('shotId', s['id']): g for s, g in zip(old['shots'], old.get('graphs', []))}
        state['graphs'] = [existing.get(s['id']) or {
            'shotId': s['id'], 'nodes': [{'id': 'shot', 'kind': 'shot', 'x': 0, 'y': 0, 'w': 270}], 'edges': []
        } for s in shots]
    graphs = state['graphs']
    require(isinstance(graphs,list) and len(shots) == len(graphs), '镜头和画布必须一一对应')
    for s, g in zip(shots, graphs):
        require(isinstance(g,dict) and g.get('shotId',s['id']) == s['id'] and isinstance(g.get('nodes'),list) and isinstance(g.get('edges'),list), '画布不属于该镜头')
        g['shotId'] = s['id']
        nodes = {}
        for n in g['nodes']:
            require(isinstance(n,dict) and ident(n.get('id')) and n['id'] not in nodes and n.get('kind') in EDGES, '节点重复或无效')
            require(all(numeric(n.get(k)) for k in ('x','y','w')) and 0 < n['w'] < 5000, '节点坐标或宽度无效')
            if n.get('ref') or n['kind'] in ('asset','image','video'):
                require(n.get('ref') in previous, '节点关联的资产不存在')
                if n['kind'] == 'video':
                    require(previous[n['ref']]['type']=='video', '视频节点需要视频资产')
                else:
                    require(previous[n['ref']]['type']!='video', '参考节点需要图像资产')
            require(n.get('image') in media_urls, '节点图像未入库')
            nodes[n['id']] = n
        require(nodes.get('shot',{}).get('kind') == 'shot', '画布缺少主镜头节点')
        edges=set()
        for edge in g['edges']:
            require(isinstance(edge,dict) and ident(edge.get('from')) and ident(edge.get('to')), '连线字段无效')
            pair=edge['from'],edge['to']
            require(all(n in nodes for n in pair) and pair not in edges and nodes[pair[1]]['kind'] in EDGES[nodes[pair[0]]['kind']], '连线重复或端口不兼容')
            edges.add(pair)
    state.pop('jobs',None)
    require(isinstance(state.get('nodePrompts',{}),dict), '提示词数据无效')


class Store:
    def __init__(self, database, root, sample_dir, *, initialize=True):
        self.database, self.root, self.sample_dir = Path(database), Path(root), Path(sample_dir)
        self.database_uri = self.database.resolve().as_uri() + ('?mode=rwc' if initialize else '?mode=rw')
        if not initialize:
            return
        self.database.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript("""
                CREATE TABLE IF NOT EXISTS project(id INTEGER PRIMARY KEY CHECK(id=1),revision INTEGER NOT NULL,body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,request_id TEXT UNIQUE NOT NULL,shot_id TEXT NOT NULL,
                    kind TEXT NOT NULL,origin TEXT NOT NULL,source TEXT NOT NULL,status TEXT NOT NULL,
                    spec TEXT NOT NULL,remote TEXT,error TEXT,result TEXT,created REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS job_requests(request_id TEXT PRIMARY KEY,job_id TEXT NOT NULL REFERENCES jobs(id));
                INSERT OR IGNORE INTO job_requests(request_id,job_id) SELECT request_id,id FROM jobs;
                CREATE TABLE IF NOT EXISTS media(asset_id TEXT PRIMARY KEY,file TEXT NOT NULL,poster TEXT);
            """)
            seed=json.loads(SEED.read_text())
            seed.pop('jobs',None)
            db.execute('INSERT OR IGNORE INTO project VALUES(1,1,?)',(dump(seed),))

    @contextlib.contextmanager
    def connect(self, write=False):
        db=sqlite3.connect(self.database_uri,uri=True,timeout=15,isolation_level=None)
        db.row_factory=sqlite3.Row
        try:
            if write: db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _read(db):
        row=db.execute('SELECT revision,body FROM project WHERE id=1').fetchone()
        return row['revision'],json.loads(row['body'])

    @staticmethod
    def _job(row,indices):
        j={k:row[k] for k in ('id','origin','kind','source','status','error','result')}
        spec=json.loads(row['spec'])
        j.update(shotId=row['shot_id'],index=indices.get(row['shot_id'],-1),done=row['status'] not in ACTIVE,
                 started=int(row['created']*1000),prompt=spec['prompt'],inputs=generation_inputs(spec))
        return j

    def _snapshot(self,db,jobs_only=False):
        rev,state=self._read(db)
        indices={s['id']:i for i,s in enumerate(state['shots'])}
        jobs=[self._job(j,indices) for j in db.execute('SELECT * FROM jobs ORDER BY created DESC')]
        if jobs_only: return {'revision':rev,'jobs':jobs}
        state['jobs']=jobs
        return {'revision':rev,'state':state}

    def snapshot(self,jobs_only=False):
        with self.connect() as db:
            db.execute('BEGIN')
            return self._snapshot(db,jobs_only)

    def video_profile(self):
        with self.connect() as db:
            return db.execute("SELECT json_extract(body,'$.videoProfile') FROM project WHERE id=1").fetchone()[0]

    @staticmethod
    def _write(db,state):
        db.execute('UPDATE project SET revision=revision+1,body=? WHERE id=1',(dump(state),))

    def save(self, revision, state):
        with self.connect(True) as db:
            rev,old=self._read(db)
            if revision!=rev: raise Conflict(self._snapshot(db))
            check_project(state,old)
            graphs={s['id']:{n['id'] for n in g['nodes']} for s,g in zip(state['shots'],state['graphs'])}
            for row in db.execute("SELECT shot_id,source,origin FROM jobs WHERE status IN ('queued','submitting','running')"):
                require({row['origin'],row['source']} <= graphs.get(row['shot_id'],set()), '任务进行中，请保留对应镜头和输入节点')
            if state!=old: self._write(db,state)
            return self._snapshot(db)

    def create_job(self, payload):
        request_id=payload.get('requestId')
        require(ident(request_id),'缺少有效的请求编号')
        shot_id,origin,source,kind=(payload.get(k) for k in ('shotId','origin','source','kind'))
        prompt=payload.get('prompt')
        require(kind in ('image','video') and isinstance(prompt,str) and 0 < len(prompt.strip()) <= 32000,'请输入有效的图像或视频提示词')
        with self.connect(True) as db:
            _,state=self._read(db)
            indices={s['id']:i for i,s in enumerate(state['shots'])}
            existing=db.execute('SELECT j.* FROM job_requests r JOIN jobs j ON j.id=r.job_id WHERE r.request_id=?',
                                (request_id,)).fetchone()
            if existing:
                spec=json.loads(existing['spec'])
                require((shot_id,origin,source,kind,prompt.strip())==(existing['shot_id'],existing['origin'],existing['source'],existing['kind'],spec['prompt']), '同一请求编号不能用于不同任务')
                check_preview(payload.get('preview'), spec)
                return self._job(existing,indices)
            require(shot_id in indices,'找不到镜头')
            i=indices[shot_id]; s,g=state['shots'][i],state['graphs'][i]
            nodes={n['id']:n for n in g['nodes']}
            require(origin in nodes and source in nodes, '来源节点不存在')
            refs=[]
            profile = state.get('videoProfile') if kind == 'video' else None
            reference_video = profile == video_provider.PROFILE_SD25 and source == 'shot'
            if reference_video:
                require(nodes[origin]['kind'] in ('shot','video'), '从图片节点生成视频时请选择该图片作为首帧')
                refs = list(dict.fromkeys(nodes[e['from']]['ref'] for e in g['edges']
                                          if e['to'] == 'shot' and nodes[e['from']]['kind'] == 'asset'))
                require(refs, '请给分镜连接参考图，或选择一张关键帧')
                require(len(refs) <= video_provider.MAX_REFERENCE_IMAGES,
                        f'Seedance 2.5 最多支持 {video_provider.MAX_REFERENCE_IMAGES} 张参考图')
            elif kind=='video':
                frame=nodes[source]
                require(frame['kind'] in ('image','asset') and frame.get('ref'), '请选定用于生视频的关键帧')
                refs.append(frame['ref'])
            else:
                require(nodes[source]['kind'] in ('shot','asset'), '请从镜头或参考图生成关键帧')
                if nodes[origin]['kind'] in ('asset','image'):
                    refs.append(nodes[origin]['ref'])
                if nodes[source]['kind']=='asset': refs.append(nodes[source]['ref'])
                refs.extend(nodes[e['from']]['ref'] for e in g['edges']
                            if e['to'] in (source,origin) and nodes[e['from']]['kind']=='asset')
                refs=list(dict.fromkeys(refs))
                require(len(refs)<=3, '工作区一次支持最多 3 张参考图，请调整引用后再生成')
            spec={'shotId':shot_id,'title':s['title'],'kind':kind,'prompt':prompt.strip(),
                  'duration':s['duration'],'ratio':'16:9','refs':refs,'source':source,'origin':origin,
                  'submittedPrompt':submitted_prompt(kind,prompt)}
            if profile == video_provider.PROFILE_SD25:
                spec.update(videoProfile=profile, videoInputMode='reference' if reference_video else 'first_frame')
            pictures={a['id'] for a in state['assets'] if a.get('image') and a['type'] not in ('video','剧本')}
            require(all(ref in pictures for ref in refs), '请连接有效的参考图')
            check_preview(payload.get('preview'), spec)
            candidates=db.execute("""SELECT * FROM jobs WHERE shot_id=? AND origin=? AND source=? AND kind=?
                                     AND status IN ('queued','submitting','running') ORDER BY created""",
                                  (shot_id,origin,source,kind))
            for candidate in candidates:
                previous=json.loads(candidate['spec'])
                previous.pop('id',None)
                previous.pop('videoParameters',None)
                if 'submittedPrompt' not in previous:
                    previous['submittedPrompt']=submitted_prompt(previous['kind'],previous['prompt'],previous['ratio'])
                if previous==spec:
                    db.execute('INSERT INTO job_requests VALUES(?,?)',(request_id,candidate['id']))
                    return self._job(candidate,indices)
            job_id=str(uuid.uuid4())
            spec['id']=job_id
            db.execute('INSERT INTO jobs(id,request_id,shot_id,kind,origin,source,status,spec,created) VALUES(?,?,?,?,?,?,?,?,?)',
                       (job_id,request_id,shot_id,kind,origin,source,'queued',dump(spec),time.time()))
            db.execute('INSERT INTO job_requests VALUES(?,?)',(request_id,job_id))
            return self._job(db.execute('SELECT * FROM jobs WHERE id=?',(job_id,)).fetchone(),indices)

    def pending(self):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM jobs WHERE status IN ('queued','running') ORDER BY created")]

    def recover_submissions(self):
        with self.connect(True) as db:
            db.execute("UPDATE jobs SET status='failed',error=? WHERE status='submitting'",
                       ('服务在提交过程中中断，上游是否接单未知。请先核对供应方任务记录。',))

    def transition(self, jid, previous, status, remote=None, error=None, video_parameters=None):
        with self.connect(True) as db:
            if video_parameters:
                db.execute("""UPDATE jobs SET spec=json_set(spec, '$.videoParameters', json(?))
                              WHERE id=? AND status=? AND kind='video'""", (dump(video_parameters),jid,previous))
            return bool(db.execute('UPDATE jobs SET status=?,remote=COALESCE(?,remote),error=? WHERE id=? AND status=?',
                              (status,remote,error,jid,previous)).rowcount)

    def media_path(self, asset_id, poster=False):
        with self.connect() as db:
            row=db.execute('SELECT file,poster FROM media WHERE asset_id=?',(asset_id,)).fetchone()
            if row:
                path=row['poster'] if poster else row['file']
                if not path:raise Problem('资产没有封面',404)
                return self.root/path
            _,state=self._read(db)
            asset=next((a for a in state['assets'] if a['id']==asset_id),None)
            if not asset:raise Problem('资产不存在',404)
            url=asset['image'] if poster else asset['url']
            if not url.startswith('/design-media/') or Path(url).name!=url[len('/design-media/'):]:
                raise Problem('资产文件不存在',404)
            return self.sample_dir/Path(url).name

    def preview_path(self, asset_id):
        with self.connect() as db:
            row = db.execute('SELECT file,poster FROM media WHERE asset_id=?', (asset_id,)).fetchone()
            if row:
                path = self.root / (row['poster'] or row['file'])
                if path.suffix.lower() in ('.png','.jpg','.jpeg','.webp') and path.is_file():
                    return path
                raise Problem('资产没有预览图', 404)
        return self.media_path(asset_id, poster=True)

    def install_import(self, asset, bundle, filename, poster):
        folder = bundle.parent.parent / asset['id']
        with self.connect(True) as db:
            revision, state = self._read(db)
            saved = next((a for a in state['assets'] if a['id'] == asset['id']), None)
            if saved:
                require(saved.get('importSignature') == asset['importSignature'], '该导入编号已用于其他文件')
                return {'id':asset['id'], 'revision':revision}
            require(not folder.is_symlink(), '导入目录已存在，请重新选择文件')
            if folder.exists():
                # A previous attempt may have installed the bundle before SQLite committed.
                meta = folder / 'meta.json'
                require(meta.is_file() and json.loads(meta.read_text()).get('importSignature') == asset['importSignature']
                        and (folder / filename).is_file() and (not poster or (folder / poster).is_file()),
                        '导入目录已存在，请重新选择文件')
            else:
                bundle.rename(folder)
            relative = folder.relative_to(self.root)
            db.execute('INSERT INTO media VALUES(?,?,?)', (asset['id'], str(relative / filename),
                       str(relative / poster) if poster else None))
            state['assets'].append(asset)
            self._write(db, state)
            return {'id':asset['id'], 'revision':revision + 1}

    def finish(self, jid, path, poster, metadata):
        """Register the installed file, its node, its edge and the completed job atomically."""
        with self.connect(True) as db:
            row=db.execute('SELECT * FROM jobs WHERE id=?',(jid,)).fetchone()
            if row['status']=='completed':return
            require(row['status']=='running','任务状态已改变')
            _,state=self._read(db)
            i=next(i for i,s in enumerate(state['shots']) if s['id']==row['shot_id'])
            s,g=state['shots'][i],state['graphs'][i]
            src=next(n for n in g['nodes'] if n['id']==row['source'])
            kind=row['kind'];version=1+sum(n['kind']==kind for n in g['nodes'])
            title=f"{s['title']} · {'关键帧' if kind=='image' else '视频'} V{version}"
            base='/api/media/'+jid
            image=base+'/poster' if poster else base
            spec=json.loads(row['spec'])
            asset={'id':jid,'type':kind,'title':title,'url':base,'image':image,'shotId':s['id'],'shotIndex':i,
                   'desc':spec['prompt'],'generationInputs':generation_inputs(spec),
                   'tags':['生成结果',s['id']],'model':metadata.get('model',''),
                   'jobId':jid}
            if kind == 'video':
                asset['videoParameters'] = {**spec.get('videoParameters', {}), 'taskId': row['remote']}
            for k in ('duration','fps','width','height'):
                if k in metadata:asset[k]=metadata[k]
            nodeid='result-'+jid
            col=src['x']+src['w']+105
            y=src['y']
            while any(n['x']<col+224 and n['x']+n['w']+12>col and n['y']<y+170 and n['y']+170>y for n in g['nodes']):
                y+=182
            node={'id':nodeid,'ref':jid,'kind':kind,'version':'V'+str(version),'title':title,'image':image,'x':col,'y':y,'w':212}
            state['assets'].append(asset);g['nodes'].append(node);g['edges'].append({'from':row['source'],'to':nodeid})
            db.execute('INSERT INTO media VALUES(?,?,?)',(jid,str(path.relative_to(self.root)),str(poster.relative_to(self.root)) if poster else None))
            db.execute("UPDATE jobs SET status='completed',result=?,error=NULL WHERE id=?",(nodeid,jid))
            self._write(db,state)
