"""Local remix drafts. A draft, a frozen plan and a paid run have distinct lifecycles."""
from copy import deepcopy
import json
import math
import os
import tempfile
import re
import threading
import time
import uuid
from urllib.parse import parse_qs, urlsplit

from . import remix_analysis, remix_cases
from .media import image_suffix, probe, thumbnail
from .remix_gallery import RemixGallery
from .remix_lessons import RemixLessons
from .remix_render import RemixRender
from .store import dump, numeric, Problem, require

ID = r'[0-9a-f]{32}'
FLOW = rf'(?:{ID}|case-p-[0-9a-f]{{20}})'
POLL = {'accepted','queued','processing','downloading','archiving'}
BUSY = {'analyzing','preparing','submitting','tracking'}
EDIT = {'ready','prepared','completed','failed'}


def token():
    return uuid.uuid4().hex


def field(d, key, limit=2000):
    value = d.get(key, '')
    require(isinstance(value,str) and len(value)<=limit and '\0' not in value, f'{key} 内容无效或超过 {limit} 字')
    return value


def write_stream(stream, size, dest, mb):
    if not 0 < size <= mb*1024*1024:
        raise Problem(f'文件为空或超过 {mb} MB',413)
    with dest.open('xb') as out:
        while size:
            chunk = stream.read(min(1024*1024,size))
            require(chunk,'文件传输中断')
            out.write(chunk)
            size -= len(chunk)


def safe_file(root, rel):
    f = root / rel
    require(f.is_relative_to(root) and f.resolve()==f and f.is_file(), '找不到这项素材')
    return f


def canonical_config(body, images):
    require(isinstance(body,dict), '缺少生成方案')
    config = {k:field(body,k,n) for k,n in [('title',120),('projectName',100),('projectId',30),
        ('resolution',10),('ratio',10),('music',1500),('voiceText',3000),('instructions',5000),('prompt',25000)]}
    require(not config['projectId'] or re.fullmatch('p-[0-9a-f]{20}',config['projectId']), '项目编号无效')
    for k in ('audio','voice','bgm'):
        require(type(body.get(k)) is bool, '请选择声音选项')
        config[k] = body[k]
    require(config['resolution'] in ('480p','720p') and config['ratio'] in
            ('16:9','9:16','4:3','3:4','1:1','21:9'), '画幅或分辨率无效')
    for k in ('start','duration'):
        require(numeric(body.get(k)) and 0<=body[k]<=180, '选段时间无效')
        config[k] = body[k]
    for k,limit in [('cast',12),('scenes',12),('timeline',300)]:
        rows = body.get(k)
        require(isinstance(rows,list) and len(rows)<=limit,'项目内容过多，请减少条目')
        config[k]=[]
        for row in rows:
            require(isinstance(row,dict),'请核对角色、场景和时间线')
            if k=='timeline':
                item={'text':field(row,'text')}
            else:
                item=dict(name=field(row,'name',150),look=field(row,'look'),image=field(row,'image',60))
                require(not item['image'] or item['image'] in images,'请从当前复刻中选择参考图')
                if k=='cast':
                    item['track']=field(row,'track')
            if k!='cast':
                for t in ('start','end'):
                    if t in row:
                        require(numeric(row[t]) and 0<=row[t]<=181,'时间线无效')
                        item[t]=row[t]
                require(k!='timeline' or 'start' in item,'缺少节拍起点')
            config[k].append(item)
    return config


