"""Local HappyWan remix preparation. Only submit() can upload or create a paid task."""
from __future__ import annotations

import copy
from contextlib import contextmanager
import fcntl
from functools import wraps
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
from urllib.parse import urlsplit
import uuid

from . import media, video_provider
from .project_library import project_id
from .remix_render_archive import Archive, inside, project_identity, sha
from .skill_library import PRIVATE
from .store import Problem, dump, numeric, require

RATIOS = {'16:9': 16/9, '9:16': 9/16, '1:1': 1, '4:3': 4/3, '3:4': 3/4, '21:9': 21/9}
MAX_VIDEO = 24_000_000
MAX_IMAGE = 20 * 1024**2
REMOTE = {'accepted', 'queued', 'processing', 'downloading'}
RUN_ID = re.compile('[a-f0-9]{32}')
MOV = ['-protocol_whitelist', 'file,pipe', '-f', 'mov', '-i']


def _safe(action):
    """Hide provider exceptions, signed URLs, absolute paths and subprocess arguments."""
    def decorate(func):
        @wraps(func)
        def call(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except Problem:
                raise
            except Exception as exc:
                match = re.match(r'GlobalRouter HTTP \d{3}（[\u4e00-\u9fff]{1,30}）', str(exc))
                hint = match[0] if match else type(exc).__name__
                raise Problem(f'{action}未完成（{hint}），请核对当前版本与回执', 503) from None
        return call
    return decorate


def _save(file, data):
    with tempfile.NamedTemporaryFile(dir=file.parent, delete=False) as tmp:
        tmp.write(dump(data).encode())
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, file)


@contextmanager
def _exclusive(file):
    with file.open('a+b') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Problem('该复刻版本正在处理，请先查看进度', 409) from None
        yield


def _video(file):
    # Pin the demuxer even for user uploads so playlists cannot reference local files.
    fields = ('stream=codec_type,codec_name,width,height,duration,nb_frames,avg_frame_rate:'
              'stream_disposition=attached_pic:stream_side_data=rotation:format=duration')
    raw = media._run('ffprobe', [*MOV, str(file), '-show_entries', fields, '-of', 'json'], 60)
    info = json.loads(raw)
    video = next((s for s in info['streams'] if s['codec_type'] == 'video' and
                  not s.get('disposition', {}).get('attached_pic')), None)
    require(video, '文件缺少可用视频流')
    w, h = video['width'], video['height']
    if any(abs(d.get('rotation', 0)) % 180 == 90 for d in video.get('side_data_list', [])):
        w, h = h, w
    duration = float(video.get('duration') or info['format']['duration'])
    require(min(w, h) > 0 and numeric(duration) and duration > 0, '视频尺寸或时长异常')
    return dict(width=w, height=h, duration=duration, frames=int(video.get('nb_frames') or 0),
                codec=video['codec_name'], fps=video.get('avg_frame_rate'),
                audio=any(s['codec_type'] == 'audio' for s in info['streams']))


def _normalize(src, dst, meta, start, seconds):
    # Same 30 fps two-pass target and 24 MB budget as 月下石台. Never stretch motion.
    w, h = meta['width'], meta['height']
    scale = min(1, 1280 / max(w, h))
    w, h = (max(2, 2 * round(x * scale / 2)) for x in (w, h))
    frames = seconds * 30
    vf = (f'setpts=PTS-STARTPTS,fps=30,scale={w}:{h}:flags=lanczos,setsar=1,'
          f'tpad=stop_mode=clone:stop_duration=1,trim=end_frame={frames},format=yuv420p')
    with tempfile.TemporaryDirectory(dir=dst.parent) as tmp:
        args = ['-nostdin', '-xerror', '-ss', str(start), *MOV, str(src), '-map', '0:V:0', '-an',
                '-map_metadata', '-1', '-map_chapters', '-1', '-vf', vf, '-c:v', 'libx264', '-preset', 'fast',
                '-b:v', f'{min(5200, 182400 // seconds)}k', '-passlogfile', str(Path(tmp) / 'pass'),
                '-frames:v', str(frames)]
        media._run('ffmpeg', [*args, '-pass', '1', '-f', 'null', '-'], 360)
        media._run('ffmpeg', [*args, '-pass', '2', '-movflags', '+faststart', '-n', str(dst)], 360)
    info = _video(dst)
    require(dst.stat().st_size <= MAX_VIDEO, '无声参考超过 24 MB，请缩短片段')
    require(info['codec'] == 'h264' and not info['audio'] and info['frames'] == frames
            and abs(info['duration'] - seconds) < .01, '参考片的格式、时长、帧数或音轨异常')
    media.probe(dst, 'video')
    return dict(path=dst.name, sha256=sha(dst), bytes=dst.stat().st_size, **info)


