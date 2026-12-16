"""Run a private instance of the installed image engine with only comic studio storage."""
from pathlib import Path
import sys
import threading


def main():
    root = Path(sys.argv[1]).resolve()
    engine = Path(__file__).resolve().parents[3] / '创作工作区' / '功能'
    if root == engine.parent or engine.parent in root.parents:
        raise ValueError('漫剧和创作工作区必须使用独立目录')
    sys.path.insert(0, str(engine))
    from server.app import create_server

    private = root / '功能' / 'data' / 'image-engine'
    httpd, _ = create_server(port=0, workspace_root=private,
                             data_root=private / 'data', assets_dir=private / '资产' / '工作台生成')
    def stop_on_parent_exit():
        sys.stdin.buffer.read()
        httpd.shutdown()
    threading.Thread(target=stop_on_parent_exit, daemon=True).start()
    print(httpd.server_port, flush=True)
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()


if __name__ == '__main__':
    main()
