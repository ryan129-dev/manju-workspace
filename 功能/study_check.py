"""Read-only audit of the workbench's local studies. Run python3 -B 功能/study_check.py."""
from contextlib import contextmanager
import hashlib
import json
import math
from pathlib import Path
import subprocess
from urllib.parse import urlsplit

from server.project_library import ProjectLibrary
from server.skill_library import SKILLS, package
from server.store import ident, numeric, require
from server.video_breakdown import VideoBreakdown, read_shots


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = '资产/参考与展示/国漫打戏/来源清单.json'
DATA = """
import {pictures, studies} from './web/fight-cases.js';
import {lessons} from './web/experience-notes.js';
console.log(JSON.stringify({pictures, studies, lessons}));
"""
INVALID = (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError)


def filled(*values):
    return all(isinstance(v, str) and v.strip() for v in values)


def shared_packages(root, specs):
    """Compare only files offered by the workbench, never run bundled code."""
    sources = root / '资产/参考与展示'
    issues, packages, count = [], 0, 0
    for slug, spec in specs.items():
        if spec['projectId'] != 'main' or not spec.get('requireAll'):
            continue
        folders = list(sources.glob('*/Skill/' + slug))
        raw, files = package(root, slug, spec)
        if not raw or len(folders) != 1:
            issues.append(f'{slug} · 下载包无效或找不到唯一工作稿')
            continue
        packages += 1
        for entry in files:
            path = folders[0] / entry['path']
            if path.resolve() != path or not path.is_file() or path.read_bytes() != entry['text'].encode('utf-8'):
                issues.append(f"{slug} · {entry['path']} 工作稿缺失或与下载包不同")
            else:
                count += 1
    return f'共享 Skill  {packages} 个包可读 · {count} 份文件与工作稿一致', issues


def exercise(case, items, urls):
    for field in ('id', 'film', 'scene', 'topic', 'group', 'kind', 'question', 'fact', 'sceneText', 'task', 'check'):
        require(filled(case[field]), f'{field} 为空')
    require(case['beats'] and all(filled(title, text) for title, text in case['beats']), '缺少教学拆解')
    require(len(case['related']) == 2 and filled(*case['related']), '缺少关联入口')
    sources = set()
    for title, url, note in case['sources']:
        link = urlsplit(url)
        require(filled(title, note) and link.scheme in ('http', 'https') and link.hostname, '来源字段无效')
        sources.add(url)
    require(sources, '缺少来源')
    urls.update(sources)
    for key, caption in case['pages']:
        require(key in items and filled(caption) and items[key]['sourceUrl'] in sources,
                f'{key} 不在清单内、缺批注或出处不符')
    example = case['example']
    require(filled(example['title'], example['script']) and example['shots'], '缺少练习剧本或分镜')
    seconds = []
    for i, (duration, camera, action, sound) in enumerate(example['shots'], 1):
        require(numeric(duration) and duration > 0 and filled(camera, action, sound), f'第 {i} 镜时长或内容无效')
        seconds.append(duration)
    total = math.fsum(seconds)
    if 'duration' in example:
        require(numeric(example['duration']) and math.isclose(example['duration'], total), '总时长与分镜不符')
    return len(seconds), total


def playback(section):
    """The preview and marks are relative to this lesson or segment."""
    duration = section['duration']
    require(numeric(duration) and duration > 0, '时长无效')
    marks = section['marks']
    require(isinstance(marks, list), '停点必须为数组')
    for offset, label in marks:
        require(numeric(offset) and 0 <= offset < duration and filled(label), f'停点无效 {label} ({offset})')
    preview = section.get('preview', 0)
    require(numeric(preview) and 0 <= preview < duration, '预览位置超出片段')
    return duration, len(marks)