def _text(value):
    return value.strip() if isinstance(value, str) else ''


def _valid_name(name):
    return (0 < len(name.encode()) <= 96 and not PRIVATE.search(name)
            and re.fullmatch(r'[^./\\\x00-\x1f][^/\\\x00-\x1f]*', name))


def _span(item, start, seconds):
    a, b = item.get('start'), item.get('end')
    a, b = max(0, a - start) if numeric(a) else 0, min(seconds, b - start) if numeric(b) else seconds
    return f'{a:.2f}–{b:.2f} 秒' if a < b else ''


def _compose(config, start, seconds, ratio, audio, errors, warnings):
    lines = [
        f'{seconds} 秒，{ratio}。以 @视频1 的完整时间轴重新演绎。保持原片的表演、机位、构图、切点、运镜、速度变化、道具归属和特效时机。开头和结尾按参考出现，保留原有呼应。',
        '按人物连续运动追踪身份。反打、遮挡、换位或强光后保持同一人。脚下有支撑，接触后重心与环境反馈连续。']
    images = []
    for kind, key in [('角色', 'cast'), ('场景', 'scenes')]:
        for slot, item in enumerate(config.get(key) or []):
            interval = _span(item, start, seconds) if key == 'scenes' else ''
            if key == 'scenes' and not interval:
                continue
            # Returning to a previous location reuses its image and prompt number.
            same_scene = next((ref for ref in images if kind == ref['kind'] == '场景'
                               and ref['image'] and ref['image'] == item.get('image')), None)
            tag = same_scene['tag'] if same_scene else f'@图{len(images)+1}'
            title = _text(item.get('name'))
            if not _valid_name(title):
                errors.append(f'{tag} 请填写有效的{kind}名称，最多 32 个汉字')
            if key == 'cast' and title and any(t['title'] == title for t in images):
                errors.append(f'{tag} 名称重复，请区分不同的参考图')
            if not same_scene:
                images.append(dict(kind=kind, title=title or kind, tag=tag, slot=slot, image=item.get('image')))
            detail = [f'{tag} {kind}「{title}」', _text(item.get('look'))]
            if key == 'cast':
                track = _text(item.get('track'))
                if track:
                    detail.append('对应原片中' + track)
                else:
                    warnings.append(f'{tag} 可补充原片中的首次动作或出场位置，避免换位后串角')
            elif numeric(item.get('start')) or numeric(item.get('end')):
                detail.append('对应 ' + interval)
            lines.append('。'.join(v.rstrip('。') for v in detail if v) + '。')
    if any(i['kind'] == '角色' for i in images):
        lines.append('每张人物参考只定义一人，采用其身份、发型与服装。忽略三视图的重复人像、棚拍姿势、背景和排版，人物动作跟随 @视频1。')
    if any(i['kind'] == '场景' for i in images):
        lines.append('按场景参考重建地点与光色，把动作落点映射到新场地，跨镜保留地标、空间方向与遮挡关系。')
    timeline = config.get('timeline') or []
    for index, beat in enumerate(timeline):
        if 'end' not in beat and index + 1 < len(timeline):
            beat = dict(beat, end=timeline[index+1].get('start'))
        span, text = _span(beat, start, seconds), _text(beat.get('text'))
        if span and text:
            lines.append(span + '　' + text)
    if instructions := _text(config.get('instructions')):
        lines.append('本版优先调整如下。\n' + instructions)
    if audio:
        lines.append('随画面重新生成同步的环境声和动作音效。')
        lines.append(('生成新配音。' + _text(config.get('voiceText'))) if config.get('voice') else '不要对白和旁白。')
        lines.append(('生成配乐。' + _text(config.get('music'))) if config.get('bgm') else '不要背景音乐。')
    else:
        lines.append('全片无声。')
    lines.append('画面中不要平台界面、作者标记、字幕、额外标题或分屏。')
    return '\n\n'.join(lines), images


