"""Import a public video or a verified local copy. All analysis stays on this Mac."""
import hashlib
import http.client
import ipaddress
import json
import math
from pathlib import Path
import re
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import time
from urllib.parse import parse_qs, quote, urljoin, urlsplit

from .media import _run, image_suffix, reference_jpeg
from .video_breakdown import MODEL, MODEL_HASH

MAX_BYTES = 512 * 1024**2
MAX_SECONDS = 180
_WORKSPACE = Path(__file__).resolve().parents[2]
_DOUYIN = {'douyin.com', 'www.douyin.com', 'm.douyin.com', 'iesdouyin.com', 'www.iesdouyin.com'}
_UPLOAD = '请补传有权使用的本地原片（MP4 或 MOV）。'


def _parse(url):
    try:
        part = urlsplit(url)
        host = part.hostname
        if (part.scheme not in ('http', 'https') or not host or part.username is not None
                or part.password is not None or part.port not in (None, 80 if part.scheme == 'http' else 443)
                or len(url) > 8192 or re.search(r'[\x00-\x20\\\x7f]', url) or '%' in host
                or not host.isascii() or not re.fullmatch(r'[a-z0-9.:-]+', host)):
            raise ValueError
        return part
    except ValueError:
        raise ValueError('只支持不含账号密码的公开 HTTP 或 HTTPS 视频链接。') from None


def _url(text):
    if not isinstance(text, str) or len(text) > 12288:
        raise ValueError('请输入一条视频链接。')
    text = text.strip()
    if re.fullmatch(r'https?://\S+', text, re.I) and len(re.findall('https?://', text, re.I)) == 1:
        return text
    links = re.findall(r'https?://[^\s<>“”"\u3000-\u9fff，。]+', text, re.I)
    if len(links) != 1:
        raise ValueError('一次只能分析一条视频链接，请粘贴单条作品地址。')
    return links[0]


def _canonical(part):
    if part.hostname not in _DOUYIN:
        return ''
    ids = set(parse_qs(part.query, keep_blank_values=True).get('modal_id', ()))
    found = re.fullmatch(r'/(?:share/)?video/([0-9]{15,22})/?', part.path)
    if found:
        ids.add(found[1])
    if len(ids) != 1 or not re.fullmatch(r'[0-9]{15,22}', next(iter(ids))):
        raise ValueError('未找到唯一的抖音作品编号，请提供单条作品链接或本地原片。')
    return 'https://www.douyin.com/video/' + ids.pop()


def canonical_link(text):
    """Only stable work URLs can be saved. Never persist temporary download links."""
    return _canonical(_parse(_url(text)))


def _sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as fh:
        while block := fh.read(1024**2):
            digest.update(block)
    return digest.hexdigest()


def _within(folder, name, limit):
    if isinstance(name, str):
        path = folder / name
        if (path.is_relative_to(folder) and path.resolve() == path and path.is_file()
                and 0 < path.stat().st_size <= limit):
            return path
    raise ValueError('本地素材缺失或路径无效。')


def _archives(root, drafts=False):
    pattern = '功能/data/remix/*/state.json' if drafts else '项目/*/制作/复刻运行/*/spec.json'
    for doc in root.glob(pattern):
        if drafts and not re.fullmatch('[a-f0-9]{32}', doc.parent.name):
            continue
        try:
            folder = doc.parent
            obj = json.loads(_within(folder, doc.name, 2**21).read_text('utf-8'))
            if drafts:
                digest = obj['analysis']['sha256']
                obj = dict(link=obj['link'], source='source.mp4', sourceSha256=digest)
            if not re.fullmatch('[a-f0-9]{64}', obj['sourceSha256']):
                continue
            src = _within(folder, obj['source'], MAX_BYTES)
            if src.suffix.lower() not in {'.mov', '.mp4'}:
                continue
            if not drafts and (folder/'check/source.json').exists():
                check = json.loads(_within(folder, 'check/source.json', 65536).read_text('utf-8'))
                if check['sha256'] != obj['sourceSha256'] or check.get('url') != obj.get('link'):
                    continue
            yield folder, src, obj
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
            continue


