"""Build a shot-aware sampling plan from presentation times and streamed gray thumbnails.

An integer selects that source image.  Only the two adjacent images surrounding
a fractional position may be passed to the flow engine.
"""
from bisect import bisect_left, bisect_right
from math import isfinite, sqrt
from numbers import Real
from statistics import median
from typing import NamedTuple


SUPPORTED_FPS = (24, 25, 30, 48, 50, 60)
# ffprobe emits timestamps rounded to microseconds. At e.g. 30 -> 60 Hz, a
# 0.066667 source PTS and 4/60 output PTS should hit the very same image.
_PTS_EPS = 1e-6


class _Change(NamedTuple):
    distance: float  # mean absolute luma difference (0..255)
    coverage: float  # fraction of the image changing by more than 18
    correlation: float


def _measure(previous, current):
    if previous == current:
        return _Change(0, 0, 1)
    count = len(current)
    distance = changed = cross = aa = bb = 0
    for a, b in zip(previous, current):
        delta = abs(a - b)
        distance += delta
        changed += delta > 18
        cross += a * b
        aa += a * a
        bb += b * b
    ma, mb = sum(previous), sum(current)
    variance = (count * aa - ma * ma) * (count * bb - mb * mb)
    corr = (count * cross - ma * mb) / sqrt(variance) if variance else 0.0
    return _Change(distance / count, changed / count, corr)


def _scan(frames, count, size):
    # Keep only the previous thumbnail, even when the decoder reuses a buffer.
    previous = None
    black, changes = [], []
    for i, frame in enumerate(_items(frames, "灰度缩略帧")):
        if (i >= count or not isinstance(frame, (bytes, bytearray, memoryview))
                or memoryview(frame).nbytes != size):
            raise ValueError("灰度缩略帧的数量或尺寸不符合时间表")
        current = bytes(frame)
        black.append(max(current) <= 5 or (
            sum(current) <= size * 2 and sum(v > 15 for v in current) <= size * .0025
        ))
        changes.append(_measure(previous, current) if i else _Change(0, 0, 1))
        previous = current
    if len(black) != count:
        raise ValueError("灰度缩略帧数量少于时间戳数量")
    return changes, black


def _boundaries(changes, black):
    cuts = set()
    for i in range(1, len(changes)):
        if black[i] != black[i - 1]:
            cuts.add(i)
            continue
        distance, coverage, corr = changes[i]
        if distance < 18 or coverage < .36:
            continue
        # Fast pans can also have large pixel deltas. Compare with neighbouring
        # *moving* frames, skipping the holds of a converted frame cadence.
        nearby = [changes[j].distance for j in range(max(1, i-3), min(len(changes), i+4))
                  if j != i and changes[j].distance > 1.5]
        typical = median(nearby) if nearby else 0
        if i + 1 < len(changes):
            typical = max(typical, min(changes[i - 1].distance, changes[i + 1].distance))
        if ((distance >= 44 and corr < .20)
                or (distance > 1.65 * typical and corr < .20)
                or (distance >= 50 and distance > 2.6 * typical)):
            cuts.add(i)
    return cuts


def _duplicates(changes, black, cuts):
    merged = set()
    for i in range(1, len(changes)):
        if i in cuts or black[i]:
            continue
        d, area, corr = changes[i]
        if d == 0:
            merged.add(i)
            continue
        # Nearly identical poses can still carry different grain, sparks or a
        # slight push-in. Require a local dip so a slow pan is not collapsed.
        if d > 6.2 or area > .08:
            continue
        left = changes[i-1].distance if i > 1 and i-1 not in cuts else 0
        right = changes[i+1].distance if i+1 < len(changes) and i+1 not in cuts else 0
        # A deep local minimum often corresponds to a duplicated pose. A
        # shallower one must be bracketed by two clearly larger movements.
        if ((d <= 1.25 and d <= .34 * max(left, right) and area < .008)
                or (corr >= .983 and d <= .27 * max(left, right) and d <= min(left, right))
                or (corr >= .94 and d <= .46 * min(left, right))):
            merged.add(i)
    return merged


def _anchors(times, duplicates, black, cuts, end, pinned):
    keys = [i for i in range(len(times)) if i not in duplicates]
    ticks = [times[i] for i in keys]
    period = median(b-a for a, b in zip(times, times[1:])) if len(times) > 1 else end
    # Never spread a short movement over a title card, deliberate pause or PTS gap.
    holds = set()
    for j, (a, b) in enumerate(zip(keys, keys[1:])):
        if (black[a] or b in cuts or (b > a+1 and times[b]-times[a] > .15)
                or times[b]-times[b-1] > max(.15, period * 2.5)):
            holds.add(j)

    # Regularise repeated-frame cadence (e.g. 24 -> 30) locally. Conserve shot
    # boundaries, VFR changes, endpoints and all intervals without repeats.
    corrected = ticks.copy()
    for j in range(1, len(keys)-1):
        if j in holds or j-1 in holds or keys[j] in pinned:
            continue
        first, last = keys[j-1], keys[j+1]
        if last-first == 2:
            continue
        if any(abs(times[k]-times[k-1]-period) > .08 * period for k in range(first+1, last+1)):
            continue
        corrected[j] = (ticks[j-1] + 2*ticks[j] + ticks[j+1]) / 4
    return keys, corrected, holds