class RemixRender:
    def __init__(self, workspace, port):
        self.workspace, self.port = Path(workspace).resolve(), port
        self.base = self.workspace / '功能/data/remix'

    def _run(self, run):
        path = inside(self.base, Path(run))
        require(RUN_ID.fullmatch(path.name) and path.parent.name == 'runs'
                and RUN_ID.fullmatch(path.parents[1].name) and path.parents[2] == self.base, '无效的复刻版本目录')
        return path

    def _input(self, name, draft=None):
        path = inside(self.base, Path(name))
        parts = path.relative_to(self.base).parts
        require(len(parts) >= 2 and RUN_ID.fullmatch(parts[0]) and parts[1] != 'runs' and path.is_file()
                and (not draft or self.base / parts[0] == draft), '请选择当前草稿中的素材')
        return path

    @_safe('参数预览')
    def preview(self, config):
        return self._preview(config)[0]

    def _preview(self, config, draft=None):
        errors, warnings, refs = [], [], []
        start, seconds = config.get('start', 0), config.get('duration')
        if not numeric(start) or start < 0 or type(seconds) is not int or not 2 <= seconds <= 45:
            errors.append('请选择 2–45 整秒的片段和有效起点')
            start, seconds = 0, 0
        ratio, resolution, audio = config.get('ratio', '16:9'), config.get('resolution', '480p'), config.get('audio', True)
        if ratio not in RATIOS or resolution not in ('480p', '720p') or type(audio) is not bool:
            errors.append('请检查画幅、清晰度和生成声音开关')
        if resolution == '720p' or audio is False:
            warnings.append('720p 或关闭声音的组合尚无本地复刻实片验证')
        auto, images = _compose(config, start, seconds, ratio, audio, errors, warnings)
        for n, image in enumerate(images, 1):
            ext, ready = '.png', False
            try:
                img = self._input(image['image'], draft)
                require(0 < img.stat().st_size <= MAX_IMAGE, '图片大小不符')
                with img.open('rb') as handle:
                    ext = media.image_suffix(handle.read(32))
                ready = True
            except (OSError, ValueError, TypeError):
                errors.append(f"{image['tag']} {image['title']} 缺少有效图片，请选用 20 MiB 以内的 PNG、JPEG 或 WebP")
            refs.append(dict(kind=image['kind'], tag=image['tag'], title=image['title'], slot=image['slot'],
                             ready=ready, path=f'inputs/{n:02d}{ext}'))
        if len(images) > 3 or sum(i['kind'] == '场景' for i in images) > 1:
            warnings.append('多场景或超过三张图的组合需以本单回执和画面为准')
        meta, tail = {}, 0
        try:
            source = self._input(config.get('source'), draft)
            meta = _video(source)
            delta = round(start + seconds - meta['duration'], 6)
            if meta['duration'] < 1.955 or start >= meta['duration'] or delta >= 1 or (start > 0 and delta > .045):
                errors.append('原片剩余时长不足，请调整起点或片长')
            elif delta > 0 or -.045 <= delta < 0:
                tail = delta
                warnings.append(f'参考片末尾将补最后一帧 {delta:.3f} 秒以对齐整秒' if delta > 0
                                else f'参考片按整秒截去末尾 {-delta:.3f} 秒')
            if ratio in RATIOS and abs(meta['width'] / meta['height'] / RATIOS[ratio] - 1) > .04:
                warnings.append('输出画幅与原片不同，构图可能改变')
        except (OSError, ValueError, TypeError, KeyError):
            errors.append('请添加可读的原片')
        refs.append(dict(kind='视频', title='无声动作与运镜参考', tag='@视频1', path='reference.mp4', ready=bool(meta)))
        custom = config['prompt'] if _text(config.get('prompt')) else ''
        prompt = custom or auto
        if custom:
            warnings.append('将逐字提交自定义提示词，请一并核对参考编号、时码与配音配乐要求')
        if PRIVATE.search(prompt) or re.search(r'(?i)https?://', prompt) or len(prompt) > 25000:
            errors.append('提示词不能含链接、凭据或私有路径，最长 25,000 字符')
        if set(re.findall(r'@(?:图|视频)\d+', prompt)) != {i['tag'] for i in refs}:
            errors.append('请核对提示词中的全部图片编号和 @视频1')
        for field, label in [('title', '版本名'), ('projectName', '项目名')]:
            if not _valid_name(_text(config.get(field))):
                errors.append(f'请填写有效的{label}，最多 32 个汉字')
        if config.get('projectId') and not re.fullmatch('p-[0-9a-f]{20}', config['projectId']):
            errors.append('请选择具体的归档项目')
        link = config.get('link') or ''
        if link and not re.fullmatch(r'https://www\.douyin\.com/video/[0-9]{15,22}', link):
            errors.append('请使用单条抖音作品地址，或仅导入本地视频')
        order = [{'type': 'image_url', 'image_url': {'url': item['path']}} for item in refs[:-1]]
        order.append({'type': 'video_url', 'video_url': {'url': 'reference.mp4'}})
        payload = dict(model='happywan', provider={'provider_id': 'ali'}, duration=seconds, resolution=resolution,
                       aspect_ratio=ratio, generate_audio=audio, prompt=prompt, input_references=order)
        return (dict(prompt=prompt, autoPrompt=auto, payload=payload, refs=refs, errors=errors, warnings=warnings,
                     billableSeconds=seconds * 2, tailAdjustment=tail), images, meta)

    @_safe('无声参考预处理')
    def prepare(self, run, config):
        path = self._run(run)
        require(not path.exists(), '运行目录已存在，请使用之前的计划')
        draft = path.parents[1]
        preview, images, meta = self._preview(config, draft)
        if preview['errors']:
            raise Problem('。'.join(preview['errors']))
        name = _text(config['projectName'])
        binding = project_identity(self.workspace, name, config.get('projectId'))
        source = self._input(config['source'], draft)
        start, seconds = config.get('start', 0), config['duration']
        link = config.get('link') or ''
        origin = dict(meta, start=start, seconds=seconds, tailAdjustment=preview['tailAdjustment'],
                      sha256=sha(source), url=link, id=link.rsplit('/', 1)[-1])
        require(origin['sha256'] == config.get('sourceSha256', origin['sha256']),
                '原片与分析时的版本不同，请重新分析')
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            stage = Path(tmp)
            (stage / 'inputs').mkdir()
            pics = []
            for slot, ref in zip(images, preview['refs']):
                src = self._input(slot['image'], draft)
                dest = stage / ref['path']
                shutil.copyfile(src, dest)
                detail = media.probe(dest, 'image')
                w, h = detail['width'], detail['height']
                require(240 <= min(w, h) and max(w, h) <= min(8000, 8 * min(w, h)),
                        f"{ref['tag']} 图片尺寸需在 240–8000 像素之间，长宽比不超过 8 倍")
                digest = sha(dest)
                require(digest == sha(src) and all(pic['sha256'] != digest for pic in pics),
                        f"{ref['tag']} 图像重复或在准备期间发生变化")
                pics.append(dict(kind=ref['kind'], title=ref['title'], path=ref['path'], sha256=digest))
            clip = _normalize(source, stage / 'reference.mp4', meta, start, seconds)
            require(sha(source) == origin['sha256'], '原片在准备期间发生变化，请重新检查')
            plan = dict(title=_text(config['title']), requestId=str(uuid.uuid4()), source=origin, images=pics,
                        projectId=config.get('projectId') or project_id(name), projectName=name,
                        createProject=not config.get('projectId'), projectIdentity=binding,
                        reference=clip, payload=preview['payload'])
            _save(stage / 'plan.json', plan)
            (stage / 'prompt.md').write_bytes(preview['prompt'].encode())
            stage.rename(path)
        return dict(preview, **self.status(path), referenceBytes=clip['bytes'], frames=clip['frames'])

    def _load(self, path):
        raw = inside(path, 'plan.json').read_bytes()
        plan, digest = json.loads(raw), hashlib.sha256(raw).hexdigest()
        require(str(uuid.UUID(plan['requestId'])) == plan['requestId']
                and re.fullmatch('p-[0-9a-f]{20}', plan['projectId'])
                and _valid_name(plan['projectName']) and _valid_name(plan['title']), '本地计划或项目绑定无效')
        return plan, digest

    def _state(self, path, plan, digest):
        receipt = inside(path, 'receipt.json')
        lock = inside(path, 'submitted.lock')
        state = dict(requestId=plan['requestId'], projectId=plan['projectId'], planSha256=digest)
        if not receipt.exists():
            if lock.exists():
                return dict(state, status='unknown', warning='已有提交锁但缺少回执，先核对原单，不可重发')
            return dict(state, status='prepared')
        saved = json.loads(receipt.read_bytes())
        require(all(saved.get(k) == v for k, v in state.items()), '计划与原单回执不一致，请先核单')
        status = saved['status']
        require(status in REMOTE | {'submitting', 'unknown', 'completed', 'failed'}, '回执状态无法识别')
        state['status'] = status
        if 'types' in saved:
            types = [ref['type'] for ref in plan['payload']['input_references']]
            require(saved['types'] == types, '回执中的参考类型与原计划不一致')
            state['types'] = types
        if 'id' in saved:
            require(video_provider._valid_id(saved['id']), '请核对原始任务编号')
            state['id'] = saved['id']
        for k in ('submittedAt', 'finishedAt', 'videoSha256', 'video', 'warning'):
            if k in saved:
                state[k] = saved[k]
        _usage(state, saved)
        if status == 'completed':
            result = inside(path, 'archive.json')
            if result.is_file():
                item = json.loads(result.read_bytes())
                require(item['planSha256'] == digest and item['videoId'] == str(uuid.uuid5(
                    uuid.UUID(state['requestId']), 'raw')), '归档资产与回执不一致')
                state.update({k: item[k] for k in ('videoId', 'preview', 'promptUrl')})
            else:
                state['status'] = 'archiving'
        return state

    @_safe('回执核对')
    def status(self, run):
        path = self._run(run)
        return self._state(path, *self._load(path))

    def _verify(self, path, digest):
        plan, actual = self._load(path)
        require(digest == actual, '计划摘要已变化，请重新核对预览')
        p = plan['payload']
        require(set(p) == {'model', 'provider', 'duration', 'resolution', 'aspect_ratio', 'generate_audio',
                           'input_references', 'prompt'} and p['model'] == 'happywan'
                and p['provider'] == {'provider_id': 'ali'} and p['aspect_ratio'] in RATIOS
                and p['resolution'] in ('480p', '720p') and type(p['generate_audio']) is bool
                and type(p['duration']) is int and 2 <= p['duration'] <= 45, '提交参数无效')
        require(inside(path, 'prompt.md').read_bytes() == p['prompt'].encode()
                and 0 < len(p['prompt']) <= 25000 and not PRIVATE.search(p['prompt'])
                and not re.search(r'(?i)https?://', p['prompt']), '提示词与已审计划不一致')
        order = []
        for n, pic in enumerate(plan['images'], 1):
            require(re.fullmatch(f'inputs/{n:02d}' + r'\.(png|jpg|webp)', pic['path'])
                    and _valid_name(pic['title']) and pic['kind'] in ('角色', '场景'), '参考图归属或路径无效')
            image = inside(path, pic['path'])
            require(image.stat().st_size <= MAX_IMAGE and sha(image) == pic['sha256'], f'图{n} 在准备后发生变化')
            order.append({'type': 'image_url', 'image_url': {'url': pic['path']}})
        ref = inside(path, 'reference.mp4')
        require(plan['reference']['path'] == ref.name and ref.stat().st_size <= MAX_VIDEO
                and sha(ref) == plan['reference']['sha256'], '无声参考在准备后发生变化')
        order.append({'type': 'video_url', 'video_url': {'url': ref.name}})
        require(order == p['input_references'], '参考顺序与已审计划不一致')
        return plan

    def _gateway(self):
        # The server also runs ordinary Seedance jobs. Never mutate its shared key path.
        provider = video_provider
        module = Path(provider.__file__).resolve()
        require(module == Path(__file__).resolve().with_name('video_provider.py')
                and provider.BASE == 'https://api.globalrouter.com/api/v1'
                and self.workspace == module.parents[2], '请在已配置的漫剧工作区生成')
        use_file = not os.getenv('MANJU_GLOBALROUTER_API_KEY', '').strip()
        if use_file and not provider.KEY_FILE.is_file():
            keys = [p for p in (self.workspace / '项目').glob('*/功能/data/globalrouter.key')
                    if p.is_file() and p.resolve() == p]
            require(len(keys) == 1, '未找到唯一的 GlobalRouter 账户，请先在工作台配置')
            spec = importlib.util.spec_from_file_location(__package__ + '._remix_provider', module)
            provider = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(provider)
            provider.KEY_FILE = keys[0]
        if use_file:
            require(inside(self.workspace, provider.KEY_FILE).is_file(), '请在当前工作区配置 GlobalRouter 账户')
        provider._key()
        return provider

    @_safe('复刻提交')
    def submit(self, run, planSha256):
        path = self._run(run)
        with _exclusive(inside(path.parent, '.submit')):
            plan = self._verify(path, planSha256)
            state = self._state(path, plan, planSha256)
            if state['status'] != 'prepared':
                return state
            for sibling in path.parent.iterdir():
                if sibling != path and RUN_ID.fullmatch(sibling.name) and (
                        (sibling / 'submitted.lock').exists() or (sibling / 'receipt.json').exists()):
                    require(self.status(sibling)['status'] in ('failed', 'completed'), '此草稿还有未决订单，请先续查原单')
            gateway = self._gateway()
            Archive(self.workspace, self.port, plan).inputs(path, plan, planSha256)
            payload = copy.deepcopy(plan['payload'])
            seen = set()
            for ref, item in zip(payload['input_references'], [*plan['images'], plan['reference']], strict=True):
                file = inside(path, item['path'])
                url = _upload(gateway, file, item['sha256'])
                require(url not in seen, '上传地址重复，本次尚未发单')
                seen.add(url)
                ref[ref['type']]['url'] = url
            self._verify(path, planSha256)
            body = dump(payload).encode()
            with inside(path, 'submitted.lock').open('x') as gate:
                gate.write(state['requestId'])
                gate.flush()
                os.fsync(gate.fileno())
            state.update(status='submitting', submittedAt=int(time.time()),
                         types=[ref['type'] for ref in payload['input_references']])
            _save(path / 'receipt.json', state)
            try:
                reply = gateway._json('/videos', body=body, content_type='application/json',
                                      job_id=state['requestId'], timeout=150)
                require(video_provider._valid_id(reply.get('id')), '任务号缺失')
                state.update(id=reply['id'], status='accepted')
                _usage(state, reply)
            except Exception as exc:
                match = re.match(r'GlobalRouter HTTP (\d{3})（[\u4e00-\u9fff]{1,30}）', str(exc))
                if match and match[1] in ('401', '402', '403', '404', '422'):
                    state.update(status='failed', warning=match[0] + '。请核对账户或输入参数。')
                else:
                    message = (match[0] + '。') if match else ''
                    state.update(status='unknown', warning=message + '提交未确认，先按请求号核对原单，不可重发')
            _save(path / 'receipt.json', state)
            return state

    @_safe('复刻续查或归档')
    def poll(self, run, wait=0):
        path = self._run(run)
        with _exclusive(inside(path, '.poll')):
            plan, digest = self._load(path)
            state = self._state(path, plan, digest)
            if state['status'] not in REMOTE | {'archiving'}:
                return state
            require(video_provider._valid_id(state.get('id')), '缺少原始任务号，先核实原单')
            if state['status'] in REMOTE:
                gateway = self._gateway()
                deadline = time.monotonic() + wait
                while state['status'] != 'downloading':
                    reply = gateway._json('/videos/' + state['id'], timeout=45)
                    require(reply.get('id', state['id']) == state['id'], '远端任务与此版本不符')
                    _usage(state, reply)
                    status = str(reply.get('status', '')).lower()
                    if status in ('failed', 'error', 'canceled', 'cancelled', 'expired', 'rejected'):
                        state.update(status='failed', warning='网关任务未成功，请在原任务中核对原因和费用')
                    elif status in ('completed', 'succeeded', 'done'):
                        state['status'] = 'downloading'
                    elif status in ('pending', 'queued', 'submitted', 'accepted'):
                        state['status'] = 'queued'
                    elif status in ('in_progress', 'processing', 'running'):
                        state['status'] = 'processing'
                    else:
                        raise Problem('网关状态未知，请稍后续查原单')
                    _save(path / 'receipt.json', state)
                    if state['status'] == 'downloading':
                        break
                    left = deadline - time.monotonic()
                    if state['status'] == 'failed' or left <= 0:
                        return state
                    time.sleep(min(15, left))
                _download(gateway, path, plan, state)
            # Recovery after a successful download never needs credentials or another request.
            self._verify(path, digest)
            receipt = json.loads(inside(path, 'receipt.json').read_bytes())
            require(sha(inside(path, 'raw.mp4')) == receipt['videoSha256'], '模型原片与回执不符，请保留当前目录')
            result = Archive(self.workspace, self.port, plan).result(path, plan, receipt)
            _save(path / 'archive.json', dict(result, planSha256=digest))
            return self.status(path)