def _copy_work(root, url, dest):
    for drafts in (False, True):
        for _, src, obj in _archives(root, drafts):
            if obj.get('link') != url:
                continue
            shutil.copyfile(src, dest)
            if _sha(dest) == obj['sourceSha256']:
                return dict(origin='archive', url=url, sourceId=url.rsplit('/', 1)[-1])
    raise ValueError('已识别抖音作品 ' + url.rsplit('/', 1)[-1] +
                     '，本地没有匹配的完整原片。工作台不会读取浏览器登录信息。' + _UPLOAD)


def _matching_spec(root, digest):
    for folder, src, spec in _archives(root):
        if (spec['sourceSha256'] == digest and not spec.get('start') and not spec.get('seconds')
                and isinstance(spec.get('cast'), list) and isinstance(spec.get('scene'), dict)
                and isinstance(spec.get('timeline'), list) and _sha(src) == digest):
            return folder, spec
    return None, {}


def _still(folder, row):
    path = _within(folder, row['image'], 20 * 1024**2)
    with path.open('rb') as stream:
        ext = image_suffix(stream.read(32))
    if path.suffix.lower() != ext and not (ext == '.jpg' and path.suffix.lower() == '.jpeg'):
        raise ValueError('归档图片格式与扩展名不符。')
    return path, ext


def copy_spec_assets(sha256, workspace, out):
    """Re-use only the stills paired with this exact source in an existing project."""
    root = Path(workspace or _WORKSPACE).resolve()
    folder, spec = _matching_spec(root, sha256)
    if not folder:
        return {}
    try:
        files = [_still(folder, row) for row in [*spec['cast'], spec['scene']]]
    except (ValueError, OSError, KeyError, TypeError):
        return {}
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    names = []
    for index, (src, ext) in enumerate(files, 1):
        name = f'reference-{index:02d}{ext}'
        with (out/name).open('xb') as dst, src.open('rb') as data:
            shutil.copyfileobj(data, dst)
        names.append(name)
    return {'cast': names[:-1], 'scene': names[-1]}


def _endpoint(host, port):
    # Validate *all* answers. Pin the actual socket to an answer, including on redirects.
    records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    if not records:
        raise ValueError('无法解析视频地址。')
    for family, _, _, _, address in records:
        ip = ipaddress.ip_address(address[0])
        if (not ip.is_global or ip.is_multicast or ip.is_reserved
                or (family == socket.AF_INET6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo))):
            raise ValueError('仅可从公网地址导入视频，本地文件请直接上传。')
    return records[0]


def _connection(part):
    secure = part.scheme == 'https'
    port = 443 if secure else 80
    family, kind, proto, _, address = _endpoint(part.hostname, port)
    # Supply a connected socket so HTTPConnection cannot resolve the hostname a second time.
    conn = http.client.HTTPConnection(part.hostname, port=port, timeout=12)
    sock = socket.socket(family, kind, proto)
    try:
        sock.settimeout(12)
        sock.connect(address)
        if secure:
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=part.hostname)
        conn.sock = sock
        return conn
    except BaseException:
        sock.close()
        raise


