"""Start the local comic studio. Run from any working directory."""
import argparse
import fcntl
import shutil
import signal
import sys
import threading
from pathlib import Path
from server.app import DEFAULT_ROOT, create_server


def main():
    parser=argparse.ArgumentParser(description='启动漫剧创作台')
    parser.add_argument('--port',type=int,default=8791)
    parser.add_argument('--workspace',type=Path,default=DEFAULT_ROOT,help='项目数据与资产根目录')
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    if not 1<=args.port<=65535:parser.error('端口应在 1 到 65535 之间')
    if sys.version_info<(3,10) or not all(shutil.which(t) for t in ('ffmpeg','ffprobe')):
        parser.exit(1,'需要 Python 3.10+、ffmpeg 和 ffprobe。\n')
    if args.check:
        print('环境就绪：Python、ffmpeg、ffprobe');return
    root=args.workspace.resolve()
    directory=root/'功能/data'
    directory.mkdir(parents=True,exist_ok=True)
    with (directory/'service.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:parser.exit(1,'该工作区服务已在运行。\n')
        try:server=create_server(args.port,root)
        except OSError as exc:parser.exit(1,f'无法启动本机服务：{exc}\n')
        with server:
            server.context.start_workers()

            def stop(signum, frame):
                threading.Thread(target=server.shutdown, daemon=True).start()

            signal.signal(signal.SIGTERM, stop)
            signal.signal(signal.SIGINT, stop)
            print(f'漫剧创作台 http://127.0.0.1:{server.server_port}/', flush=True)
            server.serve_forever()


if __name__ == '__main__':
    main()
