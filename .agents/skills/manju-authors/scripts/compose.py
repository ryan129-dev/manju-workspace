"""Print a ready-to-use example or a timed writing brief. Offline, Python 3.9+."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def compose(profile, idea, seconds, ratio):
    ends = profile['ends']
    beats = profile['beats']
    if (not ends or len(ends) != len(beats) or
            any(a >= b for a, b in zip([0] + ends, ends))):
        raise ValueError('请检查 config.json，段落和结束时间应一一对应，结束时间必须递增。')
    duration = seconds if seconds is not None else ends[-1]
    # Integer tenths prevent gaps between adjacent intervals.
    ticks = [0] + [round(t * duration * 10 / ends[-1]) for t in ends]
    if any(a >= b for a, b in zip(ticks, ticks[1:])):
        raise ValueError('时长过短，请增加时长或合并段落。')
    lines = [
        f'请为以下故事写一版 {duration} 秒、{ratio} 的原创动画视频提示词。',
        f'故事意图　{idea}',
        f'镜头原则　{profile["method"]}。',
        '确定人物目标、场地和一个固定参照。每一段写成具体画面、动作、机位、声画衔接，保留原故事结局。'
    ]
    for a, b, beat in zip(ticks, ticks[1:], beats):
        lines.append(f'{a/10:g}–{b/10:g} 秒　{beat}')
    lines.extend([f'交稿前自检　{profile["check"]}',
                  '只交付连续的中文视频提示词，保留时间段，删去检查问题和抽象指导语。不要写作者名、作品名或未经证实的模型参数。'])
    return '\n\n'.join(lines)


def main():
    data = json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))
    parser = argparse.ArgumentParser(description='输出原创示例，或按新故事编排分段写作任务。')
    parser.add_argument('author', nargs='?', help='作者中文名或英文代号')
    parser.add_argument('--list', action='store_true', help='列出作者及示例')
    parser.add_argument('--idea', help='需要改写的新故事')
    parser.add_argument('--seconds', type=int, help='目标秒数，正整数')
    parser.add_argument('--ratio', help='例如 16:9 或 9:16')
    args = parser.parse_args()
    if args.list:
        for key, row in data.items():
            print(f'{key}  {row["name"]}  {row["method"]} · 《{row["title"]}》{row["ends"][-1]} 秒')
        return
    names = {s.casefold().rstrip('.'): k for k, row in data.items() for s in (k, row['name'])}
    key = names.get((args.author or '').strip().casefold().rstrip('.'))
    if not key or key not in ('lingling', 'ro', 'xiaobai', 'huaihuai'):
        parser.error('用 --list 查看可选作者。')
    if args.idea is None:
        if args.seconds is not None or args.ratio is not None:
            parser.error('自定时长或画幅时，请同时用 --idea 给出要写的故事。')
        sys.stdout.write((ROOT / 'prompts' / (key + '.md')).read_text(encoding='utf-8'))
        return
    if not args.idea.strip() or (args.seconds is not None and args.seconds < 1):
        parser.error('故事不能为空，时长须为正整数。')
    parts = (args.ratio or '16:9').replace('：', ':').split(':')
    if len(parts) != 2 or any(not p.isdecimal() or int(p) <= 0 for p in parts):
        parser.error('画幅须为正整数宽高比，例如 9:16。')
    try:
        print(compose(data[key], args.idea.strip(), args.seconds, ':'.join(parts)))
    except ValueError as err:
        parser.error(str(err))


if __name__ == '__main__':
    main()
