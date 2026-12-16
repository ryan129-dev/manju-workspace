import json
import math
import unittest

from server.frame_timing import build_timeline


def plane(value):
    return bytes([value]) * 64


def plan(levels, fps=30):
    return build_timeline([i / fps for i in range(len(levels))], len(levels) / fps,
                          (plane(level) for level in levels), 8, 8)


class FrameTimingTests(unittest.TestCase):
    def test_regular_sequence_and_terminal_hold(self):
        positions, metrics = plan([40, 50, 60, 70])
        self.assertEqual(positions, [0, .5, 1, 1.5, 2, 2.5, 3, 3])
        self.assertEqual(metrics['insertedFrames'], 3)
        self.assertEqual(metrics['mergedDuplicates'], 0)
        self.assertEqual(json.loads(json.dumps(metrics)), metrics)

    def test_restore_all_motion_slots_across_duplicate_pairs(self):
        levels = [20 + j // 2 * 10 for j in range(30)]
        positions, metrics = plan(levels)
        self.assertEqual(len(positions), 60)
        self.assertEqual(metrics['mergedDuplicates'], 15)
        self.assertEqual(metrics['insertedFrames'], 14 * 3)
        self.assertEqual(positions, sorted(positions))
        for tick, pos in enumerate(positions[:57]):
            left = math.floor(pos)
            value = levels[left] + (pos-left) * (levels[left+1] - levels[left])
            self.assertAlmostEqual(value, 20 + tick * 2.5)
        self.assertEqual(positions[-1], 29)

    def test_detect_near_repeat_but_keep_slow_pan(self):
        positions, metrics = plan([50, 51, 60, 61, 70, 71, 80])
        self.assertEqual(metrics['mergedDuplicates'], 3)
        self.assertAlmostEqual(positions[2], 1.5)
        _, slow = plan(list(range(50, 70)))
        self.assertEqual(slow['mergedDuplicates'], 0)

    def test_static_then_hard_cut_no_crossfade(self):
        before = bytes([220, 25] * 32)
        after = bytes([25, 220] * 32)
        positions, metrics = build_timeline([0, 1/30, 2/30, 3/30], 4/30,
                                           iter([before, before, after, after]), 8, 8)
        self.assertEqual(metrics['cutFrames'], [2])
        self.assertEqual(metrics['insertedFrames'], 0)
        self.assertEqual(positions, [0, 0, 1, 1, 2, 2, 3, 3])

    def test_isolate_black_frames_and_fade(self):
        p, m = plan([41, 37, 0, 1, 50, 58, 0])
        self.assertEqual(m['cutFrames'], [2, 4, 6])
        self.assertEqual(m['blackFrames'], 3)
        self.assertEqual(p[3:8], [1, 2, 2, 3, 3])
        self.assertEqual(p[-3:], [5, 6, 6])

    def test_long_still_and_timestamp_gap_retain_timing(self):
        p, _ = plan([33] * 15 + [47, 55])
        self.assertTrue(all(pos <= 14 for pos in p[:30]))
        self.assertEqual(p[30], 15)
        p, _ = build_timeline([0, 1/30, .8, .85], .9, map(plane, [50, 60, 70, 80]), 8, 8)
        self.assertEqual(p[2:48], [1] * 46)
        self.assertEqual(p[48], 2)

    def test_vfr_uses_pts_and_rounds_duration(self):
        p, _ = build_timeline([0, .05, .1, .2], .252, map(plane, [20, 25, 30, 35]), 8, 8)
        self.assertEqual(len(p), 15)
        self.assertEqual([p[i] for i in [0, 3, 6, 9, 12]], [0, 1, 2, 2.5, 3])

    def test_cadence_adjustment_is_local_and_monotone(self):
        p, m = plan([30, 40, 50, 50, 60, 70, 80, 90, 90, 100, 240, 230])
        self.assertEqual(m['mergedDuplicates'], 2)
        self.assertEqual(p, sorted(p))
        self.assertTrue(3 < p[5] < 4)
        self.assertEqual(p[19:21], [9, 10])

    def test_single_image_and_reused_decoder_buffer(self):
        self.assertEqual(plan([42])[0], [0, 0])
        def frames():
            buffer = bytearray(64)
            for value in [30, 40, 50]:
                buffer[:] = plane(value)
                yield buffer
        p, m = build_timeline([0, 1/30, 2/30], .1, frames(), 8, 8)
        self.assertEqual(m['mergedDuplicates'], 0)
        self.assertEqual(p, [0, .5, 1, 1.5, 2, 2])

    def test_bad_metadata_or_decode_mismatch(self):
        for pts, end, frames in [
            ([], 1, []), ([.1], 1, [plane(5)]), ([0, 0], 1, []),
            ([0, float('nan')], 2, []), ([0], float('inf'), []),
            ([0, 1], 1, []), ([0], 1, [b'']), ([0], 1, []),
            ([0], 1, [plane(6), plane(7)]),
        ]:
            with self.subTest(pts=pts, end=end), self.assertRaises(ValueError):
                build_timeline(pts, end, iter(frames), 8, 8)


class FrameTimingOptionsTests(unittest.TestCase):
    @staticmethod
    def run_plan(levels, **options):
        return build_timeline([i/30 for i in range(len(levels))], len(levels)/30,
                              map(plane, levels), 8, 8, **options)

    def test_six_rates_vfr_and_fractional_hold_edges(self):
        pts = [0, .036, .079, .134, .199, .278, .327, .41, .506, .54, .604]
        for fps in (24, 25, 30, 48, 50, 60):
            with self.subTest(fps=fps):
                positions, metrics = build_timeline(
                    pts, .642, map(plane, [30, 30, 40, 50, 50, 60, 190, 200, 210, 210, 220]),
                    8, 8, fps=fps, holds=((.089, .301), (.49, .6)), extra_cuts=[6])
                self.assertEqual(len(positions), round(.642 * fps))
                self.assertEqual(metrics['targetFps'], fps)
                self.assertEqual(metrics['insertedFrames'], sum(not p.is_integer() for p in positions))
                self.assertEqual(positions, sorted(positions))
                self.assertFalse(any(5 < p < 6 for p in positions))
                manual = 0
                for i, p in enumerate(positions):
                    if .089 <= i/fps < .301 or .49 <= i/fps < .6:
                        self.assertEqual(p, sum(t <= i/fps for t in pts) - 1)
                        manual += 1
                self.assertEqual(manual, metrics['manualHoldFrames'])

    def test_rounded_pts_hit_source_images(self):
        pts = [round(i / 30, 6) for i in range(9)]
        p, m = build_timeline(pts, .3, map(plane, range(50, 59)), 8, 8)
        self.assertEqual(p[::2], list(range(9)))
        self.assertEqual(m['insertedFrames'], 8)

    def test_user_cut_wins_inside_duplicate_run(self):
        p, m = self.run_plan([20, 30, 30, 40, 50], extra_cuts=(2,))
        self.assertEqual(m['extraCuts'], [2])
        self.assertEqual(m['cutFrames'], [2])
        self.assertEqual(p[2:5], [1, 1, 2])
        self.assertEqual(m['mergedDuplicates'], 0)

    def test_ignore_does_not_unprotect_black(self):
        p, m = self.run_plan([20, 20, 220, 0, 100, 110], ignored_cuts=[2, 3, 4])
        self.assertEqual(m['automaticCuts'], 3)
        self.assertEqual(m['protectedBlackCuts'], [3, 4])
        self.assertEqual(m['cutFrames'], [3, 4])
        self.assertEqual(m['ignoredCuts'], [2])
        self.assertTrue(any(1 < x < 2 for x in p))
        self.assertEqual(p[5:9], [2, 3, 3, 4])

    def test_duplicate_merge_opt_out(self):
        p, m = self.run_plan([10, 10, 20, 20, 30], merge_duplicates=False)
        self.assertEqual(m['mergedDuplicates'], 0)
        self.assertFalse(m['mergeDuplicates'])
        self.assertEqual(p, [0, .5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 4])

    def test_manual_hold_union_and_open_end(self):
        p, m = self.run_plan([10, 10, 20, 20, 30, 40],
                             holds=[[.06, .15], [.02, .066], [.08, .095]])
        self.assertEqual(m['holdRanges'], [[.02, .15]])
        self.assertEqual(m['manualHoldFrames'], 7)
        self.assertEqual(p[:9], [0, 0, 1, 1, 2, 2, 3, 3, 4])
        self.assertEqual(p[9], 4.5)
        self.assertEqual(m['mergedDuplicates'], 0)

    def test_partial_hold_clamps_earlier_interpolation(self):
        p, m = self.run_plan([10, 10, 30, 40, 50, 60], holds=[(.082, .085)])
        self.assertEqual(m['manualHoldFrames'], 1)
        self.assertEqual(p[5], 2)
        self.assertEqual(p, sorted(p))

    def test_invalid_settings(self):
        for options in [
            dict(fps=23), dict(fps='60'), dict(fps=True), dict(fps=30.0),
            dict(extra_cuts=[0]), dict(extra_cuts=[3]), dict(ignored_cuts=[-1]),
            dict(ignored_cuts=[False]), dict(extra_cuts=['1']), dict(ignored_cuts=None),
            dict(extra_cuts=[1], ignored_cuts=[1]), dict(merge_duplicates=1),
            dict(holds=['12']), dict(holds=[[-1, .1]]), dict(holds=[(.1, .1)]),
            dict(holds=[[0, .2]]), dict(holds=[(True, .02)]), dict(holds=[(.01,)]),
            dict(holds=[(0, float('nan'))]), dict(holds=[[0, float('inf')]]),
        ]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.run_plan([20, 30, 40], **options)