def _items(values, name):
    if not isinstance(values, (str, bytes, bytearray, dict)):
        try:
            return iter(values)
        except TypeError:
            pass
    raise ValueError(f"{name}必须是数组或迭代器")


def _seconds(t):
    if isinstance(t, Real) and not isinstance(t, bool):
        try:
            if isfinite(t):
                return float(t)
        except OverflowError:
            pass
    raise ValueError("时间必须是有限的秒数")


def _cut_indices(indices, count):
    result = set()
    for i in _items(indices, "切点"):
        if type(i) is not int or not 0 < i < count:
            raise ValueError("切点须为第二帧至最后一帧的整数序号（从 0 计）")
        result.add(i)
    return result


def _hold_ranges(holds, end):
    ranges = []
    for pair in _items(holds, "保留区间"):
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError("保留区间需要起止时间对")
        a, b = map(_seconds, pair)
        if not 0 <= a < b <= end:
            raise ValueError("保留区间必须在原片内，且结束时间晚于开始时间")
        ranges.append((a, b))
    merged = []
    for a, b in sorted(ranges):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


def build_timeline(timestamps, end, frames, width=96, height=54, *,
                   fps=60, extra_cuts=(), ignored_cuts=(), holds=(), merge_duplicates=True,
                   sample_times=None):
    """Return fractional source indices and JSON-compatible processing metrics.

    Times are seconds from the first decoded frame. Cuts identify the new
    shot's first source frame (zero based); black transitions remain protected.
    During each [start, end) hold, sample the original PTS without optical flow.
    'insertedFrames' counts fractional flow requests, not frame-count gain.
    """
    if type(fps) is not int or fps not in SUPPORTED_FPS:
        raise ValueError("目标帧率须为 24、25、30、48、50 或 60")
    if type(merge_duplicates) is not bool:
        raise ValueError("合并重复帧必须使用布尔值")
    if any(type(x) is not int or x < 1 for x in (width, height)):
        raise ValueError("灰度缩略帧尺寸必须为正整数")
    times = [_seconds(t) for t in _items(timestamps, "时间戳")]
    end = _seconds(end)
    if (not times or times[0] != 0 or not isfinite(end * fps) or end <= times[-1]
            or any(b <= a for a, b in zip(times, times[1:]))):
        raise ValueError("时间戳必须从零严格递增，且结束时间应晚于最后一帧")
    extra = _cut_indices(extra_cuts, len(times))
    ignored = _cut_indices(ignored_cuts, len(times))
    if extra & ignored:
        raise ValueError("同一切点不能同时添加和忽略")
    ranges = _hold_ranges(holds, end)
    count = round(end * fps)
    if sample_times is None:
        sample_times = [out / fps for out in range(count)]
    else:
        sample_times = [_seconds(t) for t in sample_times]
        if (len(sample_times) != count or any(t < 0 or t > end for t in sample_times)
                or any(a > b for a, b in zip(sample_times, sample_times[1:]))):
            raise ValueError("变速采样须按原片时间单调递增且与输出帧数一致")
    # If a hold starts halfway through a source exposure, interpolating the
    # first half would advance past that exposure, then jump backwards.
    # Pin both anchor times; resume normal sampling exactly at the open end.
    pinned, hold_until = set(), {}
    for start, stop in ranges:
        first = bisect_right(times, start + _PTS_EPS) - 1
        last = bisect_left(times, stop)
        pinned.update(range(first, last + 1))
        for k in range(first, last):
            hold_until[k] = stop

    changes, black = _scan(frames, len(times), width * height)
    detected = _boundaries(changes, black)
    protected = {i for i in detected if black[i] != black[i-1]}
    cuts = (detected - ignored) | protected | extra
    duplicates = _duplicates(changes, black, cuts | pinned) if merge_duplicates else set()
    keys, ticks, no_flow = _anchors(times, duplicates, black, cuts, end, pinned)
    positions = []
    held = inserted = 0
    for t in sample_times:
        j = bisect_right(ticks, t + _PTS_EPS) - 1
        if j == len(keys)-1 or j in no_flow or t < hold_until.get(keys[j], 0):
            pos = float(bisect_right(times, t + _PTS_EPS) - 1)
            held += 1
        else:
            alpha = (t - ticks[j]) / (ticks[j+1] - ticks[j])
            # For A A B B, flow from the *last* A to the first B across the
            # whole A interval. Interpolating indices 0 -> 2 would hold half of it.
            if t - ticks[j] <= _PTS_EPS:
                pos = float(keys[j])
            else:
                pos = keys[j+1] - 1 + alpha
                inserted += 1
        positions.append(pos)
    # Report only requested output samples, not the partial exposure before
    # a hold or the automatically retained final image.
    manual_frames = sum(bisect_left(sample_times, b) - bisect_left(sample_times, a) for a, b in ranges)
    return positions, {
        "targetFps": fps, "sourceFrames": len(times), "outputFrames": len(positions),
        "cuts": len(cuts), "cutFrames": sorted(cuts), "blackFrames": sum(black),
        "automaticCuts": len(detected), "protectedBlackCuts": sorted(protected),
        "extraCuts": sorted(extra), "ignoredCuts": sorted(ignored - protected),
        "mergeDuplicates": merge_duplicates,
        "mergedDuplicates": len(duplicates), "insertedFrames": inserted,
        "holdFrames": held, "holdRanges": ranges, "manualHoldFrames": manual_frames,
    }
