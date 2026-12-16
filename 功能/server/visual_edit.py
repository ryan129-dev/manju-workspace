"""Local, single-source cuts and impact effects. All public times are seconds."""
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import tempfile

from .media import _input, _run


RATE = 48000


def _object(obj, keys, label):
    if not isinstance(obj, dict) or obj.keys() - keys:
        raise ValueError(f'{label} 需要 JSON 对象，支持的字段为 {", ".join(sorted(keys))}')


def _number(obj, key, default=None, low=0, high=1e8):
    value = obj.get(key, default)
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f'{key} 须为 {low:g} 至 {high:g} 之间的有限数字')
    return float(value)


def _inspect(source):
    fields = ('stream=codec_type,codec_name,width,height,start_time,duration,avg_frame_rate,'
              'r_frame_rate,nb_frames:stream_disposition=attached_pic:format=start_time,duration')
    info = json.loads(_run('ffprobe', [*source, '-show_entries', fields, '-of', 'json'], 30))
    tracks = info.get('streams', [])
    picture = next((s for s in tracks if s.get('codec_type') == 'video'
                    and not s.get('disposition', {}).get('attached_pic')), None)
    if not picture:
        raise ValueError('原片缺少可读取的画面')
    audio = next((s for s in tracks if s.get('codec_type') == 'audio'), None)
    container = info.get('format', {})
    duration = float(picture.get('duration') or container.get('duration') or 0)
    offset = float(picture.get('start_time', 0)) - float(container.get('start_time', 0))
    if not math.isfinite(duration) or not math.isfinite(offset) or duration <= 0:
        raise ValueError('无法确认原片的时间范围')
    return picture, audio, duration, max(0, offset)


def _rate(recipe, picture):
    if 'fps' in recipe:
        return Fraction(str(_number(recipe, 'fps', low=1, high=240))).limit_denominator(100000)
    for key in ('avg_frame_rate', 'r_frame_rate'):
        try:
            rate = Fraction(picture.get(key, '0')).limit_denominator(100000)
        except (ValueError, ZeroDivisionError):
            continue
        if 0 < rate <= 240:
            return rate
    raise ValueError('无法确定合适的输出帧率，请在 fps 指定 1 至 240 的数字')


def _timeline(recipe, duration, fps):
    segments = recipe.get('segments', [])
    if not isinstance(segments, list):
        raise ValueError('segments 必须为数组')
    timeline = []
    elapsed, frame = 0., 0
    for item in segments or [{}]:
        _object(item, {'start', 'end', 'speed'}, '片段')
        start = _number(item, 'start', 0)
        end = _number(item, 'end', duration)
        speed = _number(item, 'speed', 1, .125, 8)
        if not start < end <= duration + 1e-6:
            raise ValueError('每段须在原片范围内，且终点晚于起点')
        # Round cumulative boundaries, so edits at fractional frame rates don't drift.
        elapsed += (end - start) / speed
        stop = round(elapsed * fps)
        if stop <= frame:
            raise ValueError('变速后片段不足一帧，请延长片段或提高输出帧率')
        timeline.append(dict(start=start, end=end, speed=speed, firstFrame=frame,
                             frameCount=stop-frame, outputStart=float(frame/fps),
                             outputEnd=float(stop/fps)))
        frame = stop
    return timeline, frame


def _hits(recipe, frames, fps):
    hits = recipe.get('hits', [])
    if not isinstance(hits, list):
        raise ValueError('hits 必须为数组')
    result = []
    for hit in hits:
        _object(hit, {'time', 'shake', 'zoom', 'flash', 'duration'}, '击中点')
        when = _number(hit, 'time')
        if when >= frames / fps:
            raise ValueError('击中点须在剪辑后的成片时长内')
        duration = _number(hit, 'duration', .22, .01, 2)
        preset = not {'shake', 'zoom', 'flash'}.intersection(hit)
        gains = [_number(hit, key, default if preset else 0, high=1)
                 for key, default in [('shake', .45), ('zoom', .35), ('flash', .18)]]
        result.append((min(round(when * fps), frames-1), max(1, round(duration * fps)), *gains))
    return result


