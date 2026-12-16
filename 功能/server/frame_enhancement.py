"""Local, shot-aware export. Only bounded RGB buffers pass through the pipes."""
from contextlib import contextmanager, ExitStack
from fractions import Fraction
import json
import logging
import math
import os
from pathlib import Path
import platform
import shutil
import subprocess as sp
import tempfile
import threading
import time

from .media import _input, make_poster, probe
from .store import Problem, require

TARGET = 60
_BUILD_LOCK = threading.Lock()
_build_dir = None
_build_error = None


def engine():
    """Build trusted bundled source into a private directory, never into a project."""
    global _build_dir, _build_error
    with _BUILD_LOCK:
        if _build_error:
            raise Problem(_build_error, 503)
        if _build_dir is None:
            if platform.system() != 'Darwin' or not shutil.which('xcrun'):
                raise Problem('60 帧增强需要支持光流的 Mac 和 Xcode 命令行工具', 503)
            source = Path(__file__).with_name('native') / 'vt_stream.mm'
            folder = tempfile.TemporaryDirectory(prefix='manju-vt-')
            binary = Path(folder.name) / 'vt_stream'
            command = ['xcrun', 'clang++', '-std=c++17', '-fobjc-arc', '-mmacosx-version-min=15.4',
                       '-O3', str(source), '-o', str(binary)]
            for framework in ('Foundation', 'CoreVideo', 'CoreMedia', 'VideoToolbox', 'Metal'):
                command += ['-framework', framework]
            error = '无法编译补帧工具，请检查 Xcode 和 macOS SDK'
            try:
                sp.run(command, check=True, timeout=90, capture_output=True)
                error = '本机无法启动硬件光流，请检查系统版本和图形处理器权限'
                sp.run([binary, '--check'], check=True, timeout=40, capture_output=True)
            except (sp.SubprocessError, OSError) as exc:
                folder.cleanup()
                logging.warning('初始化光流失败 %s', str(getattr(exc, 'stderr', b''))[-600:])
                _build_error = error
                raise Problem(error, 503) from None
            _build_dir = folder
        return Path(_build_dir.name) / 'vt_stream'


@contextmanager
def process(command, *, stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.DEVNULL):
    if command[0] in ('ffmpeg', 'ffprobe'):
        command = [shutil.which(command[0]) or '/opt/homebrew/bin/'+command[0], *command[1:]]
    proc = sp.Popen(command, stdin=stdin, stdout=stdout, stderr=stderr)
    try:
        yield proc
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        for pipe in (proc.stdout, proc.stderr):
            if pipe:
                pipe.close()


def inspect_video(source, update):
    fields = ('stream=codec_name,width,height,avg_frame_rate,duration,sample_aspect_ratio'
              ':stream_side_data=rotation:frame=best_effort_timestamp_time,duration_time:format=start_time')
    args = ['ffprobe', '-v', 'error', *source, '-select_streams', 'V:0', '-show_frames',
            '-show_entries', fields, '-of', 'json']
    with process(args) as reader:
        started = time.monotonic()
        while True:
            try:
                raw, _ = reader.communicate(timeout=.5)
                break
            except sp.TimeoutExpired:
                update(1, '读取时间戳')
                require(time.monotonic()-started < 300, '读取原片超时，请检查文件')
        require(not reader.returncode, '无法读取原片，请检查视频文件')
    try:
        doc = json.loads(raw)
        stream = doc['streams'][0]
        frames = doc['frames']
        stamps = [float(f['best_effort_timestamp_time']) for f in frames]
        start = stamps[0]
        times = [t-start for t in stamps]
        delay = float(doc['format'].get('start_time', start)) - start
        rate = float(Fraction(stream['avg_frame_rate']))
        width, height = int(stream['width']), int(stream['height'])
        angle = next((s['rotation'] for s in stream.get('side_data_list', []) if 'rotation' in s), 0)
        ratio = stream.get('sample_aspect_ratio', '1:1')
        sar = Fraction(ratio.replace(':','/')) if ratio not in ('0:1', 'N/A') else Fraction(1)
        if abs(angle) % 180 == 90:
            width, height, sar = height, width, 1/sar
        end = float(stream.get('duration', 0))
        if end <= times[-1]:
            end = times[-1] + (float(frames[-1].get('duration_time', 0)) or 1/rate)
    except (ValueError, KeyError, TypeError, ZeroDivisionError, IndexError):
        raise Problem('视频缺少可用的帧率或时间戳') from None
    require(stream['codec_name'] == 'h264' and len(times) >= 2, '需要至少两帧的 H.264 视频')
    require(0 < rate and math.isfinite(end) and end <= times[-1] + max(1, 3/rate)
            and all(a < b for a,b in zip(times,times[1:])), '视频时间戳异常，请先重新导出原片')
    require(angle % 90 == 0 and min(width,height) > 0 and width <= 8192 and height <= 4320,
            '暂不支持该旋转角度或分辨率')
    return times, end, (width, height), sar, delay


