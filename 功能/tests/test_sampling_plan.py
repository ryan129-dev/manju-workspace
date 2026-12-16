"""Exercise the time map, cut protection and shutter together without hardware."""
from pathlib import Path
import unittest
from unittest.mock import patch

from server import frame_enhancement as flow
from server.frame_timing import build_timeline


def synthetic(source, times, end, update, **options):
    return build_timeline(times, end, [bytes([40+i*9]) for i in range(24)], 1, 1, **options)


class SamplingTests(unittest.TestCase):
    def plan(self, **options):
        spec = ([i/24 for i in range(24)], 1., (16,16), 1, 0)
        with patch.object(flow, '_input', return_value=([], 'h264')), \
             patch.object(flow, 'inspect_video', return_value=spec), \
             patch.object(flow, 'analyze', side_effect=synthetic):
            rows, metrics, _ = flow.sampling_plan(Path('shot.mp4'), options, lambda *_: None)
        return rows, metrics

    def test_protect_cut_and_manual_hold_inside_a_speed_ramp(self):
        rows, report = self.plan(fps=48, extraCuts=[12], blur=[[0,1,.4]],
                                 holds=[[.125,.25]], speedMap=[[.5,.25],[.75,.5]])
        samples = [t for row in rows for t in row]
        self.assertEqual(samples, sorted(samples))
        self.assertTrue(all(t<=11 or t>=12 for t in samples))
        self.assertEqual(rows[36], [12.])
        self.assertEqual(report['manualHoldFrames'],12)
        self.assertEqual(rows[12:24], [[float(i//4)] for i in range(12,24)])
        self.assertGreater(report['shortShutterFrames'], 0)
        self.assertEqual(len(rows),48)
        self.assertTrue(all(len(r)==1 or r[0]<r[1]<r[2] for r in rows))

    def test_source_hold_and_freeze_never_reverse(self):
        rows, _ = self.plan(speedMap=[[.3,.3],[.6,.3],[1.,1.]], blur=[[0,1,.25]])
        self.assertTrue(all(row==rows[18] for row in rows[18:37]))
        points = [v for row in rows for v in row]
        self.assertEqual(points,sorted(points))

    def test_invalid_settings_raise_before_render(self):
        for opts in [dict(fps=45),dict(blur=[[.1,1,.5]]),dict(speedMap=None),
                     dict(speedMap=[[.5,.5],[.8,.4]]),dict(speedMap=[[1.1,1]]),
                     dict(extraCuts=[1],ignoredCuts=[1]),dict(typo=True)]:
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                self.plan(**opts)
