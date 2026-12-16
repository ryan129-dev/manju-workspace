"""Read the existing Moonstage V1 runs without migrating or rewriting the projects."""
import hashlib
import json
import re
from .store import require

BAMBOO = 'p-966503bc989a42c2999a'


def read(path):
    require(path.resolve() == path and path.stat().st_size < 2_000_000, '无法核实复刻档案')
    return json.loads(path.read_text('utf-8'))


def archived(library, key):
    pid = key.removeprefix('case-')
    require(re.fullmatch(r'p-[a-f0-9]{20}', pid), '作品编号无效')
    project = library.root_for(pid)
    run = project / '制作/复刻运行/V1/run'
    archive = read(run / 'archive.json')
    receipt = read(run / 'receipt.json')
    plan = read(run / 'plan.json')
    spec = read(run.parent / 'spec.json')
    require(hashlib.sha256((run/'plan.json').read_bytes()).hexdigest() == archive['planSha256'],
            '提交参数与原回执不一致')
    ids, src, payload = archive['requestIds'], plan['source'], plan['payload']
    require(archive['projectId'] == pid and archive['planSha256'] == receipt['planSha256']
            and src['sha256'] == spec['sourceSha256'] and receipt['status'] == 'completed'
            and receipt['requestId'] == plan['requestId'], '原片和生成回执不对应')
    require(re.fullmatch(r'https://www.douyin.com/video/\d+', spec['link']), '需要规范的抖音作品链接')
    for name in ('raw', 'master', 'compare'):
        require(re.fullmatch('[0-9a-f-]{36}', ids[name]), '缺少已入库的版本')
    monitor = run.parent / 'check/monitor.mp4'
    files = {'reference':run / 'reference.mp4'}
    files['preview'] = monitor if monitor.is_file() else files['reference']
    images, refs = [], []
    for n, im in enumerate(plan['images'], 1):
        require(re.fullmatch(r'inputs/\d+\.(png|jpg|jpeg|webp)', im['path']), '参考图路径无效')
        files[f'i{n}'] = run / im['path']
        images.append(f'i{n}')
        refs.append(dict(kind=im['kind'], title=im['title'], tag=f'@图{n}', ready=True, path=im['path']))
    refs.append(dict(kind='视频', title='无声参考', tag='@视频1', ready=True, path='reference.mp4'))
    require(all(p.resolve() == p and p.is_file() for p in files.values()), '缺少参考素材')
    # Only expose local placeholders, never temporary upload URLs or remote receipts.
    safe = {k:payload[k] for k in ('model','provider','duration','resolution','aspect_ratio','generate_audio','prompt')}
    safe['input_references'] = [{'type':kind,kind:{'url':r['path']}} for r in refs
                                for kind in ['video_url' if r['kind']=='视频' else 'image_url']]
    require(safe['input_references'] == payload['input_references'] and safe['model']=='happywan'
            and safe['provider']=={'provider_id':'ali'}, '本版参考顺序或模型与档案不符')
    usage = {k:v for k,v in receipt.get('usage',{}).items()
             if k in ('billable_duration','input_duration','output_duration','cost','currency')}
    preview = dict(payload=safe, prompt=safe['prompt'], refs=refs, errors=[], warnings=[],
                   frames=plan['reference']['frames'], referenceBytes=plan['reference']['bytes'],
                   tailAdjustment=src['tailAdjustment'], planSha256=archive['planSha256'],
                   billableSeconds=usage.get('billable_duration'))
    cast = [dict(c, image=images[i]) for i,c in enumerate(spec['cast'])]
    scenes = [dict(spec['scene'],image=images[-1])]
    bamboo = pid == BAMBOO
    config = dict(title=plan['title'], projectName=project.name, projectId=pid,
                  duration=safe['duration'], resolution=safe['resolution'], start=src['start'],
                  ratio=safe['aspect_ratio'], audio=safe['generate_audio'], voice=False if bamboo else None,
                  bgm=True if bamboo else None, cast=cast, scenes=scenes, timeline=spec['timeline'],
                  music='原创低鼓与弦乐，结尾收向竹风' if bamboo else '', voiceText='',
                  instructions=spec.get('changes',''),prompt=safe['prompt'])
    analysis = dict(sourceAudioAvailable=monitor.is_file(),duration=src['duration'],width=src['width'],height=src['height'],
                    hasAudio=src['audio'],method='已归档的人工拆解', notes=['原片试听版保留声音，提交的参考片已去声。'
                    if monitor.is_file() else '此处播放实际提交的无声参考片，原声请在来源页核对。'],
                    audio=dict(voiceAdvice='本版无对白，保留竹风、雷声和动作音效。' if bamboo else '参见本版实际提示词。',
                               bgmAdvice=config['music']), tips=[])
    record = dict(id='v1', status='completed', preview=preview, receipt=dict(projectId=pid,
                  videoId=ids['raw'],usage=usage,status='completed'),versions=[ids[k] for k in ('master','raw','compare')])
    return dict(id=key, archived=True, title=project.name, state='completed', message='历史复刻 · 保留原始参数',
                link=spec['link'],config=config,analysis=analysis,images=images,runs=[record],
                cover=f"/api/projects/{pid}/media/{ids['master']}/poster"),files


def cases(library):
    result = []
    for pid, project in library.roots().items():
        if not (project/'制作/复刻运行/V1/run/archive.json').is_file():
            continue
        try:
            flow,_ = archived(library,'case-'+pid)
            c = flow['config']
            result.append(dict(id=flow['id'],title=flow['title'],cover=flow['cover'],cast=len(c['cast']),
                               scenes=len(c['scenes']),beats=len(c['timeline']),duration=c['duration']))
        except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError):
            continue
    return sorted(result,key=lambda item:item['id']!='case-'+BAMBOO)
