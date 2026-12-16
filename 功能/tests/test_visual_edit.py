"""End-to-end tests on generated colour bars, tones and geometric markers."""
import array
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from server.visual_edit import edit


def ffmpeg(*args):
    exe = shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'
    return subprocess.check_output([exe, '-v', 'error', '-nostdin', '-n', *args], timeout=35)


def volume_window(pcm, start, duration=.1):
    return pcm[round(start * 48000):round((start+duration) * 48000)]


class VisualEditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.bars = cls.root / "片段 ' ; test.mp4"
        colour = ("color=red:s=160x96:r=24:d=3,drawbox=c=lime:t=fill:enable='gte(t,1)',"
                  "drawbox=c=blue:t=fill:enable='gte(t,2)'")
        tone = "aevalsrc='0.3*sin(2*PI*t*if(lt(t,1),440,if(lt(t,2),660,880)))':s=48000:d=3"
        ffmpeg('-f', 'lavfi', '-i', colour, '-f', 'lavfi', '-i', tone,
               '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(cls.bars))
        cls.silent = cls.root / 'silent.mp4'
        ffmpeg('-f', 'lavfi', '-i', 'color=black:s=160x96:r=24:d=2,'
               'drawbox=x=40:w=80:h=96:y=0:c=white:t=fill', '-c:v', 'libx264', str(cls.silent))

    def test_reordered_repeated_intervals_follow_audio_at_original_pitch(self):
        out = self.root / 'edits.mp4'
        cuts = [dict(start=2, end=3, speed=2), dict(end=1, speed=.5),
                dict(start=1, end=2), dict(start=2)]
        result = edit(self.bars, out, {'segments': cuts})
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual([s['outputStart'] for s in result['segments']], [0, .5, 2.5, 3.5])
        self.assertEqual((result['frameCount'], result['duration'], result['hasAudio']), (108, 4.5, True))
        pixels = ffmpeg('-i', str(out), '-vf', 'scale=1:1', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-')
        order = ''.join('RGB'[max(range(3), key=lambda c: pixels[i+c])] for i in range(0, len(pixels), 3))
        self.assertEqual(order, 'B'*12 + 'R'*48 + 'G'*24 + 'B'*24)
        pcm = array.array('h', ffmpeg('-i', str(out), '-ac', '1', '-ar', '48000', '-f', 's16le', '-'))
        self.assertLessEqual(abs(len(pcm) - 48000 * 4.5), 1024)
        for t, freq in [(.06, 880), (.35, 880), (.55, 440), (2.33, 440),
                        (2.55, 660), (3.35, 660), (3.55, 880), (4.3, 880)]:
            audio = volume_window(pcm, t)
            measured = sum(x < 0 <= y for x, y in zip(audio, audio[1:])) * 10
            self.assertAlmostEqual(measured, freq, delta=20)

    def test_silent_effects_and_cross_cut_decay(self):
        out = self.root / 'effects.mp4'
        result = edit(self.silent, out, {
            'segments': [{'end': .55}, {'start': .75, 'end': 2}],
            'hits': [{'time': .5, 'flash': 1, 'duration': .4},
                     {'time': 1, 'zoom': 1}, {'time': 1.5, 'shake': 1, 'duration': .4}],
        })
        self.assertFalse(result['hasAudio'])
        self.assertEqual(result['hitCount'], 3)
        data = ffmpeg('-i', str(out), '-pix_fmt', 'gray', '-f', 'rawvideo', '-')

        def row(i):
            j = 160 * (i*96+48)
            return data[j:j+160]

        def limits(i):
            white = [x for x, value in enumerate(row(i)) if value > 190]
            return min(white), max(white)

        self.assertLess(row(11)[5], 8)
        self.assertGreater(row(12)[5], 100)
        self.assertGreater(row(12)[5], row(13)[5])
        self.assertGreater(row(13)[5], 40)
        self.assertLess(row(23)[5], 8)
        self.assertLess(limits(24)[0], limits(23)[0])
        self.assertGreater(limits(24)[1], limits(23)[1])
        self.assertLess(sum(limits(36)), sum(limits(37)) - 5)

    def test_constant_fast_stride_and_fractional_rate_boundaries(self):
        ramp = self.root / 'ramp.mp4'
        ffmpeg('-f', 'lavfi', '-i', "color=black:s=96x64:r=24:d=3,geq=lum='16+N*3':cb=128:cr=128",
               '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(ramp))
        fast = self.root / 'fast.mp4'
        edit(ramp, fast, {'segments': [dict(start=1, end=2, speed=2)]})
        samples = ffmpeg('-i', str(fast), '-vf', 'scale=1:1', '-pix_fmt', 'gray', '-f', 'rawvideo', '-')
        self.assertEqual([round(x / 3 * 219 / 255) for x in samples], list(range(24, 48, 2)))
        cuts = [dict(start=0, end=.25)] * 4
        result = edit(self.bars, self.root / 'fractional.mp4', {'fps': 30000 / 1001, 'segments': cuts})
        self.assertEqual(result['frameCount'], 30)
        self.assertAlmostEqual(result['duration'], 1.001, places=4)

    def test_empty_segments_preserve_full_duration_and_audio_offset(self):
        delayed = self.root / 'delayed.mp4'
        ffmpeg('-i', str(self.silent), '-itsoffset', '0.5',
               '-f', 'lavfi', '-i', 'sine=frequency=620:sample_rate=48000:duration=0.6',
               '-c:v', 'copy', '-c:a', 'aac', str(delayed))
        out = self.root / 'padded.mp4'
        result = edit(delayed, out, {'segments': [], 'fps': 30})
        self.assertEqual((result['duration'], result['frameCount']), (2, 60))
        pcm = array.array('h', ffmpeg('-i', str(out), '-ar', '48000', '-ac', '1', '-f', 's16le', '-'))
        self.assertLess(max(volume_window(pcm, .15)), 8)
        self.assertGreater(max(volume_window(pcm, .6)), 1000)
        self.assertLess(max(volume_window(pcm, 1.5)), 8)

    def test_invalid_recipes_and_no_clobber(self):
        out = self.root / 'new.mp4'
        for recipe in [None, {'filter': 'movie=secret.mp4'}, {'segments': {}},
                       {'segments': [{'end': '1;exit'}]}, {'segments': [{'speed': True}]},
                       {'segments': [{'speed': .001}]}, {'segments': [{'start': 1, 'end': 1}]},
                       {'segments': [{'end': 3.1}]}, {'hits': [{'time': 3}]},
                       {'hits': [{'time': 0, 'flash': 2}]}, {'hits': [{'time': 0, 'shake': float('nan')}]},
                       {'fps': '24,drawbox'}, {'fps': float('inf')}]:
            with self.subTest(recipe=recipe), self.assertRaises(ValueError):
                edit(self.bars, out, recipe)
            self.assertFalse(out.exists())
        with self.assertRaises(FileExistsError):
            edit(self.bars, self.bars, {})
        out.symlink_to(self.root / 'missing.mp4')
        with self.assertRaises(FileExistsError):
            edit(self.bars, out, {})
        self.assertTrue(out.is_symlink())

    def test_conflicting_output_created_during_render(self):
        out = self.root / 'race.mp4'
        link = os.link

        def racing_link(src, dst):
            Path(dst).write_bytes(b'other writer')
            link(src, dst)

        with patch('server.visual_edit.os.link', side_effect=racing_link), self.assertRaises(FileExistsError):
            edit(self.silent, out, {})
        self.assertEqual(out.read_bytes(), b'other writer')
        self.assertFalse(list(self.root.glob('.edit-*')))
