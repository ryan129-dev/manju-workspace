"""Single-image jobs submitted to the comic studio’s private local image engine."""
import base64
import http.client
import json
import math
import atexit
import sys
import threading
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile

from .media import reference_jpeg
from .generation_prompt import submitted_prompt


PROVIDER = "漫剧生图服务"
SIZES = ((1536, 1024), (1024, 1024), (1024, 1536), (864, 1536))
MAX_REFERENCE = 8_000_000
MAX_IMAGE = 128 * 1024 * 1024
PNG = b"\x89PNG\r\n\x1a\n"


ROOT = Path(__file__).resolve().parents[2]


class ImageProvider:
    """Lazily run one private image engine per workspace."""
    def __init__(self, root):
        self.root = root
        self._lock = threading.Lock()
        self._engine = None
        self._port = None
        self._closed = False

    def capability(self):
        return capability(engine=self)

    def submit(self, job, refs):
        return submit(job, refs, engine=self)

    def poll(self, remote_id, job, output_dir):
        return poll(remote_id, job, output_dir, engine=self)

    def port(self):
        with self._lock:
            if self._closed:
                raise ConnectionError('工作区服务已经关闭')
            if self._engine is not None and self._engine.poll() is None:
                return self._port
            script = Path(__file__).with_name('manju_image_engine.py')
            process = subprocess.Popen([sys.executable, '-B', str(script), str(self.root)],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            line = process.stdout.readline().strip()
            process.stdout.close()
            if not line.isdecimal() or not 0 < int(line) <= 65535:
                process.stdin.close()
                process.wait()
                raise ConnectionError('漫剧独立生图服务启动失败')
            self._engine = process
            self._port = int(line)
            return self._port

    def close(self):
        with self._lock:
            self._closed = True
            if self._engine is not None:
                self._engine.stdin.close()
                self._engine.wait()


_default = ImageProvider(ROOT)


def _engine_port():
    return _default.port()


@atexit.register
def close_engine():
    _default.close()


def _safe_message(value):
    message = re.sub(r"(?i)(Bearer\s+|sk-)[A-Za-z0-9._-]+", "[已隐藏]", str(value))
    message = re.sub(r"(?i)data:image/[^,]+,[A-Za-z0-9+/=]+", "[参考图]", message)
    return " ".join(message.split())[:400]


def _request(path, payload=None, *, image=False, timeout=20, engine=None):
    conn = http.client.HTTPConnection('127.0.0.1', engine.port() if engine else _engine_port(), timeout=timeout)
    submitting = payload is not None
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if submitting else None
    try:
        try:
            conn.connect()
        except OSError as exc:
            raise ConnectionError("无法连接本机漫剧生图服务，请检查启动状态与端口") from exc
        try:
            conn.request("POST" if submitting else "GET", path, body=body, headers={"Content-Type":"application/json"})
            response = conn.getresponse()
            if response.status >= 300:
                try:
                    info = json.loads(response.read(65536)).get("error") or response.reason
                except (ValueError, AttributeError):
                    info = response.reason
                message = f"漫剧生图服务 HTTP {response.status}：{_safe_message(info)}"
                if not submitting and (response.status in (408, 429) or response.status >= 500):
                    raise ConnectionError(message)
                raise RuntimeError(message)
            limit = MAX_IMAGE if image else 2_000_000
            raw = response.read(limit + 1)
            if len(raw) > limit:
                raise ValueError("响应数据过大")
            if response.length not in (0, None):
                raise http.client.IncompleteRead(raw, response.length)
            if image:
                return raw
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise ValueError("不是 JSON 对象")
            return result
        except (OSError, http.client.HTTPException, ValueError) as exc:
            if submitting:
                raise RuntimeError("漫剧生图服务提交结果不确定，请到漫剧任务中心核对后再决定是否重试") from exc
            if isinstance(exc, ConnectionError):
                raise
            raise ConnectionError("暂时无法读取漫剧生图服务响应，请稍后继续查询") from exc
    finally:
        conn.close()


def capability(*, engine=None):
    try:
        health = _request("/api/health", timeout=4, engine=engine)
        primary = (health.get("models", {}).get("image") or {}).get("primary")
        if not health.get("ok") or not primary:
            raise RuntimeError("尚未取得漫剧生图模型配置")
        return {"available": True, "provider": PROVIDER, "detail": f"单张生图路由 {primary}，支持 0–3 张参考图。"}
    except (OSError, RuntimeError, ValueError) as exc:
        return {"available": False, "provider": PROVIDER, "detail": str(exc)}


def _ratio(job):
    text = str(job.get("ratio") or "16:9").strip().replace("∶", ":").replace("：", ":")
    if not re.fullmatch(r"[1-9]\d{0,3}:[1-9]\d{0,3}", text):
        raise RuntimeError("请使用 16:9、9:16 或 1:1 等有效画幅")
    w, h = map(int, text.split(":"))
    divisor = math.gcd(w, h)
    return w // divisor, h // divisor


def _reference(path):
    name = path.name
    with Path(path).open("rb") as source:
        raw = source.read(MAX_REFERENCE + 1)
    if len(raw) > MAX_REFERENCE:
        raw = reference_jpeg(path)
        name = path.with_suffix(".jpg").name
        if len(raw) > MAX_REFERENCE:
            raise RuntimeError(f"参考图 {path.name} 压缩后仍超过 8 MB")
    if raw.startswith(PNG):
        mime = "image/png"
    elif raw.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        raise RuntimeError(f"参考图 {path.name} 需为 PNG、JPEG 或 WebP 图片")
    data = base64.b64encode(raw).decode("ascii")
    return {"kind": "upload", "name": name, "dataUrl": f"data:{mime};base64,{data}"}


def _valid_id(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9-]{1,128}", value) is not None


def submit(job, refs: list[Path], *, engine=None) -> str:
    prompt = str(job.get("prompt") or "").strip()
    if not prompt:
        raise RuntimeError("请输入分镜生图提示词")
    if len(refs) > 3:
        raise RuntimeError("漫剧生图服务单次最多接收 3 张参考图，请减少引用")
    w, h = _ratio(job)
    size = min(SIZES, key=lambda pair: abs(math.log((pair[0]/pair[1]) / (w/h))))
    try:
        references = [_reference(Path(ref)) for ref in refs]
    except OSError as exc:
        raise RuntimeError("无法读取本地参考图，请检查引用文件") from exc
    payload = {
        "prompt": job.get("submittedPrompt") or submitted_prompt("image", prompt, f"{w}:{h}"),
        "size": f"{size[0]}x{size[1]}",
        "references": references,
    }
    receipt = _request("/api/jobs", payload, engine=engine)
    if not _valid_id(receipt.get("id")):
        raise RuntimeError("漫剧生图服务提交结果不确定：回执缺少任务编号，请在工作区核对")
    return receipt["id"]


def _save_frame(raw, remote_id, ratio, output_dir):
    if len(raw) < 33 or not raw.startswith(PNG) or raw[12:16] != b"IHDR" or raw[-8:-4] != b"IEND":
        raise RuntimeError("漫剧生图服务成片格式不完整，需要有效的 PNG 图像")
    source_w, source_h = struct.unpack(">II", raw[16:24])
    w, h = ratio
    scale = min(source_w // w, source_h // h)
    width, height = w * scale, h * scale
    if scale == 0:
        raise RuntimeError("图片尺寸不足以容纳请求画幅")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"{remote_id}.png"
    with tempfile.TemporaryDirectory(dir=output_dir) as tmp:
        src = Path(tmp) / "source.png"
        src.write_bytes(raw)
        result = src
        if (width, height) != (source_w, source_h):
            ffmpeg = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
            result = Path(tmp) / "frame.png"
            try:
                subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-i", str(src), "-vf",
                                f"crop={width}:{height}:exact=1", "-frames:v", "1", str(result)],
                               check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=120)
            except (OSError, subprocess.SubprocessError) as exc:
                raise RuntimeError("工作区已有成片，本地画幅处理失败，请检查 FFmpeg") from exc
        result.replace(path)
    return {"file": path, "sourceSize": f"{source_w}x{source_h}", "outputSize": f"{width}x{height}"}


def poll(remote_id, job, output_dir: Path, *, engine=None):
    if not _valid_id(remote_id):
        raise RuntimeError("工作区任务编号无效")
    record = _request(f"/api/jobs/{remote_id}", engine=engine)
    state = record.get("status")
    if state in ("queued", "running"):
        return None
    if state != "completed":
        message = _safe_message(record.get("error") or state or "缺少任务状态")
        if state == "unknown":
            raise RuntimeError(f"工作区生成结果不确定，请核对上游任务 {remote_id}：{message}")
        raise RuntimeError(f"工作区生成未完成（{state or '无状态'}）：{message}")
    asset_id = record.get("assetId")
    if not _valid_id(asset_id):
        raise RuntimeError("工作区任务已完成，回执缺少有效的成片资产编号")
    raw = _request(f"/api/assets/{asset_id}/image", image=True, engine=engine)
    result = _save_frame(raw, remote_id, _ratio(job), output_dir)
    params = record.get("params") or {}
    return {**result, "model": params.get("model") or params.get("acceptedModel") or "",
            "requestedModel": params.get("requestedModel") or "", "modelSource": params.get("modelSource") or "",
            "sourceAssetId": asset_id}
