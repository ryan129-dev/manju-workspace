"""Local soundtrack replacement and layering. All times are seconds from picture start."""
import json
import math
import os
from pathlib import Path
import tempfile

from .media import _run


RATE = 48000
# The demuxer is fixed per input. Even a disguised playlist cannot fetch other files.
_FORMATS = {
    **dict.fromkeys(('.mp4', '.m4v', '.mov', '.m4a'), 'mov'),
    **dict.fromkeys(('.webm', '.mkv', '.mka'), 'matroska'),
    **dict.fromkeys(('.opus', '.ogg', '.oga'), 'ogg'),
    '.wav': 'wav', '.wave': 'wav', '.mp3': 'mp3', '.flac': 'flac', '.aac': 'aac',
    '.aif': 'aiff', '.aiff': 'aiff', '.caf': 'caf', '.ac3': 'ac3',
}
_RECIPE = {'keepOriginal', 'originalStream', 'originalVolume', 'tracks', 'dialogue', 'duckVolume', 'duckFade'}
_TRACK = {'kind', 'path', 'stream', 'start', 'trimStart', 'trimEnd', 'duration', 'volume', 'fadeIn', 'fadeOut', 'loop'}


def _object(value, allowed, label):
    if not isinstance(value, dict):
        raise ValueError(f'{label} 必须是 JSON 对象')
    unknown = value.keys() - allowed
    if unknown:
        raise ValueError(f'{label} 包含不支持的字段 {next(iter(unknown))}')


def _number(obj, key, default=None, maximum=1e8):
    value = obj.get(key, default)
    if type(value) not in (int, float) or not 0 <= value <= maximum:
        raise ValueError(f'{key} 需要 0 至 {maximum:g} 之间的有限数值')
    return float(value)


def _seconds(obj, key, default=None):
    return round(_number(obj, key, default) * RATE)


def _flag(obj, key, default):
    value = obj.get(key, default)
    if not isinstance(value, bool):
        raise ValueError(f'{key} 只能是布尔值')
    return value


def _source(path):
    if not isinstance(path, (str, Path)) or not path:
        raise ValueError('请指定本地媒体文件路径')
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise ValueError(f'找不到本地文件 {path.name}')
    demuxer = _FORMATS.get(path.suffix.lower())
    if not demuxer:
        raise ValueError(f'不支持的本地媒体格式 {path.suffix}')
    return ['-protocol_whitelist', 'file', '-f', demuxer, '-i', str(path)]


def _probe(source):
    fields = ('stream=index,codec_type,codec_name,duration,start_time,nb_frames,sample_rate,channels'
              ':stream_disposition=attached_pic:format=duration,start_time')
    return json.loads(_run('ffprobe', [*source, '-show_entries', fields, '-of', 'json'], 30))


def _video(info):
    for stream in info['streams']:
        if stream['codec_type'] == 'video' and not stream.get('disposition', {}).get('attached_pic'):
            return stream
    raise ValueError('输入文件没有可用的视频轨道')


def _audio(info, index, optional=False):
    tracks = [s for s in info['streams'] if s['codec_type'] == 'audio']
    if not tracks and optional:
        return None
    if type(index) is not int or not 0 <= index < len(tracks):
        raise ValueError('找不到指定的音轨，音轨序号从 0 开始')
    return tracks[index]


def _length(info, stream):
    duration = float(stream.get('duration') or info['format'].get('duration') or 0)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('无法确定媒体时长')
    return round(duration * RATE)


def _duck(recipe, length):
    """Build one gain envelope for the music bus, in absolute timeline time."""
    gain = _number(recipe, 'duckVolume', .28, 1)
    fade = _number(recipe, 'duckFade', .15)
    windows = recipe.get('dialogue', [])
    if not isinstance(windows, list) or len(windows) > 512:
        raise ValueError('dialogue 必须为数组，最多 512 个区间')
    parts = []
    for window in windows:
        _object(window, {'start', 'end'}, '对白区间')
        a, b = _seconds(window, 'start'), _seconds(window, 'end')
        if not a < b <= length:
            raise ValueError('对白区间应在视频时长内，且开始时间早于结束时间')
        a, b = a / RATE, b / RATE
        if fade:
            parts.append(f'clip(min(t-{a:.8f},{b:.8f}-t)/{fade:.12g}+1,0,1)')
        else:
            parts.append(f'between(t,{a:.8f},{b:.8f})')
    if not parts or gain == 1:
        return ''
    # 5 ms control frames. Overlaps stay at the selected gain, never duck twice.
    amount = '+'.join(parts)
    return f",asetnsamples=n=240:p=0,volume='1-{1-gain:.10f}*min(1,{amount})':eval=frame"