def _fetch(url, root, dest):
    deadline = time.monotonic() + 100
    for _ in range(5):
        part = _parse(url)
        work = _canonical(part)
        if work:
            return _copy_work(root, work, dest)
        path = quote(part.path or '/', safe="/%:@!$&'()*+,;=-._~")
        if part.query:
            path += '?' + quote(part.query, safe="/?%:@!$&'()*+,;=-._~")
        conn = _connection(part)
        try:
            conn.request('GET', path, headers={'Host': part.netloc, 'Accept': 'video/*, application/octet-stream',
                                               'Connection': 'close', 'User-Agent': 'ManjuStudio/1'})
            with conn.getresponse() as response:
                if response.status in (301, 302, 303, 307, 308):
                    url = urljoin(url, response.getheader('Location', ''))
                    if part.scheme == 'https' and _parse(url).scheme != 'https':
                        raise ValueError('链接跳转到未加密地址，已停止读取。' + _UPLOAD)
                    continue
                if (response.status != 200 or response.getheader('Content-Encoding', 'identity') != 'identity'
                        or response.getheader('Content-Type', '').lower().startswith('text/')):
                    raise ValueError('链接指向网页、受限内容或非完整视频。' + _UPLOAD)
                size = response.length
                if size is not None and size > MAX_BYTES:
                    raise ValueError('原片超过 512 MB，请先截取所需片段。')
                total = 0
                with dest.open('wb') as fh:
                    while block := response.read1(1024**2):
                        total += len(block)
                        if total > MAX_BYTES:
                            raise ValueError('原片超过 512 MB，请先截取所需片段。')
                        if time.monotonic() > deadline:
                            raise TimeoutError
                        fh.write(block)
                if size is not None and total != size:
                    raise ValueError('下载中断，未取得完整原片。' + _UPLOAD)
                _metadata(_source(dest))
                return dict(origin='direct', url='', sourceId='')
        finally:
            conn.close()
    raise ValueError('链接跳转过多。' + _UPLOAD)


def import_link(link, workspace, target):
    """Download anonymously. No cookies, proxy, netrc, credentials or logged query strings."""
    root = Path(workspace or _WORKSPACE).resolve()
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() or target.is_symlink():
        raise ValueError('已有原片，请新建复刻草稿。')
    try:
        with tempfile.TemporaryDirectory(dir=target.parent) as temporary:
            path = Path(temporary)/'source.mp4'
            info = _fetch(_url(link), root, path)
            path.rename(target)
            return info
    except (OSError, UnicodeError, http.client.HTTPException):
        raise ValueError('无法读取公开直链，请检查链接是否过期或需要登录。' + _UPLOAD) from None


def _source(path):
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError('原片不存在、为空或超过 512 MB。')
    with path.open('rb') as stream:
        if stream.read(12)[4:8] not in (b'ftyp', b'moov', b'wide', b'mdat'):
            raise ValueError('链接或文件不是完整的 MP4 / MOV 视频。' + _UPLOAD)
    # A playlist, image sequence or external MOV data reference is never an input.
    return ['-protocol_whitelist', 'file,pipe', '-f', 'mov', '-enable_drefs', '0', '-i', str(path.resolve())]


def _metadata(source):
    fields = ('stream=codec_type,codec_name,width,height,duration,avg_frame_rate:'
              'stream_side_data=rotation:stream_disposition=attached_pic:format=duration')
    info = json.loads(_run('ffprobe', [*source, '-show_entries', fields, '-of', 'json'], 30))
    try:
        streams = info['streams']
        video = next(s for s in streams if s['codec_type'] == 'video' and not s.get('disposition', {}).get('attached_pic'))
        w, h = int(video['width']), int(video['height'])
        if any(r.get('rotation', 0) % 180 == 90 for r in video.get('side_data_list', [])):
            w, h = h, w
        duration = float(video.get('duration') or info['format']['duration'])
        if min(w, h) < 16 or max(w, h) > 8192 or w*h > 36_000_000 or not math.isfinite(duration) or duration <= 0:
            raise ValueError
    except (KeyError, TypeError, ValueError, StopIteration):
        raise ValueError('没有可用的画面轨道，或视频尺寸、时长无效。') from None
    if duration > MAX_SECONDS:
        raise ValueError('本地分析支持 180 秒以内的短片，请截取需要复刻的片段。')
    return dict(width=w, height=h, duration=duration, codec=video['codec_name'], fps=video.get('avg_frame_rate', ''),
                hasAudio=any(s['codec_type'] == 'audio' for s in streams))


