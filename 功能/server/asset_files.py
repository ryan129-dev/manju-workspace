"""Import a local image, video or UTF-8 script into its own media bundle."""
import hashlib
import json
import tempfile
import uuid
from pathlib import Path

from .media import image_suffix, make_poster, probe
from .store import IMAGE_TYPES, Problem, require


def import_file(store, name, kind, request_id, stream, length):
    require(isinstance(name, str) and name.strip() and len(name) <= 512, '请提供有效的文件名')
    require(kind in (*IMAGE_TYPES, 'video', '剧本'), '请选择有效的资产分类')
    try:
        asset_id = str(uuid.UUID(request_id)) if request_id else str(uuid.uuid4())
    except (ValueError, TypeError, AttributeError):
        raise Problem('无效的导入编号') from None
    limit = {'video':128, '剧本':2}.get(kind, 20)
    if not 0 < length <= limit * 1024 * 1024:
        raise Problem(f'文件为空或超过单个文件 {limit} MB 的限制', 413)
    directory = store.root / '资产' / '本地导入'
    require(directory.resolve().is_relative_to(store.root.resolve() / '资产') and not directory.parent.is_symlink(),
            '导入目录需要位于当前项目的资产目录')
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory, prefix='.upload-') as tmp:
        bundle = Path(tmp) / 'bundle'
        bundle.mkdir()
        path = bundle / 'upload'
        digest = hashlib.sha256()
        with path.open('wb') as output:
            remaining = length
            while remaining:
                chunk = stream.read(min(remaining, 1024 * 1024))
                require(chunk, '文件传输中断，请重试')
                output.write(chunk)
                digest.update(chunk)
                remaining -= len(chunk)
        base = '/api/media/' + asset_id
        asset = {'id':asset_id, 'url':base, 'title':Path(name).stem.strip()[:180] or '未命名资产',
                 'type':kind, 'tags':[], 'desc':'', 'image':base,
                 'importSignature':[name, kind, digest.hexdigest()]}
        poster = None
        if kind == '剧本':
            require(Path(name).suffix.lower() in ('.md', '.txt'), '剧本支持 TXT 和 Markdown')
            try:
                content = path.read_text(encoding='utf-8-sig')
            except UnicodeError:
                raise Problem('请使用 UTF-8 编码的剧本文件') from None
            require(content.strip() and '\0' not in content, '请输入有效的剧本文本')
            filename = 'script' + Path(name).suffix.lower()
            asset['image'] = ''
        elif kind == 'video':
            asset.update(probe(path, 'video'))
            filename = 'video.mp4'
            poster = 'poster.jpg'
            make_poster(path, bundle / poster)
            asset['image'] = base + '/poster'
        else:
            with path.open('rb') as source:
                filename = 'image' + image_suffix(source.read(32))
            asset.update(probe(path, 'image'))
        path.rename(bundle / filename)
        (bundle / 'meta.json').write_text(json.dumps(asset, ensure_ascii=False, indent=2), encoding='utf-8')
        return store.install_import(asset, bundle, filename, poster)
