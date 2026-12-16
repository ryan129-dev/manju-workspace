"""Workspace observations kept separately from model definitions and video records."""
from datetime import datetime, timezone
import re
import unicodedata

from .skill_library import PRIVATE
from .store import Problem, require


NOTE_ID = re.compile(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}', re.I)
MODEL = re.compile(r'(?:gr|flova|local):[A-Za-z0-9_.-]{1,140}')
FIELDS = {'model', 'status', 'text', 'source'}
# Notes contain short observations only. Do not copy provider JSON, signed URLs
# or credentials into the workspace, including through the optional source label.
UNSAFE = re.compile(
    r'[{}]|//|\b(?:www\.|mailto:|data:|javascript:)|\b(?:sk-|ghp_|github_pat_)[\w-]{6,}'
    r'|\bBearer\s+\S+|(?:api[ _-]?key|token|password|secret|cookie|authorization|密钥|密码|令牌)'
    r'["\']?\s*[:=]|[\w.+-]+@[\w.-]+\.[a-z]{2,}|[\ud800-\udfff]', re.I | re.ASCII)


def _exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='model_notes'").fetchone()


def listing(store):
    with store.connect() as db:
        if not _exists(db):
            return {'notes': []}
        rows = db.execute('SELECT id, model, status, text, source, createdAt FROM model_notes '
                          'ORDER BY createdAt DESC, rowid DESC')
        return {'notes': [dict(row) for row in rows]}


def save(store, note_id, body):
    require(NOTE_ID.fullmatch(note_id), '笔记编号须为 UUID')
    note_id = note_id.lower()
    require(set(body) == FIELDS and all(isinstance(v, str) for v in body.values()), '请按规定填写笔记字段')
    require(MODEL.fullmatch(body['model']), '请使用有效的平台和模型编号')
    require(body['status'] in ('verified', 'limited', 'pending'), '请选择笔记的实测状态')
    require(body['text'].strip() and len(body['text']) <= 500, '笔记内容须为 1–500 字')
    require(len(body['source']) <= 120, '来源简写最多 120 字')
    for value in body.values():
        value = unicodedata.normalize('NFKC', value)
        require(not PRIVATE.search(value) and not UNSAFE.search(value),
                '请只填写简短观察和来源，移除链接、私密信息或接口回执')
    with store.connect(write=True) as db:
        db.execute('''CREATE TABLE IF NOT EXISTS model_notes(
            id TEXT PRIMARY KEY, model TEXT NOT NULL, status TEXT NOT NULL,
            text TEXT NOT NULL, source TEXT NOT NULL, createdAt TEXT NOT NULL)''')
        prior = db.execute('SELECT * FROM model_notes WHERE id=?', (note_id,)).fetchone()
        if prior:
            if any(prior[field] != body[field] for field in FIELDS):
                raise Problem('此编号已有不同内容的笔记，原记录已保留', 409)
            return {'note': dict(prior)}
        note = {'id': note_id, **body, 'createdAt': datetime.now(timezone.utc).isoformat(timespec='microseconds')}
        db.execute('INSERT INTO model_notes(id, model, status, text, source, createdAt) '
                   'VALUES (:id, :model, :status, :text, :source, :createdAt)', note)
        return {'note': note}


def delete(store, note_id, body):
    require(NOTE_ID.fullmatch(note_id), '笔记编号须为 UUID')
    require(not body, '删除单条笔记只接受空对象')
    with store.connect(write=True) as db:
        if not _exists(db) or not db.execute('DELETE FROM model_notes WHERE id=?', (note_id.lower(),)).rowcount:
            raise Problem('找不到这条实测笔记', 404)
    return {'deleted': True}
