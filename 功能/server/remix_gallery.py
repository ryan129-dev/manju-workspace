"""Read the creative workbench's 三视图 category without importing its writable store."""
from contextlib import closing
import re
import sqlite3
from pathlib import Path

from .media import image_suffix
from .store import Problem


_ID = re.compile(r'[A-Za-z0-9_-]{1,128}')
_ASSETS = """
    SELECT id, title, image_path, width, height, created_at, source_group
    FROM assets
    WHERE EXISTS (
        SELECT 1 FROM json_each(CASE WHEN json_valid(tags_json) THEN tags_json ELSE '[]' END)
        WHERE value = '三视图' AND typeof(key) = 'integer'
    )
"""


class RemixGallery:
    def __init__(self, root=None):
        self.root = (Path(root) if root else Path.home() / '创作工作区').resolve()
        self.db = self.root / '功能/data/studio.db'

    def _rows(self, condition='', args=()):
        # Never initialise/migrate the other workspace or create WAL sidecars.
        # When its writer is active, read the committed WAL as well as the main file.
        wal = self.db.with_name('studio.db-wal')
        shm = self.db.with_name('studio.db-shm')
        try:
            if not self.db.is_file() or self.db.resolve() != self.db:
                raise Problem('找不到创作工作区的资产库，请检查本机目录。', 503)
            active = wal.exists() and shm.exists()
            uri = self.db.as_uri() + ('?mode=ro' if active else '?mode=ro&immutable=1')
            with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
                db.row_factory = sqlite3.Row
                rows = db.execute(_ASSETS + condition, args).fetchall()
            if not active and wal.exists() and wal.stat().st_size:
                raise Problem('创作工作区正在同步资产，请稍后重试。', 503)
            return rows
        except (sqlite3.Error, OSError) as exc:
            raise Problem('创作工作区的资产库暂时无法读取，请稍后重试。', 503) from exc

    def _image(self, row):
        if not _ID.fullmatch(row['id'] or ''):
            return None
        path = self.root / row['image_path']
        if not path.is_relative_to(self.root / '资产'):
            return None
        suffix = path.suffix.lower()
        if suffix not in {'.png', '.jpg', '.jpeg', '.webp'}:
            return None
        try:
            if path.resolve(strict=True) != path or not path.is_file():
                return None
            with path.open('rb') as stream:
                if image_suffix(stream.read(16)) == ('.jpg' if suffix == '.jpeg' else suffix):
                    return path
        except (OSError, RuntimeError, ValueError):
            pass
        return None

    def path(self, asset_id):
        # Recheck the category and file after selection, including previously listed IDs.
        if isinstance(asset_id, str) and _ID.fullmatch(asset_id):
            rows = self._rows(' AND id = ?', (asset_id,))
            image = self._image(rows[0]) if rows else None
            if image:
                return image
        raise Problem('这张三视图已移除或无法读取，请重新选择。', 404)

    def list(self, query='', offset=0, limit=24):
        try:
            offset, limit = max(0, int(offset)), min(48, max(1, int(limit)))
        except (TypeError, ValueError, OverflowError) as exc:
            raise Problem('三视图分页参数无效。') from exc
        if not isinstance(query, str) or len(query) > 128:
            raise Problem('请输入 128 字以内的搜索词。')
        query = query.strip()
        search = """ AND instr(lower(title || ' ' || tags_json || ' ' || source_group ||
                                   ' ' || id || ' ' || prompt), lower(?)) > 0""" if query else ''
        rows = self._rows(search + ' ORDER BY created_at DESC, rowid DESC', (query,) if query else ())
        items, total = [], 0
        for row in rows:
            if not self._image(row):
                continue
            if offset <= total < offset + limit:
                url = '/api/remix/gallery/' + row['id']
                items.append({
                    'id': row['id'], 'title': row['title'] or '未命名三视图',
                    'url': url, 'thumbUrl': url + '/thumb',
                    'width': row['width'], 'height': row['height'],
                    'createdAt': row['created_at'], 'sourceGroup': row['source_group'],
                })
            total += 1
        return {'items': items, 'total': total, 'offset': offset, 'limit': limit}
