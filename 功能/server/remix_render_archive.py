"""Idempotent, loopback-only archiving of a reviewed remix and its actual inputs."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
from pathlib import Path
import shutil
import tempfile
from urllib.parse import urlencode
import uuid

from . import asset_files, video_prompts
from .project_library import DATABASE, ProjectLibrary, project_id
from .store import Store, dump, require


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def inside(root, name):
    path = root / name
    require(path.is_relative_to(root) and path.resolve() == path, '复刻文件越界或包含链接')
    return path


def project_identity(base, name, key):
    """Bind an explicit selection to the actual project database before any upload."""
    library = ProjectLibrary(base, base / '资产/参考与展示/借雷锁天')
    if key:
        root = library.root_for(key)
        inside(root, DATABASE)
        require(library.index(key, root)['summary']['name'] == name, '目标项目名称已变化，请重新选择')
        return library.identity(root)['database']
    require(not inside(base, '项目/' + name).exists()
            and not any(p['name'] == name for p in library.entries(0)['projects']),
            '归档项目已存在，请选择已有项目或更换项目名')
    return None


def freeze(path, src, digest):
    """No clobber on retry, including after an interrupted project import."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=path.parent) as staged:
            with src.open('rb') as stream:
                shutil.copyfileobj(stream, staged)
            staged.flush()
            require(sha(Path(staged.name)) == digest, '待归档文件已变化')
            try:
                os.link(staged.name, path)
            except FileExistsError:
                pass
    require(not path.is_symlink() and sha(path) == digest, '同名档案已有不同内容，原件已保留')
    return path


