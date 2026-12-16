"""Image-to-video through GlobalRouter's public upload, tasks and content APIs."""
from __future__ import annotations

import http.client
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
from typing import NamedTuple
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4

from .media import probe


PROVIDER = "GlobalRouter · Seedance 2.0"
MODEL = "doubao-seedance-2.0"
PROFILE_SD25 = "gr-seedance-2.5"
MAX_REFERENCE_IMAGES = 30
BASE = "https://api.globalrouter.com/api/v1"
KEY_FILE = Path(__file__).resolve().parents[1] / "data" / "globalrouter.key"
KEY_HINT = "为漫剧服务设置 MANJU_GLOBALROUTER_API_KEY，或将专用 Key 写入 功能/data/globalrouter.key。"
MAX_VIDEO_BYTES = 256 * 1024 * 1024
DOWNLOAD_SECONDS = 180
TRANSCODE_SECONDS = 180
SUPPORTED_RATIOS = {"16:9", "9:16", "1:1", "4:3", "3:4", "21:9"}


class VideoRoute(NamedTuple):
    model: str
    name: str
    resolution: str
    max_seconds: int
    generate_audio: bool


LEGACY_ROUTE = VideoRoute(MODEL, PROVIDER, "720p", 15, False)
SD25_ROUTE = VideoRoute("doubao-seedance-2.5", "GlobalRouter · Seedance 2.5", "480p", 30, True)


def _route(profile):
    if profile is None:
        return LEGACY_ROUTE
    if profile == PROFILE_SD25:
        return SD25_ROUTE
    raise RuntimeError("视频生成档位无法识别，请检查项目配置。")


class VideoProvider:
    """Keep the workspace path, never cache credentials between requests."""
    def __init__(self, key_file):
        self.key_file = key_file

    def capability(self, profile=None):
        return capability(profile, key_file=self.key_file)

    def submit(self, job, refs):
        return submit(job, refs, key_file=self.key_file)

    def poll(self, remote_id, job, output_dir):
        return poll(remote_id, job, output_dir, key_file=self.key_file)


def _key(key_file=None):
    key_file = KEY_FILE if key_file is None else key_file
    key = (os.getenv("MANJU_GLOBALROUTER_API_KEY") or "").strip()
    if not key and key_file.is_file():
        try:
            key = key_file.read_text(encoding="utf-8").strip()
        except OSError:
            raise RuntimeError("无法读取漫剧专用 GlobalRouter 配置。") from None
    if not key or not key.isascii() or any(c.isspace() for c in key):
        raise RuntimeError(KEY_HINT)
    return key


class _ArtifactRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.get_method() != "GET" or urlsplit(newurl).scheme != "https":
            raise RuntimeError("视频网关返回不受支持的重定向。")
        redirect = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirect and urlsplit(req.full_url).netloc != urlsplit(newurl).netloc:
            redirect.remove_header("Authorization")
        return redirect


def _request(path, *, body=None, content_type=None, job_id=None, timeout=90, key_file=None):
    headers = {"Authorization": "Bearer " + _key(key_file), "Accept": "*/*"}
    if content_type:
        headers["Content-Type"] = content_type
    if job_id:
        headers["Idempotency-Key"] = job_id
    request = Request(BASE + path, data=body, headers=headers)
    try:
        return build_opener(_ArtifactRedirect()).open(request, timeout=timeout)
    except HTTPError as exc:
        status = exc.code
        try:
            error = json.loads(exc.read(65536)).get("error") or {}
            code = error.get("code") if isinstance(error, dict) else None
        except (ValueError, AttributeError, OSError):
            code = None
        finally:
            exc.close()
        extra = " · " + code if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", code) else ""
        hints = {401: "凭证无效", 403: "凭证没有所需权限", 402: "账户可用额度不足",
                 404: "未找到模型、任务或成片", 422: "模型不接受当前参数或参考图", 429: "请求受限，请稍后再试"}
        message = f"GlobalRouter HTTP {status}（{hints.get(status, '请求未成功')}）{extra}"
        if status in (408, 425, 429) or status >= 500:
            raise ConnectionError(message) from None
        raise RuntimeError(message) from None
    except (URLError, OSError, http.client.HTTPException):
        raise ConnectionError("暂时无法连接 GlobalRouter，请检查服务网络。") from None


def _json(path, **kwargs):
    try:
        with _request(path, **kwargs) as response:
            raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise RuntimeError("视频网关的 JSON 回执过大。")
            record = json.loads(raw)
    except ValueError:
        raise RuntimeError("视频网关回执不是有效 JSON。") from None
    except ConnectionError:
        raise
    except (OSError, http.client.HTTPException):
        raise ConnectionError("视频网关回执暂时无法读取。") from None
    if not isinstance(record, dict):
        raise RuntimeError("视频网关回执格式不正确。")
    return record


