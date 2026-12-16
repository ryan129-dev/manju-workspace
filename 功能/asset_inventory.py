"""只读盘点本机项目。直接输出 Markdown，--verify 另核对数据库和媒体文件。"""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3


DATABASE = Path("功能/data/studio.db")
SAMPLES = Path("资产/参考与展示/借雷锁天")
IMAGES = {"image", "角色", "场景", "道具"}
PICTURES = {".jpg", ".jpeg", ".png", ".webp"}
FIELDS = ("图片", "剧本文件", "正文", "视频", "回收站", "问题")


def read_project(root, verify):
    db = root / DATABASE
    if not db.resolve().is_relative_to(root):
        raise ValueError("数据库在项目之外")
    # immutable 禁止 SQLite 建立共享内存或日志。存在未合并的更改时不能忽略 WAL。
    def version():
        for suffix in ("-wal", "-journal"):
            log = db.with_name(db.name + suffix)
            if log.exists() and log.stat().st_size:
                raise ValueError("有未合并的数据库日志，请在工作台空闲并正常关闭后复查")
        info = db.stat()
        return info.st_ino, info.st_size, info.st_mtime_ns

    before = version()
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
        if verify and conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("数据库完整性检查失败")
        state = json.loads(conn.execute("SELECT body FROM project WHERE id=1").fetchone()[0])
        media = {k: (f, p) for k, f, p in conn.execute("SELECT asset_id,file,poster FROM media")}
    if before != version():
        raise ValueError("数据库在读取期间发生变化，请复查")
    return state, media


def checked_file(path, base):
    if path.resolve() != path or not path.is_relative_to(base) or not path.is_file() or not path.stat().st_size:
        raise ValueError("文件缺失、为空或路径异常")
    return path


def sample_file(url, suffixes):
    name = Path(url).name
    if url != "/design-media/" + name or Path(name).suffix.lower() not in suffixes:
        raise ValueError("没有媒体登记或示例路径无效")
    return name


def inspect_media(root, samples, asset, entry, verify, counts):
    # ProjectLibrary 对种子素材使用共享文件，导入和生成的媒体始终优先查项目登记。
    if entry is None:
        suffixes = {"video": {".mp4"}, "剧本": {".txt", ".md"}}.get(asset["type"], PICTURES)
        base = samples
        path = samples / sample_file(asset.get("url", ""), suffixes)
        poster = samples / sample_file(asset.get("image", ""), PICTURES) if asset["type"] == "video" else None
    else:
        base = root / "资产"
        path = root / entry[0]
        poster = root / entry[1] if entry[1] else None
    if not verify:
        return None
    checked_file(path, base)
    if asset["type"] == "video":
        if not poster:
            raise ValueError("未登记视频封面")
        cover = checked_file(poster, base)
        if cover.suffix.lower() in {".jpg", ".jpeg"}:
            with cover.open("rb") as source:
                start = source.read(3)
                source.seek(-2, 2)
                if start != b"\xff\xd8\xff" or source.read(2) != b"\xff\xd9":
                    raise ValueError("JPEG 封面不完整")
        counts["封面"] += 1
    meta = {}
    if entry is not None:
        meta = json.loads(checked_file(path.with_name("meta.json"), base).read_bytes())
        if meta["id"] != asset["id"]:
            raise ValueError("元数据编号不符")
    digest = sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    value = digest.hexdigest()
    counts["已读"] += 1
    expected = set()
    for source in (asset, meta):
        signature = source.get("importSignature", [])
        if len(signature) == 3:
            expected.add(signature[2])
        if source.get("sha256"):
            expected.add(source["sha256"])
    if expected:
        if expected != {value}:
            raise ValueError("SHA-256 不符")
        counts["匹配"] += 1
    return value


def inspect_project(root, samples, state, media, verify, groups, counts, errors):
    counts["正文"] = int(bool(state["script"]["text"].strip()))
    seen = set()
    for asset in state["assets"]:
        key, kind = asset["id"], asset["type"]
        if key in seen:
            errors.append(f"{key} 编号重复")
            continue
        seen.add(key)
        label = "图片" if kind in IMAGES else {"video": "视频", "剧本": "剧本文件"}.get(kind)
        if not label:
            errors.append(f"{key} 类型未知")
            continue
        hidden = asset.get("trashed")
        counts["回收站" if hidden else label] += 1
        try:
            digest = inspect_media(root, samples, asset, media.get(key), verify, counts)
            if digest and not hidden:
                groups[digest].append(root)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"{key} {exc}")
    errors.extend(f"{key} 没有对应资产" for key in media.keys() - seen)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    base = args.workspace.resolve()
    projects = base / "项目"
    children = sorted(p for p in projects.iterdir() if p.is_dir() and not p.is_symlink()
                      and not p.name.startswith(".")) if projects.is_dir() and not projects.is_symlink() else []
    roots = [base] + [p for p in children if (p / DATABASE).is_file()]
    totals, groups, problems = Counter(), defaultdict(list), []
    print("# 漫剧资产清单\n")
    print("| 项目 | " + " | ".join(FIELDS) + " |")
    print("| --- |" + " ---: |" * len(FIELDS))

    def row(label, counts):
        print(f"| {label} | " + " | ".join(str(counts[k]) for k in FIELDS) + " |")

    for root in roots:
        name = "共享资产" if root == base else root.name
        route = "assets" if root == base else "projects/p-" + sha256(root.name.encode()).hexdigest()[:20]
        counts, errors = Counter(), []
        try:
            state, media = read_project(root, args.verify)
            if root != base:
                name = state.get("projectName") or root.name
            inspect_project(root, base / SAMPLES, state, media, args.verify, groups, counts, errors)
        except (sqlite3.Error, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            errors.append(f"无法读取项目，{exc}")
        counts["问题"] = len(errors)
        problems.extend(f"{root.name} · {message}" for message in errors)
        totals.update(counts)
        name = name.replace("|", r"\|").replace("\n", " ")
        row(f"[{name}](http://127.0.0.1:8791/#{route})", counts)

    row("**合计**", totals)
    print(f"\n共 {len(roots)-1} 个已登记项目和 1 个共享库。工作台的剧本数为剧本文件与非空正文之和。")
    pending = [p.name for p in children if p not in roots]
    if pending:
        print("\n未登记的项目目录有 " + "、".join(pending) + "，未计入表中。")
    if args.verify:
        duplicates = [v for v in groups.values() if len(v) > 1]
        print(f"\n已检查数据库完整性、媒体和元数据编号。读取 {totals['已读']} 份媒体（含回收站），"
              f"其中 {totals['匹配']} 份与已登记的 SHA-256 一致，核对 {totals['封面']} 张视频封面。")
        print(f"\n按 SHA-256 统计，在用媒体有 {len(duplicates)} 组内容相同，"
              f"其中 {sum(len(set(v)) > 1 for v in duplicates)} 组跨项目。各项目保留独立登记。")
    else:
        print("\n仅核对登记关系。加 --verify 运行完整性检查和重复统计。")
    if problems:
        print("\n## 待核对\n")
        for issue in problems:
            print("- " + issue)
    return int(bool(problems))


if __name__ == "__main__":
    raise SystemExit(main())