def analyze(source, times, end, update, **options):
    from .frame_timing import build_timeline
    size = 96*54
    cmd = ['ffmpeg','-nostdin','-v','error','-xerror',*source,'-map','0:V:0','-an',
           '-vf','scale=96:54:flags=area','-fps_mode','passthrough','-pix_fmt','gray','-f','rawvideo','pipe:1']
    with process(cmd) as reader:
        def frames():
            for i in range(len(times)):
                buf = reader.stdout.read(size)
                require(len(buf)==size, '原片解码不完整，无法分析镜头')
                if i % 24 == 0:
                    update(3 + 12*i//len(times), '识别剪切点和重复帧')
                yield buf
        timeline, metrics = build_timeline(times, end, frames(), **options)
        require(not reader.stdout.read(1) and not reader.wait(), '原片帧数与时间戳不匹配')
    return timeline, metrics


def render(source, path, dims, sar, delay, phases, update, fps=TARGET):
    w,h = dims
    table = path.parent/'frames.txt'
    with table.open('x', encoding='ascii') as f:
        for row in phases:
            f.write(' '.join(f'{t:.9f}' for t in row)+'\n')
    ff = ['ffmpeg','-nostdin','-v','error','-xerror']
    decode = ff + [*source,'-map','0:V:0','-an','-fps_mode','passthrough',
                   '-pix_fmt','rgb24','-f','rawvideo','pipe:1']
    interpolate = [engine(),str(w),str(h),str(table)]
    vf = ('pad=ceil(iw/2)*2:ceil(ih/2)*2,scale=out_color_matrix=bt709:flags=accurate_rnd+full_chroma_int,'
          f'format=yuv420p,setsar={sar.numerator}/{sar.denominator}')
    encode = ff + ['-f','rawvideo','-s',f'{w}x{h}','-pix_fmt','rgb24','-framerate',str(fps),'-i','pipe:0',
                   '-itsoffset',f'{delay:.8f}',*source,'-map','0:v:0','-map','1:a?','-map_metadata','-1',
                   '-vf',vf,'-c:v','libx264','-preset','fast','-crf','16','-colorspace','bt709',
                   '-color_primaries','bt709','-color_trc','bt709','-c:a','copy','-movflags','+faststart',str(path)]
    with ExitStack() as stack:
        with tempfile.TemporaryFile() as log:
            dec = stack.enter_context(process(decode))
            mid = stack.enter_context(process(interpolate, stdin=dec.stdout, stderr=log))
            dec.stdout.close()
            enc = stack.enter_context(process(encode, stdin=mid.stdout, stdout=sp.DEVNULL))
            mid.stdout.close()
            offset, done, changed = 0, 0, time.monotonic()
            diagnostic = ''
            while True:
                # pread does not move the writer's shared file position.
                buf = os.pread(log.fileno(), 65536, offset)
                for line in buf.splitlines(keepends=True):
                    if not line.endswith(b'\n'):
                        break
                    offset += len(line)
                    if line.startswith(b'progress '):
                        done = int(line.split()[1])
                        changed = time.monotonic()
                    else:
                        diagnostic = line.decode(errors='replace').strip()[:180]
                update(15+77*done//len(phases), '光流补帧')
                codes = [p.poll() for p in (dec,mid,enc)]
                if any(c for c in codes) or None not in codes:
                    if any(c for c in codes):
                        logging.warning('光流管线异常 %s', diagnostic)
                        raise Problem('补帧失败，请检查视频格式、分辨率和磁盘空间')
                    return
                require(time.monotonic()-changed < 180, '光流处理长时间无进展，请重试')
                time.sleep(.18)


def sampling_plan(path, recipe, update):
    """Map output times to source frames, with per-shot exceptions and optional short shutter."""
    from .frame_timing import SUPPORTED_FPS
    require(isinstance(recipe, dict), '处理参数应为 JSON 对象')
    allowed = {'fps','extraCuts','ignoredCuts','holds','mergeDuplicates','blur','speedMap'}
    require(not set(recipe)-allowed, '未知参数 '+', '.join(sorted(set(recipe)-allowed)))
    fps = recipe.get('fps', TARGET)
    require(type(fps) is int and fps in SUPPORTED_FPS, '目标帧率可选 24、25、30、48、50、60')
    update(1, '读取时间戳')
    source, _ = _input(path, 'video')
    times, end, dims, sar, delay = inspect_video(source, update)
    samples = retime(recipe.get('speedMap', []), end, fps)
    positions, metrics = analyze(source,times,end,update, fps=fps, extra_cuts=recipe.get('extraCuts',[]),
                                ignored_cuts=recipe.get('ignoredCuts',[]), holds=recipe.get('holds',[]),
                                merge_duplicates=recipe.get('mergeDuplicates',True), sample_times=samples)
    require(0 < len(positions) == round(end*fps), '原片时长与输出帧数不符')
    intervals = recipe.get('blur', [])
    require(isinstance(intervals,list), '短曝光时段应填写为数组')
    radius = [0.] * len(positions)
    for pair in intervals:
        require(isinstance(pair,list) and len(pair)==3 and all(type(i) in (float,int) for i in pair),
                '短曝光需要起秒、止秒和采样半径')
        start, stop, amount = pair
        require(0<=start<stop<=end and 0<amount<.5, '短曝光时段需在片内，半径应大于 0 且小于 0.5 帧')
        for i in range(math.ceil(start*fps), math.ceil(stop*fps)):
            if i < len(radius):
                radius[i] = amount
    # A source hold wins over a shutter request, even on a remapped output clock.
    from bisect import bisect_left
    for a,b in metrics['holdRanges']:
        for i in range(bisect_left(samples,a),bisect_left(samples,b)):
            radius[i] = 0
    cuts = set(metrics['cutFrames'])
    phases = []
    for i, center in enumerate(positions):
        row = [center]
        if radius[i] and 0<i<len(positions)-1:
            left, right = positions[i-1], positions[i+1]
            if (left < center < right and right-left <= 2 and
                    not any(k in cuts for k in range(int(left)+1, int(right)+1))):
                lo = max(center-(center-left)*radius[i], math.floor(center) if not float(center).is_integer() else center-1)
                hi = min(center+(right-center)*radius[i], math.floor(center)+1)
                if lo+1e-6 < center < hi-1e-6:
                    row = [lo, center, hi]
        phases.append(row)
    metrics.update(duration=end, size=list(dims), shortShutterFrames=sum(len(r)>1 for r in phases),
                   insertedFrames=sum(not float(r[len(r)//2]).is_integer() for r in phases))
    return phases, metrics, (source, dims, sar, delay)


def retime(marks, end, fps):
    """Map output seconds to source PTS before sampling, so cuts and holds stay exact."""
    require(isinstance(marks,list), '变速表应为数组')
    if not marks:
        return [t/fps for t in range(round(end*fps))]
    data = [(0.,0.)]
    for pair in marks:
        require(isinstance(pair,list) and len(pair)==2 and all(type(i) in (float,int) for i in pair),
                '变速表每行应为成片秒数和原片秒数')
        a,b = pair
        if not a and not b and len(data)==1:
            continue
        require(data[-1][0]<a<=end and data[-1][1]<=b<=end,
                '变速表需按时间递增，且不超出片长')
        data.append((a,b))
    if data[-1][0]<end:
        data.append((end,end))
    result, j = [], 0
    for i in range(round(end*fps)):
        t = i / fps
        while t > data[j+1][0]:
            j+=1
        a,b = data[j]
        x,y = data[j+1]
        result.append(y if t==x else min(y,b+(t-a)/(x-a)*(y-b)))
    return result


def enhance(path, bundle, update, recipe=None):
    from .video_quality import audio_hashes
    recipe = {} if recipe is None else recipe
    phases, metrics, spec = sampling_plan(path, recipe, update)
    output = bundle / 'video.mp4'
    fps = metrics['targetFps']
    render(spec[0], output, *spec[1:], phases, update, fps)
    update(94, '校验成片')
    info = probe(output,'video')
    require(info.get('fps')==fps and abs(info['duration']-metrics['duration']) <= 1/fps,
            '成片的帧率或时长校验失败')
    audio = audio_hashes(spec[0])
    require(audio_hashes(_input(output,'video')[0]) == audio, '增强后的音轨与原片不一致')
    metrics.update(audioTracks=len(audio), sameAudio=True)
    make_poster(output, bundle/'poster.jpg')
    update(98, '保存新版')
    return info, metrics
