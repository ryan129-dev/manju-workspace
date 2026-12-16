"""Local HTTP transport for the comic studio. Only registered media and web files are served."""
import json
import logging
import mimetypes
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

from .context import Context, DEFAULT_ROOT, FEATURE, SAMPLES, SAMPLE_NAMES
from .http_routes import dispatch_api
from .store import Conflict, Problem, dump, require


def _byte_range(header, size):
    """A single inclusive byte range, or None if the request cannot be served."""
    match = re.fullmatch(r'bytes=(\d*)-(\d*)', header)
    if not match or not size:
        return None
    left, right = match.groups()
    if left:
        start = int(left)
        end = min(size - 1, int(right)) if right else size - 1
    elif right:
        start, end = max(0, size - int(right)), size - 1
    else:
        return None
    return (start, end) if start <= end else None


class Handler(BaseHTTPRequestHandler):
    server_version = 'ManjuStudio/1'

    @property
    def ctx(self):
        return self.server.context

    def answer(self, value, status=200):
        raw = dump(value).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(raw)

    def body(self):
        if self.headers.get_content_type() != 'application/json':
            raise Problem('需要 application/json', 415)
        length = int(self.headers.get('Content-Length', '0'))
        if not 0 < length <= 29 * 1024 * 1024:
            raise Problem('请求过大或没有内容', 413)
        body = json.loads(self.rfile.read(length))
        require(isinstance(body, dict), '缺少 JSON 对象')
        return body

    def serve_file(self, file, *, download=None):
        # Validated archives use the inspected bytes, even if replaced on disk.
        if download:
            size = len(file)
        else:
            if not file.is_file():
                raise Problem('文件不存在', 404)
            size = file.stat().st_size
        start, end = 0, size - 1
        range_header = self.headers.get('Range')
        if range_header:
            interval = _byte_range(range_header, size)
            if interval is None:
                self.send_response(416)
                self.send_header('Content-Range', f'bytes */{size}')
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            start, end = interval

        self.send_response(206 if range_header else 200)
        mime = mimetypes.guess_type(download or str(file))[0] or 'application/octet-stream'
        if download:
            self.send_header('Content-Disposition', f'attachment; filename="{download}"')
        self.send_header('Content-Type', mime + ('; charset=utf-8' if mime.startswith('text/') else ''))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cache-Control', 'no-cache')
        if range_header:
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        self.send_header('Content-Length', str(end - start + 1))
        self.end_headers()
        if self.command == 'HEAD':
            return
        if download:
            return self.wfile.write(file[start:end + 1])
        with file.open('rb') as stream:
            stream.seek(start)
            remaining = end - start + 1
            while remaining:
                chunk = stream.read(min(256 * 1024, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def check_origin(self):
        port = self.server.server_port
        hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
        if self.headers.get('Host', '').lower() not in hosts:
            raise Problem('本服务仅接受本机地址', 403)
        origin = self.headers.get('Origin')
        if origin and origin not in {'http://' + host for host in hosts}:
            raise Problem('请求来源无效', 403)
        if self.headers.get('Sec-Fetch-Site') == 'cross-site' and self.command not in ('GET', 'HEAD'):
            raise Problem('需要同源请求', 403)

    def serve_static(self, path):
        if self.command not in ('GET', 'HEAD'):
            raise Problem('找不到接口', 404)
        sample_name = path.removeprefix('/design-media/')
        if sample_name != path and sample_name in SAMPLE_NAMES:
            return self.serve_file(SAMPLES / sample_name)
        if path == '/漫剧平台设计说明.html':
            return self.serve_file(FEATURE / 'docs/设计稿/漫剧平台设计说明.html')
        if path == '/':
            path = '/index.html'
        if re.fullmatch(r'/[A-Za-z0-9_-]+\.(html|css|js)', path):
            return self.serve_file(FEATURE / 'web' / path[1:])
        raise Problem('找不到资源', 404)

    def dispatch(self):
        self.check_origin()
        path = unquote(urlsplit(self.path).path)
        if path.startswith('/api/'):
            return dispatch_api(self, path)
        return self.serve_static(path)

    def handle_request(self):
        try:
            self.dispatch()
        except (ConnectionResetError, BrokenPipeError):
            return
        except Conflict as exc:
            self.answer({'error': str(exc), **exc.snapshot}, 409)
        except Problem as exc:
            self.answer({'error': str(exc)}, exc.status)
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            self.answer({'error': str(exc)[:300] or '参数无效'}, 400)
        except Exception:
            logging.exception('处理 %s 请求失败', self.command)
            self.answer({'error': '本地服务处理失败，请检查服务日志。'}, 500)

    do_GET = do_HEAD = do_POST = do_PUT = handle_request

    def log_message(self, fmt, *args):
        # No request body or credentials are logged.
        if len(args) > 1 and str(args[1]).startswith('5'):
            super().log_message(fmt, *args)


class StudioHTTPServer(ThreadingHTTPServer):
    # A single gallery can request thumbnails alongside the player and its report.
    request_queue_size = 64

    def server_close(self):
        try:
            super().server_close()
        finally:
            # The socket can fail to bind before a workspace is attached.
            if (context := getattr(self, 'context', None)) is not None:
                context.close()


def create_server(port, root=DEFAULT_ROOT, providers=None, interval=2):
    server = StudioHTTPServer(('127.0.0.1', port), Handler)
    try:
        server.context = Context(root, providers, interval)
        server.context.remix.start(server.server_port)
        return server
    except BaseException:
        server.server_close()
        raise