def capability(profile=None, *, key_file=None):
    route = _route(profile)
    info = {"provider": route.name, "videoProfile": profile}
    if profile == PROFILE_SD25:
        info["maxReferenceImages"] = MAX_REFERENCE_IMAGES
    try:
        result = _json("/videos/models", timeout=6, key_file=key_file)
        models = result.get("data") or []
        if not any(isinstance(m, dict) and m.get("id") == route.model for m in models):
            raise RuntimeError(f"当前账号的视频模型列表没有 {route.model}。")
        inputs = "首帧或多图参考，生成同步声音" if profile == PROFILE_SD25 else "首帧生视频"
        detail = f"已核对视频模型目录。{inputs}，{route.resolution}，4–{route.max_seconds} 秒。"
        return {**info, "available": True, "detail": detail}
    except (RuntimeError, OSError) as exc:
        return {**info, "available": False, "detail": str(exc)}


def _upload(path, *, key_file=None):
    try:
        with Path(path).open("rb") as src:
            raw = src.read(20 * 1024 * 1024 + 1)
    except OSError:
        raise RuntimeError("无法读取镜头的输入图片。") from None
    if len(raw) > 20 * 1024 * 1024:
        raise RuntimeError("输入图片超过单次上传的 20 MB 限制。")
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        ext, media = "png", "image/png"
    elif raw.startswith(b"\xff\xd8\xff"):
        ext, media = "jpg", "image/jpeg"
    elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        ext, media = "webp", "image/webp"
    else:
        raise RuntimeError("输入图片需要是 PNG、JPEG 或 WebP。")
    boundary = "manju-" + uuid4().hex
    fields = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="frame.{ext}"\r\n'
              f"Content-Type: {media}\r\n\r\n").encode()
    record = _json("/uploads", key_file=key_file, body=fields + raw + f"\r\n--{boundary}--\r\n".encode(),
                   content_type="multipart/form-data; boundary=" + boundary)
    url = record.get("url")
    if not isinstance(url, str) or urlsplit(url).scheme != "https" or not urlsplit(url).hostname:
        raise RuntimeError("上传图片后没有取得有效的 HTTPS 素材链接。")
    return url


def _valid_id(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,180}", value) is not None


def _seconds(job, max_seconds):
    try:
        value = float(job["duration"])
    except (ValueError, TypeError, KeyError):
        value = 0
    if not 0 < value <= max_seconds:
        raise RuntimeError(f"Seedance 镜头时长必须大于 0 且不超过 {max_seconds} 秒。")
    return max(4, math.ceil(value))


def submit(job, refs: list[Path], *, key_file=None) -> str:
    route = _route(job.get("videoProfile"))
    prompt = str(job.get("submittedPrompt") or job.get("prompt") or "").strip()
    if not prompt or not _valid_id(job.get("id")):
        raise RuntimeError("视频任务需要有效的本地任务编号与动作提示词。")
    reference_mode = job.get("videoInputMode") == "reference"
    if reference_mode:
        if route != SD25_ROUTE or not 1 <= len(refs) <= MAX_REFERENCE_IMAGES:
            raise RuntimeError(f"Seedance 2.5 多图参考需要 1 至 {MAX_REFERENCE_IMAGES} 张输入图片。")
    elif len(refs) != 1:
        raise RuntimeError("请为此次图生视频选定一张关键帧作为首帧。")
    ratio = str(job.get("ratio") or "16:9").replace("∶", ":").replace("：", ":")
    if ratio not in SUPPORTED_RATIOS:
        raise RuntimeError("当前画幅不在 Seedance 支持范围内。")
    duration = _seconds(job, route.max_seconds)
    _key(key_file)
    payload = {"model": route.model, "provider": {"provider_id": "doubao"}, "prompt": prompt,
               "aspect_ratio": ratio, "resolution": route.resolution, "duration": duration,
               "generate_audio": route.generate_audio}
    if reference_mode:
        payload["provider"]["options"] = {"doubao": {"omni_reference_task_type": "reference", "output_format": "mp4"}}
        payload["input_references"] = [{"type": "image_url", "image_url": {"url": _upload(path, key_file=key_file)}} for path in refs]
    else:
        # Seedance 2.5 takes its output aspect ratio from a supplied first frame.
        if route == SD25_ROUTE:
            payload["aspect_ratio"] = "adaptive"
        payload["frame_images"] = [{"type": "image_url", "frame_type": "first_frame",
                                    "image_url": {"url": _upload(refs[0], key_file=key_file)}}]
    receipt = _json("/videos", key_file=key_file, body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                    content_type="application/json", job_id=job["id"])
    if not _valid_id(receipt.get("id")):
        raise RuntimeError("GlobalRouter 提交回执缺少有效任务编号，请在网关核对提交结果。")
    # Save the actual wire settings before polling. Never persist the signed upload URLs.
    job["videoParameters"] = {
        "model": payload["model"], "provider": payload["provider"]["provider_id"],
        "duration": payload["duration"], "ratio": payload["aspect_ratio"],
        "resolution": payload["resolution"], "audio": payload["generate_audio"],
        "mode": "reference" if reference_mode else "first_frame",
    }
    return receipt["id"]