def _upload(gateway, file, digest):
    # The in-memory bytes we hash are the exact ones handed to the provider.
    mime = {'.jpg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp', '.mp4': 'video/mp4'}[file.suffix]
    data = file.read_bytes()
    require(hashlib.sha256(data).hexdigest() == digest, '待上传素材已变化，请复核计划')
    boundary = 'manju-' + uuid.uuid4().hex
    prefix = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{file.name}"\r\n'
              f'Content-Type: {mime}\r\n\r\n').encode()
    reply = gateway._json('/uploads', body=prefix + data + f'\r\n--{boundary}--\r\n'.encode(),
                          content_type='multipart/form-data; boundary=' + boundary, timeout=180)
    url = reply.get('url')
    parsed = urlsplit(url) if isinstance(url, str) else None
    require(parsed and parsed.scheme == 'https' and parsed.hostname and not parsed.username and not parsed.password,
            '上传未返回有效地址，本次尚未发单')
    return url


def _usage(state, reply):
    data = reply.get('usage')
    if isinstance(data, dict):
        safe = state.setdefault('usage', {})
        for k in ('input_duration', 'output_duration', 'billable_duration', 'cost'):
            if numeric(data.get(k)):
                safe[k] = data[k]
        if data.get('currency') in ('CNY', 'USD', 'RMB'):
            safe['currency'] = data['currency']