class Archive:
    def __init__(self, workspace, port, plan):
        self.base, self.port = workspace, port
        self.name, self.key = plan['projectName'], plan['projectId']
        self.expected = plan['projectIdentity']
        self.token = uuid.UUID(plan['requestId'])
        self.api = '/api/projects/' + self.key
        self.prefix = plan['title'][:40] + '-' + self.token.hex[:10]
        self.folder = Path('复刻') / self.prefix

    def _http(self, path, data=None, *, binary=False, method=None):
        require(path.startswith('/api/'), '归档接口无效')
        client = http.client.HTTPConnection('127.0.0.1', self.port, timeout=240)
        try:
            kind = 'application/octet-stream' if binary else 'application/json'
            client.request(method or ('GET' if data is None else 'POST'), path, data, {'Content-Type': kind})
            response = client.getresponse()
            require(response.status in (200, 201), f'工作台归档返回 HTTP {response.status}，请检查项目权限或已有记录')
            body = response.read()
            return body if binary and data is None else json.loads(body)
        finally:
            client.close()

    def _project(self, run, create):
        library = ProjectLibrary(self.base, self.base / '资产/参考与展示/借雷锁天')
        listing = self._http('/api/projects')
        current = library.root_for(listing['currentId'])
        require(library.identity(current) == self._http('/api/project/identity'), '工作台与当前工作区不匹配')
        roots = library.roots()
        binding = inside(run, 'created-project.json')
        if create and not self.expected and self.key not in roots:
            require(project_id(self.name) == self.key and not any(
                p['name'] == self.name for p in listing['projects']), '项目名冲突，请直接选择已有项目')
            root = inside(self.base, '项目/' + self.name)
            root.parent.mkdir(parents=True, exist_ok=True)
            require(not root.exists(), '同名目录已存在，请选择已有项目或更换项目名')
            # Publish only an empty project, never the workbench's example assets.
            with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
                staged = Path(tmp) / DATABASE
                store = Store(staged, root, library.samples)
                with store.connect(True) as session:
                    body = dict(projectName=self.name, script=dict(title=self.name, text=''),
                                assets=[], shots=[], localProjects=[])
                    session.execute('UPDATE project SET body=? WHERE id=1', (dump(body),))
                # If the client disconnects before payment, retry only against our own database.
                with tempfile.NamedTemporaryFile(dir=run, delete=False) as marker:
                    marker.write(dump(dict(requestId=str(self.token), **library.identity(Path(tmp)))).encode())
                    marker.flush()
                    os.fsync(marker.fileno())
                os.replace(marker.name, binding)
                Path(tmp).rename(root)
            listing = self._http('/api/projects')
        require(self.key != 'main' and any(p['id'] == self.key and p['name'] == self.name
                                          for p in listing['projects']), '目标项目的编号或名称已变化')
        root = library.root_for(self.key)
        expected = self.expected
        if not expected:
            require(binding.is_file(), '已出现同名项目，请先明确选择归档项目')
            marker = json.loads(binding.read_bytes())
            require(marker['requestId'] == str(self.token), '新建项目绑定不匹配')
            expected = marker['database']
        require(library.identity(root)['database'] == expected, '归档项目已更换，请核对归属')
        self.store = Store(inside(root, DATABASE), root, library.samples, initialize=False)
        self.docs = inside(root, '制作' / self.folder)
        return root

    def _asset(self, role, path, name, kind, digest):
        aid = str(uuid.uuid5(self.token, role))
        category = {'video': 'videos', '剧本': 'scripts'}.get(kind, 'images')

        def lookup():
            detail = self._http(self.api)
            require(detail['id'] == self.key and detail['name'] == self.name, '归档项目已变化')
            return next((a for a in detail[category] if a['id'] == aid), None)

        item = lookup()
        if not item:
            if category == 'images':
                # The project-specific HTTP endpoint accepts only scripts and videos.
                with path.open('rb') as file:
                    reply = asset_files.import_file(self.store, name, kind, aid, file, path.stat().st_size)
            else:
                route = self.api + '/assets/file?' + urlencode(dict(type=kind, name=name, requestId=aid))
                raw = path.read_bytes()
                require(hashlib.sha256(raw).hexdigest() == digest, '归档文件已修改')
                reply = self._http(route, raw, binary=True)
            require(reply['id'] == aid, '归档编号不一致')
            item = lookup()
        require(item and item.get('type', kind) == kind and item['title'] == Path(name).stem[:180]
                and hashlib.sha256(self._http(item['url'], binary=True)).hexdigest() == digest,
                '项目资产回读不一致，请检查已有记录')
        if kind == 'video':
            for field in ('posterUrl', 'thumbUrl'):
                require(self._http(item[field], binary=True).startswith(b'\xff\xd8'), '视频封面或缩略图不可读')
        return aid

    def inputs(self, run, plan, digest):
        self._project(run, plan['createProject'])
        freeze(inside(self.docs, 'plan.json'), run / 'plan.json', digest)
        for i, item in enumerate(plan['images'], 1):
            image = freeze(inside(self.docs, item['path']), run / item['path'], item['sha256'])
            name = f"{self.prefix}-图{i}-{item['title']}{image.suffix}"
            self._asset(f'image{i}', image, name, item['kind'], item['sha256'])
        ref = plan['reference']
        freeze(inside(self.docs, ref['path']), run / ref['path'], ref['sha256'])
        prompt_sha = hashlib.sha256(plan['payload']['prompt'].encode()).hexdigest()
        script = freeze(inside(self.docs, 'prompt.md'), run / 'prompt.md', prompt_sha)
        self._asset('script', script, self.prefix + '-生成提示词.md', '剧本', prompt_sha)

    def result(self, run, plan, receipt):
        root = self._project(run, False)
        require(sha(inside(self.docs, 'plan.json')) == receipt['planSha256'], '项目中的提交计划已变化')
        freeze(inside(self.docs, 'receipt.json'), run / 'receipt.json', sha(run / 'receipt.json'))
        p = plan['payload']
        refs = [dict(assetId=str(uuid.uuid5(self.token, f'image{i}')), title=f"图{i} · {img['title']}")
                for i, img in enumerate(plan['images'], 1)]
        refs.append(dict(resourceId='video-' + plan['reference']['sha256'][:24], title='视频1 · 无声动作与运镜参考'))
        record = dict(kind='generated', provider='GlobalRouter', model=p['model'], mode='reference',
                      duration=p['duration'], resolution=p['resolution'], ratio=p['aspect_ratio'],
                      audio=p['generate_audio'], prompt=p['prompt'], taskId=receipt['id'], refs=refs,
                      evidence=[str(self.folder / f) for f in ('prompt.md', 'plan.json', 'receipt.json')])
        raw = video_prompts.validate(record)
        out = freeze(inside(root, f'导出/{self.prefix}-模型原片-待审.mp4'), run / 'raw.mp4', receipt['videoSha256'])
        vid = self._asset('raw', out, out.name, 'video', receipt['videoSha256'])
        self._http(f'{self.api}/videos/{vid}/prompt', raw, method='PUT')
        listing = self._http('/api/video-prompts')
        saved = next((v['record'] for v in listing['videos'] if v['id'] == vid and v['projectId'] == self.key), {})
        for ref in saved.get('refs', []):
            ref.pop('url', None)
            ref.pop('thumbUrl', None)
        require(saved == record, '视频 Prompt 或参考顺序回读不一致')
        home = f'http://127.0.0.1:{self.port}/#'
        return dict(videoId=vid, preview=f'{home}projects/{self.key}/videos', promptUrl=f'{home}prompts/{self.key}/{vid}')