def _download(remote_id, path, *, key_file=None):
    deadline = time.monotonic() + DOWNLOAD_SECONDS
    with _request(f"/videos/{remote_id}/content", timeout=30, key_file=key_file) as response, path.open("wb") as out:
        length = response.headers.get("Content-Length")
        expected = int(length) if length and length.isdecimal() else None
        if expected is not None and expected > MAX_VIDEO_BYTES:
            raise RuntimeError("成片超过单次下载大小上限。")
        total = 0
        # read1 yields after one network read, so a trickling server cannot reset the total deadline.
        read = getattr(response, "read1", response.read)
        while True:
            try:
                block = read(1024 * 1024)
            except (OSError, http.client.HTTPException):
                raise ConnectionError("成片下载中断，稍后将继续获取同一任务。") from None
            if time.monotonic() >= deadline:
                raise ConnectionError("成片下载超时，稍后将继续获取同一任务。")
            if not block:
                break
            total += len(block)
            if total > MAX_VIDEO_BYTES:
                raise RuntimeError("成片超过单次下载大小上限。")
            out.write(block)
        if expected is not None and total != expected:
            raise ConnectionError("成片传输不完整，稍后将继续获取同一任务。")


def _browser_video(path):
    with path.open("rb") as source:
        if source.read(12)[4:8] != b"ftyp":
            raise RuntimeError("云端返回的文件不是可识别的 MP4。")
    source_args = ["-protocol_whitelist", "file,pipe", "-f", "mov", "-i", str(path)]
    ffprobe = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"
    try:
        fields = "stream=codec_type,codec_name,pix_fmt:stream_disposition=attached_pic"
        info = subprocess.run([ffprobe, "-v", "error", *source_args, "-show_entries", fields, "-of", "json"],
                              capture_output=True, check=True, stdin=subprocess.DEVNULL, timeout=30)
        streams = json.loads(info.stdout)["streams"]
        picture = next(s for s in streams if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic"))
        audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    except FileNotFoundError:
        raise RuntimeError("需要本机 ffprobe 校验下载的视频文件。") from None
    except (subprocess.SubprocessError, ValueError, StopIteration, TypeError, KeyError):
        raise RuntimeError("下载的成片缺少可读取的视频轨道。") from None

    codec = picture.get("codec_name")
    keep_picture = codec == "h264" and picture.get("pix_fmt") in ("yuv420p", "yuvj420p")
    if keep_picture and (audio is None or audio.get("codec_name") == "aac"):
        return path, codec
    output = path.with_name("browser.mp4")
    encode = ["-c:v", "copy"] if keep_picture else [
        "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-preset", "veryfast", "-crf", "18"]
    ffmpeg = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
    try:
        subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-xerror", "-err_detect", "explode", *source_args,
                        "-map", "0:V:0", "-map", "0:a:0?", *encode, "-c:a", "aac", "-b:a", "160k",
                        "-movflags", "+faststart", "-abort_on", "empty_output", str(output)],
                       capture_output=True, check=True, stdin=subprocess.DEVNULL, timeout=TRANSCODE_SECONDS)
    except FileNotFoundError:
        raise RuntimeError("需要本机 FFmpeg 转换视频编码。") from None
    except subprocess.TimeoutExpired:
        raise RuntimeError("视频转为浏览器可播的 H.264 MP4 超时。") from None
    except subprocess.CalledProcessError:
        raise RuntimeError("无法将云端成片解码并转为 H.264 MP4。") from None
    return output, codec


def _save_video(remote_id, output_dir, *, key_file=None):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / (remote_id + ".mp4")
    with tempfile.TemporaryDirectory(dir=output_dir) as work:
        downloaded = Path(work) / "clip.mp4"
        _download(remote_id, downloaded, key_file=key_file)
        path, source_codec = _browser_video(downloaded)
        try:
            info = probe(path, "video")
        except ValueError as exc:
            raise RuntimeError(f"下载的成片未通过解码校验：{exc}") from None
        path.replace(target)
    return {"file": target, "sourceCodec": source_codec, "transcoded": path != downloaded,
            "outputSize": f"{info['width']}x{info['height']}", "duration": info['duration']}


def poll(remote_id, job, output_dir, *, key_file=None):
    if not _valid_id(remote_id):
        raise RuntimeError("视频任务编号无效。")
    record = _json(f"/videos/{remote_id}", key_file=key_file)
    state = str(record.get("status") or "").lower()
    if state in {"pending", "queued", "processing", "in_progress", "running"}:
        return None
    if state not in {"completed", "succeeded", "done"}:
        error = record.get("error")
        code = error.get("code") if isinstance(error, dict) else None
        code = code if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", code) else None
        status = state if re.fullmatch(r"[a-z_]{1,30}", state) else "未知"
        raise RuntimeError(f"GlobalRouter 视频任务未完成（{status}），任务号 {remote_id}" + (f"，错误码 {code}" if code else ""))
    route = _route(job.get("videoProfile"))
    return {**_save_video(remote_id, output_dir, key_file=key_file), "model": record.get("model") or route.model,
            "requestedDuration": _seconds(job, route.max_seconds), "provider": route.name}
