"""Workspace services and the lifetime of their background workers."""
import base64
import binascii
from contextlib import ExitStack
import io
import os
from pathlib import Path
import tempfile

from .asset_files import import_file
from .enhancement_jobs import EnhancementQueue
from .image_provider import ImageProvider
from .jobs import Worker
from .project_library import ProjectLibrary
from .remix import Remix
from .skill_library import SkillLibrary
from .store import Problem, Store, require
from .video_breakdown import VideoBreakdown
from .video_prompts import VideoPrompts
from .video_provider import VideoProvider

FEATURE = Path(__file__).resolve().parents[1]
DEFAULT_ROOT = FEATURE.parent
SAMPLES = DEFAULT_ROOT / '资产/参考与展示/借雷锁天'
SAMPLE_NAMES = {p.name for p in SAMPLES.glob('*') if p.suffix in ('.webp', '.mp4')}


class Context:
    def __init__(self, root, providers=None, interval=2):
        self.root = Path(root).resolve()
        data = self.root / '功能/data'
        self.video_key_file = data / 'globalrouter.key'
        self.store = Store(data / 'studio.db', self.root, SAMPLES)
        self.library = ProjectLibrary(self.root, SAMPLES)
        self.skills = SkillLibrary(self.library)
        self.prompts = VideoPrompts(self.library, self.store)
        self.breakdowns = VideoBreakdown(self.library)
        self._cleanup = ExitStack()
        if providers is None:
            image = ImageProvider(self.root)
            self._cleanup.callback(image.close)
            providers = {'image': image, 'video': VideoProvider(self.video_key_file)}
        self.providers = providers
        self.worker = Worker(self.store, self.providers, interval)
        self.enhancements = EnhancementQueue(self.store, self.library)
        self.remix = Remix(self)
        self._cleanup.callback(self.remix.close)
        self._started = False
        self._closed = False

    def start_workers(self):
        # Only the CLI owns the workspace lock. Embedded HTTP servers stay passive.
        if self._closed:
            raise RuntimeError('工作区服务已经关闭')
        if self._started:
            return
        try:
            for service in (self.worker, self.enhancements):
                service.start()
                self._cleanup.callback(service.close)
        except BaseException:
            self.close()
            raise
        self._started = True

    def close(self):
        self._closed = True
        self._cleanup.close()

    def import_image(self, body):
        name = body.get('name')
        kind = body.get('type', 'image')
        require(isinstance(name, str) and name.strip() and kind in ('角色', '场景', '道具', 'image'), '请选择图片和资产分类')
        encoded = body.get('data')
        require(isinstance(encoded, str), '缺少图片')
        if encoded.startswith('data:'):
            encoded = encoded.partition(',')[2]
        try:
            image = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise Problem('无效的图片编码') from exc
        import_file(self.store, name, kind, body.get('requestId'), io.BytesIO(image), len(image))
        return self.store.snapshot()

    def save_video_key(self, body):
        key = body.get('apiKey')
        require(isinstance(key, str) and 0 < len(key.strip()) <= 2048 and key.strip().isascii()
                and all(0x20 < ord(c) < 0x7f for c in key.strip()), '请输入有效的漫剧专用 API Key')
        if os.environ.get('MANJU_GLOBALROUTER_API_KEY'):
            raise Problem('视频账户由启动环境变量管理。要切换到账户文件，请先移除该环境变量并重启服务。', 409)
        dest = self.video_key_file
        key = key.strip()
        # Hold the same lock used to enqueue and transition jobs until the atomic replacement completes.
        with self.store.connect(write=True) as db:
            if dest.is_file() and dest.read_text(encoding='utf-8').strip() == key:
                return {'saved': True}
            active = db.execute("""SELECT 1 FROM jobs WHERE kind='video'
                                  AND status IN ('queued','submitting','running') LIMIT 1""").fetchone()
            if active:
                raise Problem('有视频任务正在排队或生成，请等任务结束后再切换视频账户。', 409)
            self._write_video_key(dest, key)
        return {'saved': True}

    @staticmethod
    def _write_video_key(dest, key):
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False, mode='w', encoding='utf-8') as f:
            tmp = Path(f.name)
            try:
                os.fchmod(f.fileno(), 0o600)
                f.write(key + '\n')
                f.flush()
                os.fsync(f.fileno())
            except BaseException:
                tmp.unlink(missing_ok=True)
                raise
        try:
            tmp.replace(dest)
        finally:
            tmp.unlink(missing_ok=True)