class Remix:
    def __init__(self, ctx):
        self.ctx, self.root = ctx,ctx.root/'功能/data/remix'
        self.gallery = RemixGallery()
        self.lessons = RemixLessons(ctx.root)
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.threads = set()
        self.slots = threading.BoundedSemaphore(2)
        self.render = None

    def folder(self,key):
        require(re.fullmatch(ID,key),'请选择一个可编辑的复刻流程')
        base = self.root/key
        require(base.resolve()==base,'工作目录无效')
        return base

    def _read(self,key):
        if key.startswith('case-'):
            return remix_cases.archived(self.ctx.library,key)[0]
        path = self.folder(key)/'state.json'
        if not path.is_file() or path.is_symlink():
            raise Problem('找不到这条复刻流程',404)
        d=json.loads(path.read_text('utf-8'))
        require(d.get('id')==key,'复刻文件编号不匹配')
        return d

    def _write(self,d):
        d['updated'] = time.time()
        base = self.folder(d['id'])
        raw=dump(d).encode('utf-8')
        with tempfile.NamedTemporaryFile(dir=base,delete=False) as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(f.name,base/'state.json')
        return d

    def _patch(self,key,**values):
        with self.lock:
            d = self._read(key)
            d.update(values)
            return self._write(d)

    def _spawn(self,action,*args):
        def work():
            try:
                action(*args)
            finally:
                with self.lock:
                    self.threads.discard(threading.current_thread())
        with self.lock:
            t=threading.Thread(target=work,daemon=True,name='remix-'+args[0][:8])
            self.threads.add(t)
            t.start()

    def start(self,port):
        self.render = RemixRender(self.ctx.root,port)
        # On restart never repeat a submission. Only inspect an existing receipt.
        for row in self.listing()['drafts']:
            key,state=row['id'],row['state']
            if state in ('submitting','tracking'):
                self._spawn(self._track,key,False)
            elif state in ('preparing','analyzing'):
                self._patch(key,state='ready' if state=='preparing' else 'needsSource',
                            message='上次本地处理被中断，请重新准备。')

    def close(self):
        self.stop.set()
        for t in list(self.threads):
            t.join(timeout=1)

    def listing(self):
        drafts=[]
        for p in self.root.glob('*/state.json'):
            if not re.fullmatch(ID,p.parent.name):
                continue
            try:
                d=self._read(p.parent.name)
                drafts.append({k:d[k] for k in ('id','title','state','updated','message')} |
                              {'duration':d.get('config',{}).get('duration'), 'runs':sum(
                                  'videoId' in r.get('receipt',{}) for r in d.get('runs',[]))})
            except (OSError,ValueError,KeyError):
                continue
        return {'drafts':sorted(drafts,key=lambda x:-x['updated']),'cases':remix_cases.cases(self.ctx.library)}

    def media(self,key,asset):
        if key.startswith('case-'):
            _,files=remix_cases.archived(self.ctx.library,key)
            if asset in files:
                return files[asset]
        else:
            d=self._read(key)
            if asset in d['files']:
                return safe_file(self.folder(key),d['files'][asset])
        raise Problem('素材不存在',404)

    def create(self, link='', upload=None, title=''):
        require(upload or (isinstance(link,str) and 0<len(link.strip())<=4096),'请粘贴一个作品链接或上传视频')
        key=token()
        base=self.folder(key)
        base.mkdir(mode=0o700,parents=True)
        if upload:
            try:
                write_stream(*upload,base/'source.mp4',512)
            except Exception:
                (base/'source.mp4').unlink(missing_ok=True)
                base.rmdir()
                raise
        d=dict(id=key,title=title.strip()[:60] or '复刻 · '+time.strftime('%m月%d日 %H时%M分'),
               revision=1,state='analyzing',message='正在核对原片',files={},images=[],runs=[],link='')
        self._write(d)
        self._spawn(self._analyze,key,link)
        return d

    def attach(self,key,upload):
        base=self.folder(key)
        tmp=base/(token()+'.mp4')
        try:
            require(self._read(key)['state']=='needsSource','请为未取得原片的流程补传文件')
            write_stream(*upload,tmp,512)
            with self.lock:
                d=self._read(key)
                require(d['state']=='needsSource','当前流程已经补传原片')
                tmp.replace(base/'source.mp4')
                d=self._patch(key,state='analyzing',link=d.get('pendingLink',''),message='已补传，正在分析')
                self._spawn(self._analyze,key,'')
                return d
        finally:
            tmp.unlink(missing_ok=True)

    def _analyze(self,key,link):
        def progress(msg):
            self._patch(key,message=msg)
        base=self.folder(key)
        src=base/'source.mp4'
        out=base/token()
        try:
            with self.slots:
                if link:
                    self._patch(key,pendingLink=remix_analysis.canonical_link(link))
                    info=remix_analysis.import_link(link,self.ctx.root,src)
                    # Persist only canonical, unsigned work URLs.
                    if re.fullmatch(r'https://www.douyin.com/video/\d+',info.get('url','')):
                        self._patch(key,link=info['url'])
                out.mkdir()
                a=remix_analysis.analyze(src,out,workspace=self.ctx.root,progress=progress)
                try:
                    known=remix_analysis.copy_spec_assets(a['sha256'],self.ctx.root,out)
                except (ValueError,OSError,KeyError):
                    known={}
                    a.setdefault('notes',[]).append('旧版参考图未能完整读取，请为本版重新选图。')
                files,images={},[]
                def register(filename,ref=None):
                    path=safe_file(out,filename)
                    if not ref:
                        require(path.suffix.lower() in ('.jpg','.jpeg','.png','.webp'),'参考帧无效')
                        ref='i'+str(len(images)+1)
                        images.append(ref)
                    files[ref]=str(path.relative_to(base))
                    return ref
                register(a.pop('preview','preview.mp4'),'preview')
                for i,c in enumerate(a['cast']):
                    old=known.get('cast',[])
                    c['image']=register(old[i]) if i<len(old) and old[i] else ''
                for row in a['scenes']+a['timeline']:
                    if row.get('frame'):
                        row['frame']=register(row['frame'])
                for sc in a['scenes']:
                    sc['image']=sc.get('frame','')
                if known.get('scene') and a['scenes']:
                    a['scenes'][0]['image']=register(known['scene'])
                draft=self._read(key)
                title=draft['title']
                previous=None
                if known and draft['link']:
                    for case in remix_cases.cases(self.ctx.library):
                        entry=self._read(case['id'])
                        if entry['link']==draft['link']:
                            previous=entry
                            title=entry['title']+' · 新版'
                            break
                ratio=min(['16:9','9:16','4:3','3:4','1:1','21:9'],key=lambda r:abs(math.log(
                     a['width']/a['height']/(int(r.split(':')[0])/int(r.split(':')[1])))))
                c=dict(title=title, projectName=title,projectId='',start=0,
                       duration=min(45,max(2,math.ceil(round(a['duration'],3)))),ratio=ratio,
                       resolution='480p', audio=True,voice=a['audio'].get('speech')=='yes',
                       bgm=a['audio'].get('music')=='yes',cast=a['cast'],scenes=a['scenes'],
                       timeline=a['timeline'])
                if previous:
                    pc=previous['config']
                    c.update(projectName=pc['projectName'],projectId=pc['projectId'],ratio=pc['ratio'],
                             resolution=pc['resolution'],audio=pc['audio'])
                    if pc.get('voice') is not None:
                        c.update(voice=pc['voice'],bgm=pc['bgm'],music=pc['music'])
                    a['notes'].append('默认归档到同一项目并保留旧版，可在生成参数页改选。')
                self._patch(key,state='ready',message='原片分析完成，请核对建议',title=title,
                            files=files,images=images,analysis=a,config=canonical_config(c,images))
        except Exception as exc:
            self._patch(key,state='needsSource',message=self.reason(exc,'无法分析视频，请补传 MP4 或 MOV。'))

    @staticmethod
    def reason(exc,default):
        if isinstance(exc,ValueError) and not re.search(r'://|/Users/|Bearer |sk-',str(exc)):
            return str(exc)[:300] or default
        return default

    def image(self,key,upload=None,gallery=None):
        base=self.folder(key)
        require(self._read(key)['state'] in EDIT,'当前不可更换素材')
        ref=token()
        tmp=base/ref
        try:
            if gallery:
                src=self.gallery.path(gallery)
                with src.open('rb') as stream:
                    write_stream(stream,src.stat().st_size,tmp,20)
            else:
                write_stream(*upload,tmp,20)
            with tmp.open('rb') as stream:
                suffix=image_suffix(stream.read(32))
            probe(tmp,'image')
            file=tmp.with_suffix(suffix)
            tmp.rename(file)
        finally:
            tmp.unlink(missing_ok=True)
        with self.lock:
            d=self._read(key)
            if d['state'] not in EDIT:
                file.unlink(missing_ok=True)
                raise Problem('本版已锁定，请重新选择图片',409)
            d['files'][ref]=file.name
            d['images'].append(ref)
            if gallery:
                d.setdefault('gallery',{})[ref]=gallery
            self._write(d)
            return {'image':ref}

    def _config(self,d):
        config=deepcopy(d['config'])
        key=d['id']
        config.update(sourceSha256=d['analysis']['sha256'],source=str(safe_file(self.folder(key),'source.mp4')),link=d['link'])
        for slot in config['cast']+config['scenes']:
            if slot['image']:
                slot['image']=str(self.media(key,slot['image']))
        return config

    def _current(self,key,body):
        self.folder(key)
        d=self._read(key)
        if type(body.get('revision')) is not int or d['revision']!=body.get('revision'):
            raise Problem('另一个窗口已修改方案，请重新打开以免覆盖。',409)
        return d

    def edit(self,key,body):
        with self.lock:
            d=self._current(key,body)
            require(d['state'] in EDIT,'本轮已锁定，请等任务完成')
            config=canonical_config(body.get('config'),d['images'])
            if config!=d['config']:
                d.update(config=config,title=config['title'] or '未命名复刻',revision=d['revision']+1,
                         state='ready',error=False,message='方案已保存')
                self._write(d)
            return d

    def prepare(self,key,body):
        with self.lock:
            d=self._current(key,body)
            require(d['state'] in ('ready','failed'),'请先编辑并保存新版方案')
            for sc in d['config']['scenes']:
                require(sc.get('start',0)<sc.get('end',d['analysis']['duration']), '场景终点应晚于起点')
            require(d['config']['title'].strip() and d['config']['projectName'].strip(),'请填写片名和归档项目')
            (self.folder(key)/'runs').mkdir(exist_ok=True)
            d=self._patch(key,state='preparing',error=False,message='正在本机压制无声参考片，核对文件与提交参数')
            self._spawn(self._prepare,key)
            return d

    def _prepare(self,key):
        d=self._read(key)
        rid=token()
        run=self.folder(key)/'runs'/rid
        try:
            with self.slots:
                frozen=self.render.prepare(run,self._config(d))
            reference=safe_file(run,'reference.mp4')
            d['files'][rid]=str(reference.relative_to(self.folder(key)))
            d['runs'].append(dict(id=rid,config=d['config'],revision=d['revision'],preview=frozen,status='prepared'))
            self._patch(key,state='prepared',files=d['files'],runs=d['runs'],message='本地准备完成，尚未上传')
        except Exception as exc:
            self._patch(key,state='ready',message=self.reason(exc,'本地准备失败，请检查方案和素材。'),error=True)

    def submit(self,key,body):
        with self.lock:
            d=self._current(key,body)
            require(d['state']=='prepared' and body.get('confirmed') is True,'本次上传和计费须明确确认')
            r=d['runs'][-1]
            require(r['revision']==d['revision'] and body.get('planSha256')==r['preview']['planSha256']
                    and body.get('runId')==r['id'],'方案已变更，请重新核对')
            d=self._patch(key,state='submitting',message='正在上传本版参考素材并提交一单')
            self._spawn(self._track,key,True)
            return d

    def resume(self,key,body):
        with self.lock:
            d=self._current(key,body)
            require(d['state']=='interrupted','当前无待核对订单')
            d=self._patch(key,state='tracking',message='核对已有回执，不会重新下单')
            self._spawn(self._track,key,False)
            return d

    def _track(self,key,submit):
        d=self._read(key)
        r=d['runs'][-1]
        run=self.folder(key)/'runs'/r['id']
        try:
            if submit:
                resp=self.render.submit(run,r['preview']['planSha256'])
            else:
                resp=self.render.status(run)
            while resp['status'] in POLL:
                r.update(status=resp['status'],receipt=resp)
                self._patch(key,state='tracking',message='正在查询生成任务或归档',runs=d['runs'])
                if self.stop.wait(10):
                    return
                resp=self.render.poll(run,wait=0)
            msg=resp.get('warning') or ''
        except Exception as exc:
            msg=self.reason(exc,'查询中断，请核对已有回执。')
            try:
                resp=self.render.status(run)
            except Exception:
                resp={'status':'unknown'}
        status=resp.get('status')
        r.update(status=status,receipt=resp)
        if status=='completed' and resp.get('videoId'):
            state,msg='completed','已归档到项目，请审片'
        elif status=='failed':
            state='failed'
            msg=msg or '平台报告任务失败，请检查本版配置'
        elif status=='prepared':
            state='prepared'
            msg=msg or '没有提交记录，请再次核对'
        else:
            state='interrupted'
            msg=msg or '待核单，请检查原任务。续查只读取回执。'
        if state=='completed':
            d['config']['projectId']=resp['projectId']
        self._patch(key,state=state,message=msg,runs=d['runs'],config=d['config'])

    def results(self,key):
        d=self._read(key)
        videos=[]
        for run in d['runs']:
            receipt=run.get('receipt',{})
            pid,vid=receipt.get('projectId'),receipt.get('videoId')
            if not (pid and vid):
                continue
            from .video_prompts import read_record, review_points
            root=self.ctx.library.root_for(pid)
            index=self.ctx.library.index(pid,root)
            items=index['content']['videos']
            ids=set(run.get('versions',[vid]))
            records={v['id']:read_record(root,v,index['video_inputs'][v['id']],{}) for v in items}
            while True:
                children={i for i,r in records.items() if any(s.get('projectId',pid)==pid and
                          s.get('videoId') in ids for s in r.get('sources',[]))}
                if not children-ids:
                    break
                ids.update(children)
            for v in items:
                if v['id'] in ids:
                    videos.append({**v,'projectId':pid,'runId':run['id'],'reviewPoints':review_points(root,v),
                                   'direct':v['id']==vid,'sources':records[v['id']].get('sources',[])})
        return {'videos':videos}

    def learn(self,key,body):
        item=next((v for v in self.results(key)['videos'] if v['id']==body.get('videoId')
                  and v['projectId']==body.get('projectId')),None)
        require(item,'请选择本流程中已归档的结果')
        sec=body.get('second')
        require(numeric(sec) and 0<=sec<item['duration'],'时间点须在结果片内')
        evidence=dict(flowId=key,projectId=item['projectId'],videoId=item['id'],title=item['title'],
                      second=sec,duration=item['duration'])
        return self.lessons.save({k:body.get(k) for k in (
            'title','observation','method','scope','limit','kind','approved')},evidence)

    def dispatch(self,h,path):
        get=h.command in ('GET','HEAD')
        post=h.command=='POST'
        args={k:v[0] for k,v in parse_qs(urlsplit(h.path).query).items()}
        def upload():
            if h.headers.get_content_type()!='application/octet-stream':
                raise Problem('请使用文件上传',415)
            return h.rfile,int(h.headers.get('Content-Length',0))
        def send(f,thumb):
            if thumb:
                require(f.suffix.lower() in ('.jpg','.jpeg','.png','.webp'),'只支持图片缩略图')
                f=thumbnail(f,self.ctx.root/'功能/data/thumbnails')
            return h.serve_file(f)
        if get:
            if path=='/api/remix':
                return h.answer(self.listing())
            if path=='/api/remix/gallery':
                return h.answer(self.gallery.list(args.get('q',''),args.get('offset',0),args.get('limit',24)))
            if m:=re.fullmatch('/api/remix/gallery/([A-Za-z0-9_-]{1,128})(/thumb)?',path):
                return send(self.gallery.path(m[1]),m[2])
            if path=='/api/remix/lessons':
                return h.answer(self.lessons.listing())
            if m:=re.fullmatch(rf'/api/remix/lessons/({ID})/download',path):
                return h.serve_file(self.lessons.download(m[1]),download='remix-'+m[1]+'.zip')
            if m:=re.fullmatch(rf'/api/remix/({FLOW})/media/([a-z0-9]{{1,40}})(/thumb)?',path):
                return send(self.media(m[1],m[2]),m[3])
            if m:=re.fullmatch(rf'/api/remix/({FLOW})(?:/(preview|results))?',path):
                key=m[1]
                if m[2]=='results':
                    return h.answer(self.results(key))
                d=self._read(key)
                if m[2]=='preview':
                    if d.get('archived') or d['state'] in ('prepared','completed'):
                        return h.answer(d['runs'][-1]['preview'])
                    require('config' in d,'请先完成原片分析')
                    return h.answer(self.render.preview(self._config(d)))
                return h.answer({k:v for k,v in d.items() if k!='files'})
        if post and path=='/api/remix':
            body=h.body()
            return h.answer(self.create(field(body,'link',4096),title=field(body,'title',60)),202)
        if post and path=='/api/remix/upload':
            return h.answer(self.create(upload=upload(),title=args.get('title','')),202)
        if m:=re.fullmatch(rf'/api/remix/({FLOW})/(images|gallery|source|config|prepare|submit|resume|lessons)',path):
            key,action=m.groups()
            if post and action=='lessons':
                return h.answer(self.learn(key,h.body()),201)
            self.folder(key)
            if post and action=='images':
                return h.answer(self.image(key,upload=upload()),201)
            if post and action=='gallery':
                aid=field(h.body(),'id',128)
                require(aid,'请选择创作工作台的三视图')
                return h.answer(self.image(key,gallery=aid),201)
            if post and action=='source':
                self.attach(key,upload())
                return h.answer({'id':key},202)
            if h.command=='PUT' and action=='config':
                d=self.edit(key,h.body())
                return h.answer({k:d[k] for k in ('revision','state','title','message')})
            if post and action in ('prepare','submit','resume'):
                d=getattr(self,action)(key,h.body())
                return h.answer({'state':d['state'],'message':d['message']},202)
        raise Problem('找不到复刻请求',404)
