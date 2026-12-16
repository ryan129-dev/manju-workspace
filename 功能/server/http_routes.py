"""Local API endpoints. Resolve the path and method before touching the request body."""
import re
from urllib.parse import parse_qs, urlsplit

from . import model_notes, video_provider
from .asset_files import import_file
from .media import thumbnail
from .store import Problem, require


def project_detail(h, key):
    detail = h.ctx.library.detail(key, h.server.server_port)
    if skills := h.ctx.skills.for_project(key):
        detail['skills'] = skills
    return h.answer(detail)


def project_media(h, key, aid, rendition):
    source = h.ctx.library.media(key, aid, rendition)
    if rendition == 'thumb':
        source = thumbnail(source, h.ctx.root / '功能/data/thumbnails')
    return h.serve_file(source)


def upload(h, key=None):
    if h.headers.get_content_type() != 'application/octet-stream':
        raise Problem('需要文件内容', 415)
    args = {k: v[0] for k, v in parse_qs(urlsplit(h.path).query).items()}
    store = h.ctx.store
    kind = args.get('type', 'video' if key else 'image')
    if key:
        require(kind in ('video', '剧本'), '项目归档接口支持视频和剧本文件')
        store = h.ctx.library.writable_store(key, store)
    packet = import_file(store, args.get('name', ''), kind, args.get('requestId', ''),
                         h.rfile, int(h.headers.get('Content-Length', 0)))
    return h.answer(packet, 201)


def video_record(h, key, aid, action):
    save = h.ctx.prompts.register if action == 'prompt' else h.ctx.prompts.favorite
    return h.answer(save(key, aid, h.body()))


def breakdown(h, key, aid):
    submit = h.command == 'POST'
    if submit:
        require(not h.body(), '反拆只接受项目中已入库的视频。')
    result = h.ctx.breakdowns.status(key, aid, submit=submit)
    return h.answer(result, 202 if submit and result['status'] == 'running' else 200)


def breakdown_frame(h, key, aid, frame):
    return h.serve_file(h.ctx.breakdowns.frame(key, aid, int(frame)))


def enhance(h, key, job_id=None):
    body = h.body()
    if job_id:
        return h.answer({'job': h.ctx.enhancements.cancel(key, job_id)})
    return h.answer({'job': h.ctx.enhancements.submit(key, body)}, 202)


def notes(h, note_id=None):
    store = h.ctx.library.writable_store('main', h.ctx.store)
    if note_id is None:
        return h.answer(model_notes.listing(store))
    action = model_notes.save if h.command == 'PUT' else model_notes.delete
    return h.answer(action(store, note_id, h.body()))


def skill_resource(h, slug, role):
    if role:
        return h.serve_file(h.ctx.skills.media(slug, role))
    return h.serve_file(h.ctx.skills.download(slug), download=slug + '.zip')


def save_project(h):
    body = h.body()
    return h.answer(h.ctx.store.save(body.get('revision'), body.get('state')))


def submit_job(h):
    job = h.ctx.store.create_job(h.body())
    h.ctx.worker.wake.set()
    return h.answer({'job': job}, 202)


def providers(h):
    profile = h.ctx.store.video_profile()
    info = {k: v.capability(profile) if k == 'video' and profile == video_provider.PROFILE_SD25
            else v.capability() for k, v in h.ctx.providers.items()}
    return h.answer(info)


def workspace_media(h, aid, rendition):
    if rendition == 'thumb':
        source = h.ctx.store.preview_path(aid)
        return h.serve_file(thumbnail(source, h.ctx.root / '功能/data/thumbnails'))
    return h.serve_file(h.ctx.store.media_path(aid, rendition == 'poster'))


PROJECT = r'/api/projects/(main|p-[a-f0-9]{20})'
BREAKDOWN = PROJECT + r'/videos/([A-Za-z0-9_.:-]{1,140})/breakdown'

# Captures become positional arguments after the request handler. HEAD always uses GET.
ROUTES = (
    ('/api/health', {'GET': lambda h: h.answer({'ok': True, 'service': '漫剧创作台'})}),

    # Catalog and project-scoped operations, including projects without a running server.
    ('/api/projects', {'GET': lambda h: h.answer(h.ctx.library.entries(h.server.server_port))}),
    (PROJECT, {'GET': project_detail}),
    (PROJECT + r'/media/([A-Za-z0-9_.:-]+)(?:/(thumb|poster))?', {'GET': project_media}),
    (PROJECT + '/assets/file', {'POST': upload}),
    (PROJECT + r'/videos/([A-Za-z0-9_.:-]+)/(prompt|prompt-favorite)', {'PUT': video_record}),
    (BREAKDOWN, {'GET': breakdown, 'POST': breakdown}),
    (BREAKDOWN + r'/frames/([1-9][0-9]{0,5})', {'GET': breakdown_frame}),
    (PROJECT + '/enhancements', {'GET': lambda h, key: h.answer(h.ctx.enhancements.listing(key)),
                                 'POST': enhance}),
    (PROJECT + r'/enhancements/([a-f0-9-]{36})/cancel', {'POST': enhance}),

    # Shared resources.
    ('/api/video-prompts', {'GET': lambda h: h.answer(h.ctx.prompts.listing())}),
    ('/api/model-notes', {'GET': notes}),
    (r'/api/model-notes/([^/]+)', {'PUT': notes, 'POST': notes}),
    ('/api/skills', {'GET': lambda h: h.answer(h.ctx.skills.listing())}),
    ('/api/skills/short-drama-storyboard/references', {'GET': lambda h: h.answer(h.ctx.skills.director_references())}),
    (r'/api/skills/([a-z0-9-]+)/(?:download|media/([a-z0-9-]+))', {'GET': skill_resource}),

    # Operations bound to the workspace that started this server.
    ('/api/project', {'GET': lambda h: h.answer(h.ctx.store.snapshot()), 'PUT': save_project}),
    ('/api/project/identity', {'GET': lambda h: h.answer(h.ctx.library.identity(h.ctx.root))}),
    ('/api/jobs', {'GET': lambda h: h.answer(h.ctx.store.snapshot(True)), 'POST': submit_job}),
    ('/api/providers', {'GET': providers}),
    (r'/api/media/([A-Za-z0-9-]+)(?:/(thumb|poster))?', {'GET': workspace_media}),
    ('/api/assets/file', {'POST': upload}),
    ('/api/assets/import', {'POST': lambda h: h.answer(h.ctx.import_image(h.body()), 201)}),
    ('/api/settings/video', {'POST': lambda h: h.answer(h.ctx.save_video_key(h.body()))}),
)


def dispatch_api(h, path):
    if path == '/api/remix' or path.startswith('/api/remix/'):
        return h.ctx.remix.dispatch(h, path)
    method = 'GET' if h.command == 'HEAD' else h.command
    for pattern, methods in ROUTES:
        match = re.fullmatch(pattern, path)
        if not match:
            continue
        if method not in methods:
            raise Problem('请求方法无效', 405)
        return methods[method](h, *match.groups())
    raise Problem('找不到接口', 404)