def _decode(source, meta, temp):
    duration = str(meta['duration'])
    scale = "scale=w='min(960,iw)':h='min(960,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2"
    outputs = ['-map', '0:V:0', '-map', '0:a:0?', '-t', duration, '-map_metadata', '-1', '-map_chapters', '-1',
               '-vf', 'fps=30:round=up,' + scale, '-c:v', 'libx264', '-threads', '4', '-preset', 'veryfast',
               '-crf', '20', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-ac', '2', '-movflags', '+faststart',
               str(temp/'preview.mp4')]
    if meta['hasAudio']:
        outputs.extend(['-map', '0:a:0', '-t', duration, '-ac', '1', '-ar', '44100', '-c:a', 'pcm_s16le',
                        '-map_metadata', '-1', str(temp/'sound.wav')])
    # Bound the sample count even if the container claims the wrong frame rate.
    rate = min(4, 240 / meta['duration'])
    filters = (f"fps={rate:.8f}:start_time=0:round=up,{scale},select='gte(scene,0)',"
               "metadata=mode=print:key=lavfi.scene_score:file=-")
    outputs.extend(['-map', '0:V:0', '-t', duration, '-an', '-vf', filters, '-frames:v', '241',
                    '-q:v', '3', str(temp/'%04d.jpg')])
    raw = _run('ffmpeg', ['-nostdin', '-xerror', '-threads', '4', *source, *outputs], 300)
    scores = [float(n) for n in re.findall(rb'lavfi.scene_score=([\d.]+)', raw)]
    samples = [(round(i/rate, 3), score, temp/f'{i+1:04d}.jpg') for i, score in enumerate(scores)
               if i/rate < meta['duration'] and (temp/f'{i+1:04d}.jpg').is_file()]
    if not samples or not (temp/'preview.mp4').is_file() or samples[-1][0] + 2/rate < meta['duration']:
        raise ValueError('抽帧不完整，请检查原片是否损坏。')
    return samples


_build_lock = threading.Lock()
_native_dir = None


def _engine():
    global _native_dir
    with _build_lock:
        if _native_dir is None:
            folder = tempfile.TemporaryDirectory(prefix='manju-remix-')
            work = Path(folder.name)
            source = Path(__file__).with_name('native')/'remix_analysis.swift'
            try:
                subprocess.run(['/usr/bin/swiftc', '-module-cache-path', work/'modules', source, '-o', work/'inspect'],
                               capture_output=True, check=True, timeout=100)
            except (OSError, subprocess.SubprocessError):
                folder.cleanup()
                raise
            _native_dir = folder
        return Path(_native_dir.name)/'inspect'


def _inspect(kind, paths):
    try:
        result = subprocess.run([_engine(), kind, *paths], capture_output=True, check=True, timeout=120)
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def _visual(paths):
    results = _inspect('frames', paths)
    if any('faces' in r or 'people' in r for r in results):
        return results
    python = Path.home()/'.local/share/rea-video/venv/bin/python'
    script = Path(__file__).with_name('native')/'remix_yunet.py'
    try:
        if python.is_file() and MODEL.is_file() and _sha(MODEL) == MODEL_HASH:
            result = subprocess.run([python, '-I', '-B', script, MODEL, *paths],
                                    capture_output=True, check=True, timeout=60)
            return [dict(r, **face) for r, face in zip(results or [{}]*len(paths), json.loads(result.stdout))]
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return results


