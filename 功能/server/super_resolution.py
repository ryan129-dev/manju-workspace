"""Local VideoToolbox super-resolution. Uncompressed pipes and one final H.264 encode."""
from contextlib import ExitStack
from fractions import Fraction
from pathlib import Path
import logging
import math
import os
import platform
import shutil
import subprocess as sp
import tempfile
import threading
import time

from . import frame_enhancement as flow
from .media import _input, make_poster, probe
from .store import Problem, require
from .video_quality import audio_hashes


_lock = threading.Lock()
_folder = None
_failure = None


def engine():
    global _folder, _failure
    with _lock:
        if _failure:
            raise Problem(_failure, 503)
        if _folder is None:
            if platform.system() != 'Darwin' or not shutil.which('xcrun') or int(platform.mac_ver()[0].split('.')[0]) < 26:
                raise Problem('本机超分需要 macOS 26 或更新系统和 Xcode 命令行工具', 503)
            directory = tempfile.TemporaryDirectory(prefix='manju-sr-')
            binary = Path(directory.name)/'vt_sr'
            src = Path(__file__).parent/'native/vt_super_resolution.mm'
            args = ['xcrun','clang++','-O3','-std=c++17','-fobjc-arc','-mmacosx-version-min=26.0',src,'-o',binary]
            for lib in ['Foundation','Metal','VideoToolbox','CoreMedia','CoreVideo']:
                args.extend(['-framework',lib])
            msg = '无法编译本地超分工具，请检查 Xcode 和 macOS SDK'
            try:
                sp.run(args, check=True, capture_output=True, timeout=90)
                msg = '系统超分自检失败，请检查系统版本和 Metal 权限'
                sp.run([binary,'--check'],check=True,capture_output=True,timeout=60)
            except (OSError, sp.SubprocessError) as exc:
                directory.cleanup()
                _failure = msg
                logging.warning('超分自检 %s', str(getattr(exc,'stderr',b''))[-200:])
                raise Problem(msg,503) from None
            _folder = directory
        return Path(_folder.name)/'vt_sr'


def output_size(width, height):
    require(all(type(x) is int and x > 0 for x in (width,height)), '无法确定原片尺寸')
    ratio = min(1920/max(width,height),1080/min(width,height))
    require(ratio>1, '原片已达到或超过全高清适配范围')
    return tuple(2 * math.floor(x*ratio/2 + 0.5) for x in (width,height))