def _effects(segment, hits):
    """Build only numeric expressions, on the output clock, including effects across cuts."""
    for at, size, shake, zoom, flash in hits:
        first = at - segment['firstFrame']
        if first + size <= 0 or first >= segment['frameCount']:
            continue
        enabled = f"enable='between(n,{first},{first+size-1})'"
        if shake or zoom:
            # perspective's on starts at one. The shake never moves outside the
            # inset, so edges stay filled. Cubic resampling allows subpixel motion.
            k = f'(on-1-({first}))'
            envelope = f'(1-{k}/{size})^2'
            inset = .052 * zoom + .022 * shake
            dx = f'{.019*shake:.8f}*cos(2.43*{k})'
            dy = f'{.013*shake:.8f}*cos(1.87*{k}+1)'
            corners = []
            for i in range(4):
                for axis, dim, far, offset in [('x', 'W', i % 2, dx), ('y', 'H', i // 2, dy)]:
                    edge = -inset if far else inset
                    corners.append(f"{axis}{i}='{dim}*({far}+({edge:.8f}+{offset})*{envelope})'")
            yield 'perspective=' + ':'.join(corners) + ':interpolation=cubic:eval=frame:' + enabled
        if flash:
            pulse = f'{flash:.8f}*(1-(n-({first}))/{size})^4'
            yield f"eq=brightness='0.55*{pulse}':saturation='1-0.7*{pulse}':eval=frame:{enabled}"


def _tempo(speed):
    # Keep each atempo stage within its overlap-add range, including for fast cuts.
    # Supply silent lookahead so the final windows of short clips get processed.
    if speed != 1:
        yield 'apad=pad_len=4800'
    while speed > 2:
        yield 'atempo=2'
        speed /= 2
    while speed < .5:
        yield 'atempo=0.5'
        speed *= 2
    if speed != 1:
        yield f'atempo={speed:.12f}'


def _render(source, path, segment, fps, hits, offset, audio):
    speed, count = segment['speed'], segment['frameCount']
    start, end = offset + segment['start'], offset + segment['end']
    seek = max(0., start - 1.)
    start -= seek
    end -= seek
    length = segment['outputEnd'] - segment['outputStart']
    # Select the source frame visible at each output tick. Bias by one input
    # microsecond so timestamp rounding cannot alternate the stride of a 2x cut.
    vf = [f'trim=end={end:.9f}', 'settb=AVTB', f'setpts=(PTS-{start:.9f}/TB-1)/{speed:.12f}',
          f'tpad=stop_mode=clone:stop_duration={length+1:.9f}',
          f'fps=fps={fps}:start_time=0:round=up', f'trim=end_frame={count}',
          'pad=ceil(iw/2)*2:ceil(ih/2)*2', 'format=yuv420p', *_effects(segment, hits)]
    args = ['-nostdin', '-n', '-xerror', '-ss', f'{seek:.9f}', *source, '-map', '0:V:0',
            '-map_metadata', '-1', '-map_chapters', '-1', '-c:v', 'libx264', '-crf', '16',
            '-preset', 'fast', '-bf', '0', '-fps_mode', 'passthrough']
    filters = ','.join(vf)
    if len(filters) < 65536:
        args += ['-vf', filters]
    else:
        script = path.parent / 'effects.txt'
        script.write_text(filters, encoding='ascii')
        args += ['-/filter:v', str(script)]
    if audio:
        samples = round(segment['outputEnd'] * RATE) - round(segment['outputStart'] * RATE)
        first, last = round(start * RATE), round(end * RATE)
        af = [f'aresample={RATE}:async=1:first_pts=0', 'aformat=sample_fmts=fltp:channel_layouts=stereo',
              f'apad=whole_len={last}', f'atrim=start_sample={first}:end_sample={last}',
              'asetpts=N/SR/TB', *_tempo(speed), f'apad=whole_len={samples}',
              f'atrim=end_sample={samples}', 'asetpts=N/SR/TB']
        args += ['-map', '0:a:0', '-af', ','.join(af), '-c:a', 'pcm_s16le']
    _run('ffmpeg', [*args, '-abort_on', 'empty_output', str(path)], max(120, int(length * 8)))


def edit(video: Path, output: Path, recipe: dict) -> dict:
    """Render segments [{start, end, speed}] and hits [{time, shake, zoom, flash, duration}].

    Segments use source seconds and default to the entire video at 1x. speed is
    0.125–8. Hits use output seconds. Gains are 0–1; a time alone selects a
    light combination. duration defaults to 0.22 s. fps defaults to source fps.
    """
    _object(recipe, {'segments', 'hits', 'fps'}, '剪辑配方')
    output = Path(output).expanduser().absolute()
    if output.suffix.lower() != '.mp4':
        raise ValueError('剪辑输出须为 MP4 文件')
    if os.path.lexists(output):
        raise FileExistsError(f'输出已存在，未覆盖 {output}')
    source, _ = _input(Path(video).expanduser(), 'video')
    picture, audio, duration, offset = _inspect(source)
    fps = _rate(recipe, picture)
    timeline, frames = _timeline(recipe, duration, fps)
    hits = _hits(recipe, frames, fps)
    expected = float(frames / fps)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.edit-', dir=output.parent) as folder:
        work = Path(folder)
        listing = work / 'join.ffconcat'
        # Independent seeks keep memory bounded even for repeated, reordered cuts.
        # Intermediate audio remains PCM to avoid per-cut AAC encoder delay.
        with listing.open('w', encoding='ascii') as manifest:
            manifest.write('ffconcat version 1.0\n')
            for i, segment in enumerate(timeline):
                path = work / f'clip{i}.mov'
                _render(source, path, segment, fps, hits, offset, audio is not None)
                micros = round(segment['outputEnd'] * 1e6) - round(segment['outputStart'] * 1e6)
                manifest.write(f'file {path.name}\nduration {micros}us\n')
        tmp = work / 'render.mp4'
        args = ['-nostdin', '-n', '-xerror', '-protocol_whitelist', 'file', '-f', 'concat',
                '-safe', '1', '-i', str(listing), '-map', '0:V:0', '-c:v', 'copy']
        if audio:
            args += ['-map', '0:a:0', '-af', 'asetpts=N/SR/TB', '-c:a', 'aac', '-b:a', '192k']
        _run('ffmpeg', [*args, '-movflags', '+faststart', str(tmp)], max(120, int(expected * 2)))
        visual, sound, actual, _ = _inspect(_input(tmp, 'video')[0])
        if (visual.get('codec_name') != 'h264' or int(visual.get('nb_frames', 0)) != frames
                or abs(actual - expected) > .002 or bool(sound) != bool(audio)
                or (sound and abs(float(sound.get('duration', 0)) - actual) > 1024 / RATE)):
            raise ValueError('剪辑输出的帧数或声画时长校验未通过')
        os.link(tmp, output)
    return dict(output=str(output), duration=actual, fps=float(fps), frameCount=frames,
                width=visual['width'], height=visual['height'], hasAudio=bool(sound),
                segmentCount=len(timeline), hitCount=len(hits), segments=timeline)