def _sound(wav, has_audio):
    if not has_audio:
        return dict(speech='no', music='no', evidence='原片没有音轨。',
                    voiceAdvice='无台词依据。有对白需求时再补写配音。', bgmAdvice='可保持静音，或按画面另配原创音乐。')
    windows = _inspect('sound', [wav])
    if not windows:
        return dict(speech='unknown', music='unknown', evidence='有音轨，本机未取得足够的分类结果。',
                    voiceAdvice='试听原声，核对台词和口型。', bgmAdvice='试听音乐起止及音效后再选配乐。')
    speech = [r['start'] for r in windows if any(v >= 0.42 and ('speech' in k or k in {'narration', 'conversation'})
                                                for k, v in r['labels'].items())]
    music = [r['start'] for r in windows if r['labels'].get('music', 0) >= 0.42]
    silent = all(r['labels'].get('silence', 0) > 0.7 for r in windows)
    def detected(hits):
        return 'yes' if hits else ('no' if silent else 'unknown')
    def count(hits):
        return f'检出 {len(hits)} 段（首段约 {hits[0]:g} 秒）' if hits else '未检出'
    evidence = f'本机声音分类共 {len(windows)} 个重叠片段，语音{count(speech)}，音乐{count(music)}。'
    if silent:
        evidence += '各段均接近静音。'
    return dict(speech=detected(speech), music=detected(music), evidence=evidence,
                voiceAdvice='疑有对白。逐句确认说话人、台词和口型，再决定新配音。' if speech
                else '暂无明确语音，先不加对白。请试听短句、喊声和画外音。',
                bgmAdvice='疑有配乐。可按原片起落重配原创音乐，为台词和音效留出空间。' if music
                else '未检测到明显配乐，试听环境声后决定是否加入 BGM。')


def _breaks(samples, duration):
    # Scene-change scores are frame differences, never proof of a physical location.
    starts = [0.0, duration]
    for t, delta, _ in sorted(samples, key=lambda row: -row[1]):
        if len(starts) >= 25 or delta < 0.27:
            break
        if min(abs(t - prev) for prev in starts) >= 0.65:
            starts.append(t)
    # Add a few intermediate views in long continuous takes.
    while len(starts) < 25:
        starts.sort()
        gap, a = max((b-a, a) for a, b in zip(starts, starts[1:]))
        if gap <= 4:
            break
        starts.append(round(a + gap/2, 3))
    return sorted(starts)[:-1]


_LOCATIONS = [
    ('竹林', 'bamboo'), ('树林', 'forest woodland woods'), ('雪地', 'snow glacier'), ('山地', 'mountain cliff hill'),
    ('沙滩', 'beach'), ('海边', 'ocean sea coast'), ('水岸', 'lake river waterfall pond'),
    ('道路', 'road street highway bridge'), ('城市', 'city cityscape skyscraper'),
    ('田野', 'meadow field grassland'), ('花园', 'garden flower'), ('舞台', 'stage concert'),
    ('厨房', 'kitchen'), ('卧室', 'bedroom'), ('客厅', 'living_room'), ('办公室', 'office'),
    ('建筑', 'architecture building house'), ('户外', 'outdoor outdoors'), ('室内', 'indoor indoors'),
]


def _location(row):
    labels = set(row.get('labels', []))
    return next((name for name, tags in _LOCATIONS if labels.intersection(tags.split())), '')


def _subjects(row):
    return max(row.get('faces', 0), row.get('people', 0), int('people' in row.get('labels', [])))


def _side(center):
    return '画左' if center < .36 else '画右' if center > .64 else '画面中部'


def _beat_text(views):
    people = max(_subjects(r) for _, _, r in views)
    if people > 1:
        return f'保留原片 {people} 人同框时的间距和视线，换位时动作接续。'
    if people:
        sides = [_side(row['centers'][0]) for _, _, row in views if row.get('centers')]
        if sides and sides[0] != sides[-1]:
            return f'按原片保留从{sides[0]}到{sides[-1]}的构图变化，视线随动作衔接。'
        if any(r.get('faceHeight', 0) >= .4 for _, _, r in views):
            return '近景保留脸部的景别、视线和表情变化。'
        return f'跟随原片人物在{sides[0] if sides else "画面中"}的动作与视线变化。'
    return '保持原片构图、机位变化和段内节奏。'


def _scene_timestamp(samples, temp):
    # A stored reference may be a new design. Only label it with a timestamp when
    # exactly one sampled source frame closely matches its downscaled luminance.
    def luminance(name):
        return _run('ffmpeg', ['-nostdin', '-protocol_whitelist', 'file', '-f', 'image2', '-i', str(temp/name),
                               '-vf', 'scale=32:18:flags=area,format=gray', '-f', 'rawvideo', 'pipe:1'], 20)
    try:
        needle = luminance('scene-01.jpg')
        frames = luminance('%04d.jpg')
    except ValueError:
        return None
    n = 32 * 18
    if len(needle) != n or len(frames) < n * len(samples):
        return None
    hits = [t for i, (t, _, _) in enumerate(samples)
            if sum(abs(x-y) for x, y in zip(needle, frames[i*n:(i+1)*n])) < 2*n]
    return hits[0] if len(hits) == 1 else None