def _scale(binary, w, h):
    # 1.5x requires multiples of four for even-sized NV12 output. Prefer
    # unpadded input; only extend the right/bottom edges if strictly needed.
    for width,height in dict.fromkeys([(w,h), ((w+3)//4*4,(h+3)//4*4)]):
        if width%2 or height%2:
            continue
        try:
            result = sp.run([binary,'--factor',str(width),str(height)],capture_output=True,timeout=10)
        except (OSError,sp.SubprocessError) as e:
            raise Problem('无法核对本机超分倍率') from e
        if not result.returncode and result.stdout.strip() in (b'2.0',b'1.5'):
            return width,height,float(result.stdout.strip())
    raise Problem(f'本机超分暂不支持 {w} × {h}，未进行普通放大')


def _clock(times, duration, tmp):
    """Keep the original display clock, including irregular gaps and the last exposure."""
    rate = Fraction(len(times)/duration).limit_denominator(1001000)
    for known in (24,25,30,48,50,60,Fraction(24000,1001),Fraction(30000,1001),Fraction(60000,1001)):
        if abs(len(times)/known-duration) < 1.1e-6:
            rate = Fraction(known)
            break
    if all(abs(i/float(rate)-t)<2e-6 for i,t in enumerate(times)):
        return str(rate), '', []
    # Input rawvideo PTS is the frame index. fsync restores measured PTS.
    # With no reordered B frames, the last packet can retain its exact duration.
    mapping = tmp/'timeline.txt'
    mapping.write_text(''.join(f'{i} {round(t*1000000)} 1/1000000\n' for i,t in enumerate(times)),encoding='ascii')
    tail = max(1,round((duration-times[-1])*1000000))
    bsf = f'setts=duration=if(eq(N\\,{len(times)-1})\\,{tail}\\,DURATION)'
    return str(rate), f',fsync=file={mapping}', ['-enc_time_base:v','1:1000000','-bf','0','-bsf:v',bsf]


def _pipe(commands, progress_index, count, update, label):
    with ExitStack() as stack:
        log = stack.enter_context(tempfile.TemporaryFile())
        processes = []
        for i,command in enumerate(commands):
            upstream = processes[-1].stdout if i else sp.DEVNULL
            proc = stack.enter_context(flow.process(command,stdin=upstream,
                stdout=sp.PIPE if i < len(commands)-1 else sp.DEVNULL,
                stderr=log if i==progress_index else sp.DEVNULL))
            if i:
                upstream.close()
            processes.append(proc)
        offset, done, changed = 0,0,time.monotonic()
        while True:
            for line in os.pread(log.fileno(),65536,offset).splitlines(keepends=True):
                if not line.endswith(b'\n'):
                    break
                offset+=len(line)
                if line.startswith(b'progress '):
                    done=int(line.split()[1])
                    changed=time.monotonic()
            update(16+min(76,76*done//count),label)
            codes = [p.poll() for p in processes]
            if any(code for code in codes):
                logging.warning('本机超分管线 %s %s',codes,os.pread(log.fileno(),512,max(0,offset-512))[-250:])
                raise Problem('本机超分渲染失败，请检查素材、设备与磁盘空间')
            if None not in codes:
                return
            require(time.monotonic()-changed < 180,'超分处理长时间没有进展')
            time.sleep(.2)


def enhance(original, bundle, update, *, fps60=False):
    require(type(fps60) is bool, '超分补帧开关必须为布尔值')
    update(1,'核对原片与超分能力')
    source,_ = _input(original,'video')
    times,end,(w,h),sar,delay = flow.inspect_video(source,update)
    ow,oh = output_size(w,h)
    require(not fps60 or len(times)/end < 59.9, '原片已达到 60 帧，请仅选择超分')
    binary = engine()
    iw,ih,scale = _scale(binary,w,h)
    sw,sh = int(iw*scale),int(ih*scale)
    output = bundle/'video.mp4'
    require(not output.exists() and not output.is_symlink(),'超分输出文件已存在')
    ff = ['ffmpeg','-hide_banner','-nostdin','-n','-v','error','-xerror']
    decode = [*ff,*source,'-map','0:V:0','-an','-fps_mode','passthrough']
    pad = [] if (w,h)==(iw,ih) else [f'pad={iw}:{ih}:0:0',f'fillborders=right={iw-w}:bottom={ih-h}:mode=smear']
    nv12 = [*pad,'scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int','format=nv12']
    packed = ['-vf',','.join(nv12),'-f','rawvideo','pipe:1']
    metrics = dict(sourceFrames=len(times),outputFrames=len(times),targetFps=len(times)/end,
                   insertedFrames=0,size=[w,h],duration=end)
    audio = audio_hashes(source)
    track_tags = [arg for i in range(len(audio)) for arg in (f'-map_metadata:s:a:{i}',f'1:s:a:{i}')]
    with tempfile.TemporaryDirectory(prefix='manju-scale-') as d:
        tmp = Path(d)
        if fps60:
            phases,metrics,_ = flow.sampling_plan(original,{},update)
            table = tmp/'frames.txt'
            table.write_text(''.join(f'{row[0]:.9f}\n' for row in phases),encoding='ascii')
            commands = [
                [*decode,'-pix_fmt','rgb24','-f','rawvideo','pipe:1'],
                [flow.engine(),str(w),str(h),str(table)],
                [*ff,'-f','rawvideo','-s',f'{w}x{h}','-pix_fmt','rgb24','-framerate','60','-i','pipe:0',*packed],
            ]
            rate,fixup,clock = '60','',[]
        else:
            commands = [[*decode,*packed]]
            rate,fixup,clock = _clock(times,end,tmp)
        commands.append([binary,str(iw),str(ih)])
        trim = '' if (w,h)==(iw,ih) else f'crop={int(w*scale)}:{int(h*scale)}:0:0:exact=1,'
        vf = f'{trim}scale={ow}:{oh}:flags=lanczos+accurate_rnd,format=yuv420p,setsar={sar.numerator}/{sar.denominator}'+fixup
        commands.append([*ff,'-f','rawvideo','-s',f'{sw}x{sh}','-pix_fmt','nv12','-framerate',rate,'-i','pipe:0',
            '-itsoffset',f'{delay:.8f}',*source,'-map','0:v:0','-map','1:a?','-map_metadata','-1',
            *track_tags,'-vf',vf,'-fps_mode','passthrough',*clock,
            '-c:v','libx264','-preset','fast','-crf','16','-colorspace','bt709','-color_primaries','bt709',
            '-color_trc','bt709','-c:a','copy','-movflags','+faststart',str(output)])
        _pipe(commands,len(commands)-2,metrics['outputFrames'],update,'补帧与超分' if fps60 else '本机超分')
    update(94,'核对画面、时长与音轨')
    info = probe(output,'video')
    rendered,_ = _input(output,'video')
    pts,*_ = flow.inspect_video(rendered,lambda *_: update(95,'核对帧时间戳'))
    require((info['width'],info['height'])==(ow,oh) and len(pts)==metrics['outputFrames'],'超分画面规格或帧数不匹配')
    require(abs(info['duration']-end)<=(1/60 if fps60 else .0001),'超分前后时长不匹配')
    require(all(abs(t-(i/60 if fps60 else times[i]))<.0001 for i,t in enumerate(pts)),'超分后帧时间戳不匹配')
    require(audio_hashes(rendered)==audio,'超分后的音轨与原片不一致')
    metrics.update(outputSize=[ow,oh],scaleFactor=scale,superResolutionSize=[sw,sh],
                   scaler='VTLowLatencySuperResolutionScaler',fit='lanczos',audioTracks=len(audio),sameAudio=True)
    make_poster(output,bundle/'poster.jpg')
    update(98,'登记新版')
    return info,metrics