def _download(gateway, path, plan, state):
    raw, pending = inside(path, 'raw.mp4'), inside(path, 'result.partial.mp4')
    if not raw.exists():
        with tempfile.TemporaryDirectory(dir=path) as tmp:
            file = Path(tmp) / 'result.mp4'
            gateway._download(state['id'], file)
            os.replace(file, pending)
        require(pending.stat().st_size <= 128 * 1024**2, '模型原片超过 128 MiB 归档上限，请检查下载件')
        info, p = _video(pending), plan['payload']
        require(abs(info['duration'] - p['duration']) <= .51
                and abs(info['width'] / info['height'] / RATIOS[p['aspect_ratio']] - 1) < .05,
                '模型原片的时长或画幅异常，已保留下载件，请勿重发')
        media.probe(pending, 'video')
        media._run('ffmpeg', ['-nostdin', '-xerror', *MOV, str(pending), '-map', '0:V:0', '-map', '0:a?',
                              '-f', 'null', '-'], 180)
        notes = []
        if abs(state.get('usage', {}).get('input_duration', 0) - p['duration']) > .51:
            notes.append('回执缺少匹配的参考时长，请复核实际画面。')
        if info['audio'] != p['generate_audio']:
            notes.append('原片实际音轨与请求设置不一致。')
        if notes:
            state['warning'] = ''.join(notes)
        state.update(video=info, videoSha256=sha(pending))
        _save(path / 'receipt.json', state)
        os.link(pending, raw)
        pending.unlink()
    require(state.get('videoSha256') == sha(raw), '已有其他模型原片，停止覆盖')
    state.update(status='completed', finishedAt=int(time.time()))
    _save(path / 'receipt.json', state)
