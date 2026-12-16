"""One local rea-video analysis at a time. Never modify a project's official shots."""
import hashlib
import json
import logging
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time

from .store import Problem, numeric, require


CLI = Path.home() / '.local/bin/rea-video'
MODEL = Path.home() / '.cache/rea-video/models/face_detection_yunet_2023mar.onnx'
MODEL_HASH = '8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4'
OPTIONS = ('--lang', 'zh', '--no-vlm', '--no-stems', '--no-asr', '--no-speakers',
           '--no-ocr', '--no-packaging', '--no-moments')


def decompose(source, output):
    require(CLI.is_file() and os.access(CLI, os.X_OK), '未找到本机 rea-video，请检查安装。')
    # YuNet would otherwise be downloaded automatically. Only use a verified local copy.
    model = MODEL.read_bytes() if MODEL.is_file() else b''
    require(hashlib.sha256(model).hexdigest() == MODEL_HASH, '离线人脸模型缺失或损坏，请检查 rea-video 安装。')
    work = output.parent
    (work / MODEL.name).write_bytes(model)
    env = dict(PATH=os.environ['PATH'], HOME=str(work), REA_VIDEO_HOME=str(work),
               REA_VIDEO_MODELS=str(work), LANG='en_US.UTF-8', PYTHONUTF8='1')
    subprocess.run([str(CLI), 'decompose', str(source), '-o', str(output), *OPTIONS],
                   cwd=work, env=env, check=True, timeout=1800, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def frame_file(output, number):
    # Never follow file paths supplied by the browser or embedded in a report.
    path = output / 'shots' / f'shot_{number:03d}_first.jpg'
    if path.resolve() != path or not path.is_file() or not path.stat().st_size:
        raise Problem('找不到这张反拆关键帧。', 404)
    return path


def read_shots(output):
    report = output / 'breakdown.json'
    try:
        if report.resolve() != report:
            raise ValueError
        records = json.loads(report.read_text(encoding='utf-8'))['shots']
        shots = []
        for number, record in enumerate(records, 1):
            start, end = record['start'], record['end']
            if (record['id'] != f'shot_{number:03d}' or not numeric(start) or not numeric(end)
                    or not 0 <= start < end or (shots and start < shots[-1]['end'])):
                raise ValueError
            frame_file(output, number)
            shots.append({'number': number, 'start': start, 'end': end})
        if not shots:
            raise ValueError
        return shots
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        raise Problem('反拆报告或关键帧不完整，请检查项目的「制作/反拆分镜」目录。', 422) from exc


class VideoBreakdown:
    def __init__(self, library):
        self.library = library
        self.lock = threading.Lock()
        self.active = None
        self.errors = {}

    def paths(self, key, aid):
        root = self.library.root_for(key)
        videos = self.library.index(key, root)['content']['videos']
        if not any(video['id'] == aid for video in videos):
            raise Problem('找不到项目中的视频。', 404)
        source = self.library.media(key, aid, None)
        stat = source.stat()
        version = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, OPTIONS)
        digest = hashlib.sha256(repr(version).encode()).hexdigest()[:16]
        output = root / '制作/反拆分镜' / f'{aid}-{digest}'
        require(output.resolve() == output, '反拆结果必须保存在本项目内。')
        return source, output

    def frame(self, key, aid, number):
        _, output = self.paths(key, aid)
        return frame_file(output, number)

    def status(self, key, aid, submit=False):
        source, output = self.paths(key, aid)
        with self.lock:
            if output.exists():
                try:
                    return {'status': 'succeeded', 'shots': read_shots(output)}
                except Problem:
                    if not submit or self.active:
                        raise
                    # Keep the incomplete local report intact for manual recovery.
                    try:
                        output.rename(output.with_name(f'{output.name}-待修复-{time.time_ns()}'))
                    except OSError as exc:
                        raise Problem('原反拆报告不完整且无法备份，请检查项目目录权限。', 422) from exc
            if self.active == output:
                return {'status': 'running', 'elapsed': int(time.monotonic() - self.started)}
            if not submit:
                if output in self.errors:
                    return {'status': 'failed', 'error': self.errors[output]}
                return {'status': 'idle'}
            if self.active:
                raise Problem('本机正在反拆另一条视频，请稍后重试。', 409)
            self.active = output
            self.started = time.monotonic()
            self.errors.pop(output, None)
            threading.Thread(target=self.run, args=(key, aid, source, output),
                             name='rea-video', daemon=True).start()
            return {'status': 'running', 'elapsed': 0}

    def run(self, key, aid, source, output):
        error = ''
        try:
            output.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=output.parent, prefix='.rea-') as tmp:
                bundle = Path(tmp) / 'result'
                decompose(source, bundle)
                read_shots(bundle)
                require(self.paths(key, aid) == (source, output), '反拆时原片已变化，请重新选择视频。')
                bundle.rename(output)
        except Problem as exc:
            error = str(exc)
        except subprocess.TimeoutExpired:
            error = '本机反拆超过 30 分钟，请检查原片时长。'
        except Exception:
            logging.exception('本机反拆失败 %s', aid)
            error = '本机反拆失败，请检查视频、rea-video 安装及磁盘空间。'
        finally:
            with self.lock:
                if error:
                    self.errors[output] = error
                self.active = None
