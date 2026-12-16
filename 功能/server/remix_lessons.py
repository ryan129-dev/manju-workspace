"""User-reviewed remix notes and portable, uninstalled Skill drafts."""
from datetime import datetime, timezone
import hashlib
import html
import io
import json
import os
from pathlib import Path
import re
import tempfile
import unicodedata
import zipfile

from .model_notes import UNSAFE
from .skill_library import PRIVATE
from .store import Problem, dump, numeric, require


_ID = re.compile('[0-9a-f]{32}')
_FIELDS = {
    'title': ('标题', 160), 'observation': ('片中观察', 2000), 'method': ('可复用方法', 4000),
    'scope': ('适用条件', 1200), 'limit': ('失效情形', 1200),
}


def _text(value, label, limit):
    require(isinstance(value, str) and value.strip() and len(value) <= limit,
            f'请填写{label}，最多 {limit} 字。')
    normalized = unicodedata.normalize('NFKC', value)
    require(not PRIVATE.search(normalized) and not UNSAFE.search(normalized)
            and not re.search(r'[\x7f-\x9f\ufffe\uffff]', normalized),
            '请移除密钥、链接、本机路径或接口回执，再保存复盘。')
    return value.strip()


def _validate(body, evidence):
    require(isinstance(body, dict) and body.get('approved') is True, '请先确认满意的结果版本。')
    require(body.get('kind') in ('experience', 'skill'), '请选择保存经验或制作 Skill 草稿。')
    fields = {k: _text(body.get(k), label, limit) for k, (label, limit) in _FIELDS.items()}
    require(isinstance(evidence, dict), '缺少结果片证据。')
    refs = {}
    for field in ('flowId', 'projectId', 'videoId'):
        value = _text(evidence.get(field), '证据编号', 140)
        require(re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.:-]*', value), '结果片编号无效。')
        refs[field] = value
    second, duration = evidence.get('second'), evidence.get('duration')
    require(numeric(second) and numeric(duration) and 0 <= second < duration, '时间点须在结果片内。')
    refs.update(title=_text(evidence.get('title'), '结果片名称', 500), second=second, duration=duration)
    content = dict(**fields, kind=body['kind'], approved=True, evidence=refs)
    # Retrying the same observation on the same version shouldn't duplicate it.
    key = hashlib.sha256(dump(content).encode()).hexdigest()[:32]
    return dict(id=key, **content)


def _draft(item):
    slug = 'manju-remix-' + item['id'][:12]
    evidence = item['evidence']
    title = ' '.join(item['title'].split())
    scope = ' '.join(item['scope'].split())
    summary = scope[:160] + ('…' if len(scope) > 160 else '')
    description = f'视频复刻时尝试「{title}」。适用条件为{summary}'.replace('<', '＜').replace('>', '＞')

    # Quote multi-line notes so their formatting cannot add new document sections.
    def note(key):
        return '\n'.join('> ' + html.escape(line, quote=False) for line in item[key].splitlines())

    text = f"""---
name: {slug}
description: {json.dumps(description, ensure_ascii=False)}
---

# {html.escape(title, quote=False)}

## 适用时机

{note('scope')}

## 可复用方法

{note('method')}

## 失效情形

{note('limit')}

遇到上述情况，先调整方案，保留原写法作对照。

## 本案证据

回看《{html.escape(' '.join(evidence['title'].split()), quote=False)}》第 {evidence['second']} 秒，片长 {evidence['duration']} 秒。

{note('observation')}

本机复刻流程 `{evidence['flowId']}`，项目 `{evidence['projectId']}`，视频 `{evidence['videoId']}`。
用户已认可本版效果。单次观察尚不能说明效果由该方法造成。

## 跨题试验（待验证）

换一个题材，先写下观众应当看到或听到的变化。在相同限制下保留原方案，另写一版只改上述方法。
隐去版本名后对照两稿，指出哪一镜支持判断。再试一次上面的失效情形。
有成片时回看画面并听原声，记录具体秒点。只有文字时把结论限定在试写，跨题失效时仅保留本案记录。
"""
    return slug, text


class RemixLessons:
    def __init__(self, workspace):
        self.folder = Path(workspace).resolve() / '功能/data/remix-lessons'

    def _check_folder(self):
        if self.folder.resolve() != self.folder or (self.folder.exists() and not self.folder.is_dir()):
            raise Problem('本地复盘目录不可用，请检查目录位置。', 503)

    def _read(self, key):
        if not isinstance(key, str) or not _ID.fullmatch(key):
            return None
        path = self.folder / (key + '.json')
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 96 * 1024:
                return None
            saved = json.loads(path.read_text('utf-8'))
            item = _validate(saved, saved.get('evidence') if isinstance(saved, dict) else None)
            if item['id'] != key:
                return None
            created = datetime.fromisoformat(saved['createdAt'])
            return {**item, 'createdAt': created.isoformat()}
        except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
            return None

    def listing(self):
        self._check_folder()
        items = [item for path in self.folder.glob('*.json') if (item := self._read(path.stem))]
        return {'items': sorted(items, key=lambda row: row['createdAt'], reverse=True)}

    def save(self, body, evidence):
        item = _validate(body, evidence)
        self._check_folder()
        self.folder.mkdir(parents=True, exist_ok=True)
        key = item['id']
        path = self.folder / (key + '.json')
        item['createdAt'] = datetime.now(timezone.utc).isoformat()
        # Publish each complete note once. A duplicate cannot replace the original.
        with tempfile.NamedTemporaryFile(dir=self.folder, mode='w', encoding='utf-8') as handle:
            handle.write(dump(item))
            handle.flush()
            try:
                os.link(handle.name, path)
            except FileExistsError:
                existing = self._read(key)
                if existing:
                    return existing
                raise Problem('同名复盘记录无法核验，已保留原文件。', 409) from None
        return item

    def download(self, key):
        self._check_folder()
        item = self._read(key)
        if not item or item['kind'] != 'skill':
            raise Problem('找不到可下载的 Skill 草稿。', 404)
        slug, text = _draft(item)
        output = io.BytesIO()
        with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as package:
            package.writestr(slug + '/SKILL.md', text)
        return output.getvalue()
