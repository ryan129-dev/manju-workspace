"""Inspect the actual deliverable rather than just its container frame rate."""
from pathlib import Path
from statistics import median
import json

from .media import _input, _run


def audio_hashes(source):
    # streamhash computes the compressed packet hash per track without copying a soundtrack to disk.
    fields = 'stream=index'
    tracks = json.loads(_run('ffprobe',[*source,'-select_streams','a','-show_entries',fields,'-of','json'],45))
    if not tracks.get('streams'):
        return []
    result = _run('ffmpeg', ['-nostdin',*source,'-map','0:a','-c:a','copy','-f','streamhash',
                             '-hash','sha256','pipe:1'],120)
    return [line.split('=')[-1] for line in result.decode().splitlines()]


def check_video(path, compare_audio=None):
    from .frame_enhancement import inspect_video
    source, _ = _input(path,'video')
    times, duration, (width,height), _, _ = inspect_video(source, lambda *_: None)
    _run('ffmpeg',['-nostdin','-xerror','-err_detect','explode',*source,'-map','0:V:0',
                   '-map','0:a?','-abort_on','empty_output','-f','null','-'],300)
    deltas = [b-a for a,b in zip(times,times[1:])]
    typical = median(deltas)
    audio = audio_hashes(source)
    details = json.loads(_run('ffprobe', [*source,'-show_entries',
                         'stream=codec_type,duration,start_time:stream_disposition=attached_pic','-of','json'],30))
    streams = details['streams']
    start = next(float(s.get('start_time',0)) for s in streams if s['codec_type']=='video'
                 and not s.get('disposition',{}).get('attached_pic'))
    tails = [round(float(s.get('start_time',0))-start+float(s['duration'])-duration,6)
             for s in streams if s['codec_type']=='audio' and s.get('duration')]
    report = dict(width=width, height=height, frames=len(times), duration=duration,
                  averageFps=round(len(times)/duration,6), decoded=True, audioTracks=len(audio),
                  audioEndOffsets=tails, audioSha256=audio,
                  constantCadence=max(deltas)-min(deltas) <= max(.00001,.001*typical),
                  largeGaps=[i+1 for i,t in enumerate(deltas) if t > 1.55*typical],
                  warnings=[])
    if any(abs(x) > max(.08,2*typical) for x in tails):
        report['warnings'].append('音轨与画面结束时间相差较大，请核对片尾')
    if report['largeGaps']:
        report['warnings'].append('存在长帧间隔，请结合变帧率或刻意停顿复核')
    if compare_audio is not None:
        original, _ = _input(Path(compare_audio),'video')
        report['sameAudio'] = audio_hashes(original) == audio
        if not report['sameAudio']:
            report['warnings'].append('音轨的压缩数据与对照片不同')
    return report