def _clip(track, info, length, index):
    audio = _audio(info, track.get('stream', 0))
    source_len = _length(info, audio)
    start = _seconds(track, 'start', 0)
    first = _seconds(track, 'trimStart', 0)
    end = _seconds(track, 'trimEnd', source_len / RATE)
    if not first < end <= source_len:
        raise ValueError('音频裁切区间必须在所选音轨内，且终点晚于起点')
    size = end - first
    loop = _flag(track, 'loop', False)
    span = min(_seconds(track, 'duration', length / RATE), length - start)
    if not loop:
        span = min(span, size)
    if span <= 0:
        raise ValueError('音轨入点需早于片尾，混入时长需大于零')
    fade_in = _seconds(track, 'fadeIn', 0)
    fade_out = _seconds(track, 'fadeOut', 0)
    if fade_in + fade_out > span:
        raise ValueError('淡入淡出总时长超过音轨在片中的有效时长')
    gain = _number(track, 'volume', 1, 16)
    filters = [f'[{index}:{audio["index"]}]aresample={RATE}', 'aformat=sample_fmts=fltp:channel_layouts=stereo',
               f'atrim=start_sample={first}:end_sample={end}', 'asetpts=N/SR/TB']
    if loop and span > size:
        filters.append(f'aloop=loop=-1:size={size}')
    filters.extend([f'atrim=end_sample={span}', 'asetpts=N/SR/TB', f'volume={gain}'])
    if fade_in:
        filters.append(f'afade=t=in:ss=0:ns={fade_in}')
    if fade_out:
        filters.append(f'afade=t=out:ss={span-fade_out}:ns={fade_out}')
    if start:
        filters.append(f'adelay={start}S:all=1')
    return ','.join(filters) + f'[t{index}]'


def mix(video: Path, output: Path, recipe: dict) -> dict:
    """Copy picture to a new MP4 and mix audio to 48 kHz stereo AAC.

    keepOriginal defaults to true. Each tracks entry specifies a local path and
    kind (bgm, sfx or voice). start and duration are on the output timeline.
    trimStart and trimEnd bound the source segment, before optional looping.
    Gains are linear, stream selectors count audio streams starting at zero.
    """
    _object(recipe, _RECIPE, '混音配置')
    tracks = recipe.get('tracks', [])
    if not isinstance(tracks, list) or len(tracks) > 64:
        raise ValueError('tracks 必须为数组，最多 64 条音轨')
    keep = _flag(recipe, 'keepOriginal', True)
    volume = _number(recipe, 'originalVolume', 1, 16)
    output = Path(output).expanduser().absolute()
    if output.suffix.lower() != '.mp4':
        raise ValueError('混音输出需为 MP4 文件')
    if os.path.lexists(output):
        raise FileExistsError(f'输出已存在，未覆盖 {output}')
    source = _source(video)
    info = _probe(source)
    picture = _video(info)
    length = _length(info, picture)
    selected = recipe.get('originalStream', 0)
    original = _audio(info, selected, 'originalStream' not in recipe) if keep else None
    duck = _duck(recipe, length)
    # Align inputs to the first picture timestamp, retaining any audio lead or delay.
    offset = float(info['format'].get('start_time', 0)) - float(picture.get('start_time', 0))
    inputs = ['-itsoffset', f'{offset:.9f}', *source]
    # A finite silent reference keeps the final frame and pads short tracks without
    # stopping a video stream copy on a music boundary.
    graph = [f'anullsrc=r={RATE}:cl=stereo,atrim=end_sample={length}[clock]']
    voices, music = ['[clock]'], []
    if original:
        graph.append(f'[0:{original["index"]}]aresample={RATE}:async=1:first_pts=0,'
                     f'aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=end_sample={length},'
                     f'volume={volume}[original]')
        voices.append('[original]')
    for i, track in enumerate(tracks, 1):
        _object(track, _TRACK, f'第 {i} 条音轨')
        kind = track.get('kind', 'sfx')
        if kind not in ('bgm', 'sfx', 'voice'):
            raise ValueError('音轨 kind 仅支持 bgm、sfx 或 voice')
        args = _source(track.get('path'))
        inputs.extend(args)
        graph.append(_clip(track, _probe(args), length, i))
        (music if kind == 'bgm' else voices).append(f'[t{i}]')
    if music:
        graph.append(''.join(music) + f'amix=inputs={len(music)}:normalize=0{duck}[music]')
        voices.append('[music]')
    graph.append(''.join(voices) + f'amix=inputs={len(voices)}:duration=first:normalize=0,'
                 'alimiter=limit=0.95:level=0:latency=1,'
                 f'apad=whole_len={length},atrim=end_sample={length}[mix]')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.mix-', dir=output.parent) as work:
        tmp = Path(work) / 'mixed.mp4'
        args = ['-nostdin', '-n', '-xerror', *inputs, '-filter_complex', ';'.join(graph),
                '-map', '0:V:0', '-map', '[mix]', '-map_chapters', '-1', '-c:v', 'copy',
                '-c:a', 'aac', '-ar', str(RATE), '-ac', '2', '-b:a', '192k', '-movflags', '+faststart', str(tmp)]
        _run('ffmpeg', args, max(120, int(length / RATE) * 3))
        check = _probe(_source(tmp))
        visual, sound = _video(check), _audio(check, 0)
        if (picture['codec_name'] != visual['codec_name'] or
                picture.get('nb_frames', visual.get('nb_frames')) != visual.get('nb_frames') or
                abs(_length(check, visual) - length) > RATE * .002 or
                abs(_length(check, sound) - length) > 1024 or sound['codec_name'] != 'aac'):
            raise ValueError('混音成片的画面、时长或音轨校验失败')
        # Atomic no-replace publication also protects against a concurrent writer.
        os.link(tmp, output)
    return {'output': str(output), 'duration': length / RATE, 'keptOriginal': bool(original),
            'originalStream': selected if original else None, 'trackCount': len(tracks),
            'dialogueCount': len(recipe.get('dialogue', [])), 'audioCodec': sound['codec_name'],
            'sampleRate': int(sound['sample_rate'])}
