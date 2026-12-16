"""Local media validation and first-frame extraction for project assets."""
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading


IMAGE_FORMATS = {".png": ("png_pipe", "png"), ".jpg": ("jpeg_pipe", "mjpeg"), ".webp": ("webp_pipe", "webp")}


def image_suffix(raw: bytes) -> str:
    """Identify accepted image formats by their actual bytes, independent of filename."""
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if raw.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if len(raw) >= 16 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP" and raw[12:16] in (b"VP8 ", b"VP8L", b"VP8X"):
        return ".webp"
    raise ValueError("图片格式无法识别，请上传 PNG、JPEG 或 WebP 文件")


def _run(tool, args, timeout):
    executable = shutil.which(tool) or f"/opt/homebrew/bin/{tool}"
    try:
        result = subprocess.run([executable, "-v", "error", *args], capture_output=True, check=True,
                                timeout=timeout, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        raise RuntimeError(f"本机缺少 {tool}，无法处理媒体文件") from None
    except subprocess.TimeoutExpired:
        raise ValueError(f"{tool} 处理超时，请检查媒体文件是否完整或缩短视频") from None
    except subprocess.CalledProcessError:
        raise ValueError(f"{tool} 无法读取或解码此文件，请检查媒体格式和文件完整性") from None
    return result.stdout


def _input(path, kind):
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError("找不到媒体文件")
    size = path.stat().st_size
    if size < 12:
        raise ValueError("媒体文件为空或内容不完整")
    with path.open("rb") as file:
        header = file.read(32)
        if kind == "video":
            if len(header) < 16 or header[4:8] != b"ftyp" or header[8:12] == b"qt  ":
                raise ValueError("视频需要使用 MP4 容器和 H.264 编码")
            demuxer, codec = "mov", "h264"
        elif kind == "image":
            suffix = image_suffix(header)
            demuxer, codec = IMAGE_FORMATS[suffix]
            file.seek(-12, os.SEEK_END)
            tail = file.read()
            if suffix == ".png" and not tail.endswith(b"IEND\xaeB\x60\x82"):
                raise ValueError("PNG 文件缺少结束块，请重新导入完整图片")
            if suffix == ".jpg" and not tail.endswith(b"\xff\xd9"):
                raise ValueError("JPEG 文件缺少结束标记，请重新导入完整图片")
            if suffix == ".webp" and size < 8 + int.from_bytes(header[4:8], "little"):
                raise ValueError("WebP 文件长度不足，请重新导入完整图片")
        else:
            raise ValueError("媒体类型需为 image 或 video")
    # Pin the demuxer as well as the protocols. A mislabeled file must never become a playlist.
    return ["-protocol_whitelist", "file,pipe", "-f", demuxer, "-i", str(path)], codec


def reference_jpeg(path):
    source, _ = _input(path, "image")
    return _run("ffmpeg", ["-nostdin", "-xerror", *source, "-frames:v", "1", "-an", "-sn",
                           "-vf", "scale=w='min(2048,iw)':h='min(2048,ih)':force_original_aspect_ratio=decrease",
                           "-c:v", "mjpeg", "-q:v", "3", "-f", "image2pipe", "pipe:1"], 45)


_thumbnail_slots = threading.BoundedSemaphore(3)


def thumbnail(path, cache):
    stat = path.stat()
    key = hashlib.sha256(f'{path}:{stat.st_mtime_ns}:{stat.st_size}'.encode()).hexdigest()
    cache.mkdir(parents=True, exist_ok=True)
    output = cache / (key + '.jpg')
    if output.is_file():
        return output
    with _thumbnail_slots:
        if not output.is_file():
            source, _ = _input(path, "image")
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                frame = Path(tmp) / "preview.jpg"
                _run("ffmpeg", ["-nostdin", "-threads", "1", *source, "-frames:v", "1",
                                "-vf", "scale=w='min(480,iw)':h='min(480,ih)':force_original_aspect_ratio=decrease",
                                "-threads", "1", "-q:v", "4", str(frame)], 40)
                frame.replace(output)
    return output


def probe(path, kind) -> dict:
    source, codec = _input(path, kind)
    fields = "stream=index,codec_type,codec_name,width,height,duration,avg_frame_rate,r_frame_rate:stream_disposition=attached_pic:format=duration"
    raw = _run("ffprobe", [*source, "-show_entries", fields, "-of", "json"], 30)
    try:
        info = json.loads(raw)
        stream = next(s for s in info["streams"] if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic"))
        width, height = int(stream["width"]), int(stream["height"])
        if min(width, height) <= 0:
            raise ValueError
    except (ValueError, TypeError, KeyError, StopIteration):
        raise ValueError("媒体中没有可读取的画面尺寸或视频轨道") from None
    if stream.get("codec_name") != codec:
        raise ValueError("视频需要 H.264 编码的 MP4 文件" if kind == "video" else "图片文件标识与编码格式不符")
    options = ["-nostdin", "-xerror", "-err_detect", "explode", *source, "-map", f"0:{stream['index']}", "-an", "-sn"]
    if kind == "image":
        options += ["-frames:v", "1"]
    _run("ffmpeg", [*options, "-abort_on", "empty_output", "-f", "null", "-"], 180 if kind == "video" else 30)
    result = {"width": width, "height": height}
    if kind == "video":
        # Prefer the video stream's own duration; an audio tail may extend the container.
        for candidate in (stream.get("duration"), info.get("format", {}).get("duration")):
            try:
                duration = float(candidate)
            except (ValueError, TypeError):
                continue
            if math.isfinite(duration) and duration > 0:
                result["duration"] = duration
                break
        if "duration" not in result:
            raise ValueError("视频缺少有效的播放时长")
        for candidate in (stream.get("avg_frame_rate"), stream.get("r_frame_rate")):
            try:
                fps = float(Fraction(candidate))
            except (TypeError, ValueError, ZeroDivisionError, OverflowError):
                continue
            if math.isfinite(fps) and fps > 0:
                result["fps"] = fps
                break
    return result


def make_poster(video, out: Path) -> None:
    source, _ = _input(video, "video")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as folder:
        frame = Path(folder) / "first.jpg"
        # 'V' excludes attached covers. FFmpeg chooses the first decoded video frame.
        _run("ffmpeg", ["-nostdin", "-xerror", "-err_detect", "explode", *source, "-map", "0:V:0",
                        "-frames:v", "1", "-an", "-sn", "-q:v", "2", "-abort_on", "empty_output", str(frame)], 45)
        if not frame.is_file() or frame.stat().st_size == 0:
            raise ValueError("视频没有可提取的第一帧")
        frame.replace(out)