def _picture_plan(samples, duration, temp, folder, spec, notes, tips):
    archived = bool(folder)
    if archived:
        beats = spec['timeline']
        starts = [beat['start'] for beat in beats]
        if (not starts or len(starts) > 180 or starts[0] != 0
                or any(not 0 <= a < b for a, b in zip(starts, starts[1:] + [duration]))):
            raise ValueError('旧版时间轴与原片不一致。')
    else:
        starts = _breaks(samples, duration)
    timeline = []
    for index, (start, end) in enumerate(zip(starts, starts[1:] + [duration])):
        mark, _, image = min(samples, key=lambda row: abs(row[0] - (start + end)/2))
        label = f'beat-{index+1:03d}.jpg'
        shutil.copyfile(image, temp/label)
        timeline.append(dict(start=start, end=end, at=mark, frame=label, text=beats[index]['text'] if archived else ''))
    if archived:
        cast = [{k: c[k] for k in ('name', 'look', 'track')} for c in spec['cast']]
        scene = spec['scene']
        path, _ = _still(folder, scene)
        (temp/'scene-01.jpg').write_bytes(reference_jpeg(path))
        scenes = [dict(name=scene['name'], look=scene['look'], start=0, end=duration, frame='scene-01.jpg')]
        mark = _scene_timestamp(samples, temp)
        if mark is not None:
            scenes[0]['at'] = mark
            notes.append(f'归档场景图与原片约 {mark:g} 秒的抽帧匹配。')
        notes.append(f'原片 SHA-256 与《{folder.parents[2].name}》{folder.name} 相同，已带入旧版换角、场景和节拍。新选角色后请同步改写外貌和动作归属。')
        tips.append('将原片动作分给角色，再用三视图锁定外貌。检查反打或遮挡后的首次露脸，避免两人串位。'
                    if len(cast) > 1 else '角色三视图用于锁定造型，原片决定动作和镜头。特效遮挡结束时核对人物所在位置。')
        tips.append(f'对照「{scene["name"]}」的固定参照物。闪光与环境变色经过后，确认角色仍站在原来的位置。')
        return cast, scenes, timeline

    # Inspect several times per interval, including optional empty views for scene references.
    chosen = sorted(set(min(samples, key=lambda s: abs(s[0] - (beat['start'] + k*(beat['end']-beat['start']))))
                        for beat in timeline for k in (0.16, 0.5, 0.84)))
    results = _visual([s[2] for s in chosen])
    frames = [(s[0], s[2], result) for s, result in zip(chosen, results)] or [(s[0], s[2], {}) for s in chosen]
    peak = max(frames, key=lambda f: _subjects(f[2]))
    total = _subjects(peak[2])
    positions = peak[2].get('centers', [])
    cast = []
    for idx in range(min(total, 6)):
        track = ''
        if idx < len(positions):
            order = f'从左数第 {idx+1} 人' if total > 1 else '出场的人物'
            track = f'约 {peak[0]:g} 秒，{_side(positions[idx])}{order}'
        cast.append(dict(name=f'角色 {idx+1}', look='', track=track))
    if total:
        notes.append(f'约 {peak[0]:g} 秒同框检测到最多 {total} 人。先留 {len(cast)} 个角色位，请核对轮流出场、群演和倒影。')
        tips.append(f'从 {peak[0]:g} 秒的同框画面认人。按动作、服饰和视线追到反打镜头，再填写各自的表演。')
    elif any('faces' in r or 'people' in r for _, _, r in frames):
        notes.append('抽样未检出明确人物。远景、背影或动画人物可能漏检，需要换角时请手动添加。')
    else:
        notes.append('本机人物检测不可用，请根据时间轴预览添加角色。')

    groups = []
    for beat in timeline:
        views = [s for s in frames if beat['start'] <= s[0] < beat['end']]
        views = views or [min(frames, key=lambda f: abs(f[0]-beat['at']))]
        tags = [_location(row) for _, _, row in views if _location(row)]
        tag = max(tags, key=tags.count) if tags else ''
        # Avoid splitting a continuous set merely because a close-up lost the background.
        if (not groups or (tag and tag != groups[-1]['tag'] and groups[-1]['tag']
                           and tag not in ('室内', '户外') and len(groups) < 8)):
            groups.append(dict(start=beat['start'], tag=tag, views=[]))
        group = groups[-1]
        if not group['tag']:
            group['tag'] = tag
        group['end'] = beat['end']
        group['views'].extend(views)
        beat['text'] = _beat_text(views)
    scenes = []
    for i, group in enumerate(groups, 1):
        tag = group['tag']
        point, path, row = min(group['views'], key=lambda r: (_subjects(r[2]), _location(r[2]) != tag))
        name = f'scene-{i:02d}.jpg'
        shutil.copyfile(path, temp/name)
        title = tag or f'场景 {i}'
        if any(s['name'] == title for s in scenes):
            title += f' · 第 {i} 段'
        scenes.append(dict(name=title, look='', start=group['start'], end=group['end'],
                           at=point, frame=name))
    notes.append('时间轴按明显画面变化及长镜补点取样。场景名为本机标签推测，同地不同角度可合并。请检查参考帧是否残留人物。')
    tips.append('优先挑人物离场后的清晰空镜。核对场景地标和主光方向，避免把闪光误认成换景。')
    return cast, scenes, timeline


