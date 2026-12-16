"""Local, opt-in tools for a single shot or for an entire film."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

from server import frame_enhancement as flow
from server.store import require
from server.video_quality import check_video


def sha(path):
    with path.open('rb') as f:
        digest = hashlib.sha256()
        for buf in iter(lambda: f.read(1024*1024), b''):
            digest.update(buf)
        return digest.hexdigest()


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False)


def stages(command, recipe):
    items = recipe.get('steps') if command=='run' else [{'tool':command, 'options':recipe}]
    require(isinstance(items,list) and items, '需要至少一个制作步骤')
    if command=='run':
        require(set(recipe)=={'steps'}, '组合配置的顶层只接受 steps')
    for item in items:
        require(isinstance(item,dict) and set(item)<= {'tool','options'}
                and item.get('tool') in ('edit','enhance','upscale','mix')
                and isinstance(item.get('options',{}),dict), '制作步骤需要 tool 和可选的 options')
    return items


def produce(command, original, destination, recipe):
    items = stages(command, recipe)
    require(destination.suffix.lower()=='.mp4', '成片需要使用 MP4 扩展名')
    receipt = destination.with_suffix('.制作记录.json')
    for f in (destination,receipt):
        require(not f.exists() and not f.is_symlink(), '文件已存在，请使用新的版本名称 '+str(f))
    destination.parent.mkdir(exist_ok=True,parents=True)
    run = dict(source=original.name,sourceSha256=sha(original),recipe=recipe,command=command,steps=[])
    with tempfile.TemporaryDirectory(prefix='.tools-',dir=destination.parent) as tmp:
        path = original
        for n,item in enumerate(items,1):
            directory=Path(tmp)/str(n)
            directory.mkdir()
            target=directory/'video.mp4'
            kind=item['tool']
            opts=item.get('options',{})
            print(f'[{n}/{len(items)}] {kind}',file=sys.stderr)
            if kind in ('enhance','upscale'):
                last = -1
                def update(percent, msg):
                    nonlocal last
                    if last != percent:
                        print(f'{msg} {percent}%',file=sys.stderr,flush=True)
                        last=percent
                if kind=='upscale':
                    from server import super_resolution
                    require(set(opts) <= {'fps60'},'超分仅接受 fps60 布尔开关')
                    _, stats = super_resolution.enhance(path,directory,update,**opts)
                else:
                    _, stats = flow.enhance(path,directory,update,opts)
            elif kind=='edit':
                from server.visual_edit import edit
                stats=edit(path,target,opts)
            else:
                from server.sound_mix import mix
                stats=mix(path,target,opts)
            run['steps'].append({'tool':kind,'metrics':{k:v for k,v in stats.items() if k!='output'}})
            path=target
        verify_audio = all(item['tool'] in ('enhance','upscale') for item in items)
        run['quality']=check_video(path,original if verify_audio else None)
        require(run['quality'].get('sameAudio',True), '成片音轨与原片不符，请检查音频')
        run.update(output=destination.name,videoSha256=sha(path))
        tmpfile=Path(tmp)/'report.json'
        tmpfile.write_text(encode(run),encoding='utf-8')
        os.link(tmpfile,receipt)
        try:
            os.link(path,destination)
        except BaseException:
            if receipt.exists() and receipt.samefile(tmpfile):
                receipt.unlink()
            raise
    return {'output':str(destination),'receipt':str(receipt),'quality':run['quality']}


def main():
    parser=argparse.ArgumentParser(description='漫剧创作台 · 本地视频工具箱')
    commands=parser.add_subparsers(dest='tool',required=True)
    for kind,help_text in [('analyze','分析镜头、黑场、重复帧与补帧计划'),('enhance','分段光流与可选短曝光'),
                           ('upscale','系统超分适配 1080p，默认保留原帧率'),
                           ('edit','片段重排、变速和冲击特效'),('mix','混合原声、对白、音乐和音效'),
                           ('run','按配置顺序组合制作工具'),('check','校验成片及音轨')]:
        cmd=commands.add_parser(kind,help=help_text,description=help_text)
        cmd.add_argument('input',type=Path,help='本地 MP4')
        if kind=='check':
            cmd.add_argument('--compare-audio',type=Path,help='对照原片的音频流')
        else:
            cmd.add_argument('--recipe',type=Path,required=kind in ('run','edit','mix'),help='JSON 参数文件')
            if kind!='analyze':
                cmd.add_argument('output',type=Path,help='未使用过的成片路径')
    args=parser.parse_args()
    if args.tool=='check':
        return check_video(args.input,args.compare_audio)
    recipe=json.loads(args.recipe.read_text(encoding='utf-8')) if args.recipe else {}
    require(isinstance(recipe, dict), '配置文件需要 JSON 对象')
    if args.tool=='analyze':
        _,metrics,_=flow.sampling_plan(args.input,recipe,lambda *_: None)
        return metrics
    return produce(args.tool,args.input,args.output,recipe)


if __name__=='__main__':
    try:
        print(encode(main()))
    except (ValueError,RuntimeError,OSError,OverflowError) as exc:
        sys.exit(f'未完成 · {exc}')