def audit(library, manifest, pictures, studies, lessons):
    issues, summary = [], []

    @contextmanager
    def check(where):
        try:
            yield
        except INVALID as error:
            issues.append(f'{where} · {error}')

    items = {row['key']: row for row in manifest['items']}
    with check('研习册'):
        require(studies, '没有案例')
    with check('实片复盘'):
        require(lessons, '没有复盘')
    with check('来源清单'):
        require(manifest['projectId'] == 'main', '项目 ID 不符')
        require(manifest['count'] == len(manifest['items']) == len(items), '数量不符或图号重复')
        require(items.keys() == pictures.keys(), f'清单与网页图号不符 {sorted(items.keys() ^ pictures.keys())}')
    images = {i['id']: i for i in library.index('main', library.root_for('main'))['content']['images']}
    verified = 0
    for key, item in items.items():
        with check(f'图片 {key}'):
            aid = item['assetId']
            require(aid == pictures[key]['id'] and aid in images, f'未匹配到登记图片 {aid}')
            require(item['url'] == images[aid]['url'], '项目内图片地址不符')
            file = library.media('main', aid, None)
            require(file.stat().st_size == item['bytes'], '字节数不符')
            require(hashlib.sha256(file.read_bytes()).hexdigest() == item['sha256'], 'SHA-256 不符')
            verified += 1
    summary.append(f'参考图  {verified}/{len(items)} 张匹配登记与 SHA-256')

    urls, ids, totals = set(), set(), []
    for i, case in enumerate(studies, 1):
        with check(f"案例 {case.get('id', i)}"):
            require(case['id'] not in ids, '重复 ID')
            ids.add(case['id'])
            totals.append(exercise(case, items, urls))
    summary.append(f'案例  {len(totals)}/{len(studies)} 例 · {len(urls)} 条不同来源网址 · '
                   f'练习 {sum(n for n, _ in totals)} 镜共 {math.fsum(t for _, t in totals):g} 秒')

    def video(key, aid):
        entries = library.index(key, library.root_for(key))['content']['videos']
        entry = next((v for v in entries if v['id'] == aid), None)
        require(entry and library.media(key, aid, None).stat().st_size, f'未找到视频 {key}/{aid}')
        return entry

    clips, marks, videos, lesson_ids = 0, 0, set(), set()
    segment_count = segment_marks = 0
    for i, lesson in enumerate(lessons, 1):
        where = f"复盘 {lesson.get('id', i)}"
        with check(where):
            require(filled(lesson['id']) and lesson['id'] not in lesson_ids, '缺少 ID 或 ID 重复')
            lesson_ids.add(lesson['id'])
            for field in ('film', 'topic', 'title', 'observation', 'practice'):
                require(filled(lesson[field]), f'{field} 为空')
            duration, mark_count = playback(lesson)
            marks += mark_count
            require(lesson['clips'], '缺少片段')
            if 'cover' in lesson:
                video(lesson['cover']['project'], lesson['cover']['video'])
            for clip in lesson['clips']:
                key, aid, start = clip['project'], clip['video'], clip['start']
                length = video(key, aid)['duration']
                require(filled(clip['label']), f'缺少片段名称 {aid}')
                # Same tolerance as the comparison player in web/experience.js.
                require(numeric(start) and start >= 0 and numeric(length) and start + duration <= length + .01,
                        f'片段超出视频范围 {aid}')
                clips += 1
                videos.add((key, aid))
            segments = lesson.get('segments', [])
            require(isinstance(segments, list), 'segments 必须为数组')
            segment_ids = set()
            for n, segment in enumerate(segments, 1):
                with check(f'{where} · 第 {n} 个片段'):
                    sid = segment['id']
                    require(ident(sid) and sid not in segment_ids, '片段 ID 无效或重复')
                    segment_ids.add(sid)
                    require(filled(segment['label'], segment['point']), '缺少片段名称或复盘结论')
                    starts, sides = segment['starts'], segment['sides']
                    for values in (starts, sides):
                        require(isinstance(values, list) and len(values) == len(lesson['clips']),
                                '片段起点和说明须与 clips 一一对应')
                    require(filled(*sides), '缺少片段说明')
                    length, count = playback(segment)
                    # Each offset is measured from its clip's start, not the source video's start.
                    for j, offset in enumerate(starts, 1):
                        require(numeric(offset) and offset >= 0 and offset + length <= duration + 1e-9,
                                f'第 {j} 路片段超出复盘范围')
                    segment_count += 1
                    segment_marks += count
    summary.append(f'复盘  {len(lessons)} 组 · {clips} 段取自 {len(videos)} 条视频 · {marks} 个停点'
                   f' · {segment_count} 个对照片段 · {segment_marks} 个段内停点')

    # Only the workbench's current cache is live. Skip temporary output and superseded copies.
    breakdown = VideoBreakdown(library)
    reports = count = 0
    for key, root in library.roots().items():
        for folder in sorted((root / '制作/反拆分镜').glob('*')):
            aid, _, version = folder.name.rpartition('-')
            if folder.name.startswith('.') or len(version) != 16 or not aid:
                continue
            with check(f'反拆 {root.name}/{folder.name}'):
                if breakdown.paths(key, aid)[1] != folder:
                    continue
                shots = read_shots(folder)
                end = 0
                for shot in shots:
                    require(shot['start'] == end, f"第 {shot['number']} 镜前有空档")
                    end = shot['end']
                # The report rounds endpoints and durations independently to milliseconds.
                length = video(key, aid)['duration']
                require(numeric(length) and abs(end - length) <= .001, f'末镜 {end} 秒与登记时长 {length} 秒不符')
                reports += 1
                count += len(shots)
    summary.append(f'反拆  {reports} 份当前报告 · {count} 段候选及首帧')
    return summary, issues


def main():
    try:
        data = json.loads(subprocess.check_output(['node', '--input-type=module', '--eval', DATA],
                                                  cwd=ROOT / '功能', timeout=20))
        manifest = json.loads((ROOT / MANIFEST).read_text(encoding='utf-8'))
        summary, issues = audit(ProjectLibrary(ROOT, ROOT / '资产/参考与展示/借雷锁天'), manifest, **data)
        packages, differences = shared_packages(ROOT, SKILLS)
        summary.append(packages)
        issues.extend(differences)
    except (*INVALID, subprocess.SubprocessError) as error:
        print(f'读取失败 · {error}')
        return 2
    for line in summary:
        print(line)
    for issue in issues:
        print('请核对 ·', issue)
    print(f'本地完整性问题 {len(issues)} 项。未联网，不判断来源内容、切点准确性或创作质量。')
    return int(bool(issues))


if __name__ == '__main__':
    raise SystemExit(main())