def analyze(source, out, *, workspace=None, progress=None):
    """Inspect a private source file. All returned media names are relative to out."""
    report = progress or (lambda _: None)
    source = Path(source)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    root = Path(workspace or _WORKSPACE).resolve()
    report('核对原片格式、时长及已有复刻记录')
    inputs = _source(source)
    meta = _metadata(inputs)
    digest = _sha(source)
    folder, spec = _matching_spec(root, digest)
    notes, tips = [], []
    with tempfile.TemporaryDirectory(dir=out) as work:
        temp = Path(work)
        report('生成带原声的本地预览，提取镜头关键帧' if meta['hasAudio'] else '生成本地预览，提取镜头关键帧')
        samples = _decode(inputs, meta, temp)
        report('核对旧版角色、场景和时间轴' if folder else '识别同框人数和场景变化')
        try:
            cast, scenes, timeline = _picture_plan(samples, meta['duration'], temp, folder, spec, notes, tips)
        except (ValueError, OSError, KeyError, TypeError):
            if not folder:
                raise
            folder = None
            notes.append('同源旧版的拆解或场景图缺失，已重新分析。')
            cast, scenes, timeline = _picture_plan(samples, meta['duration'], temp, None, {}, notes, tips)
        report('检查原声音轨中的语音与音乐')
        audio = _sound(temp/'sound.wav', meta['hasAudio'])
        if folder and any(re.search('无台词|无对白', b['text']) for b in timeline):
            audio['voiceAdvice'] = '同源旧版明确不加对白。如沿用该版表演，可保留环境声和动作音效。'
        if audio['music'] == 'yes':
            tips.append('先听原声里音乐的起落位置。重配 BGM 时标记动作和停顿，把对白、重音和结尾留清楚。')
        if _sha(source) != digest:
            raise ValueError('分析期间原片发生变化，请重新导入。')
        for path in [temp/'preview.mp4', *temp.glob('beat-*.jpg'), *temp.glob('scene-*.jpg')]:
            path.replace(out/path.name)
    return dict(**meta, sha256=digest, preview='preview.mp4', cast=cast, scenes=scenes, timeline=timeline,
                method='同源归档拆解与本地音轨分析' if folder else '本机抽帧与音画检测 · 待核对',
                notes=notes, tips=tips, audio=audio)
