from array import array
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave

from server.sound_mix import mix


def ff(*args):
    exe = shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'
    return subprocess.check_output([exe, '-v', 'error', '-nostdin', *args], timeout=30)


def samples(path):
    pcm = ff('-i', path, '-map', '0:a:0', '-ac', '1', '-ar', '48000', '-f', 'f32le', 'pipe:1')
    return array('f', pcm)


def amplitude(pcm, hz, t):
    # Measure one tone independently of overlapping layers in a 50 ms window.
    begin = round((t - .025) * 48000)
    values = pcm[begin:begin + 2400]
    angle = math.tau * hz / 48000
    return 2 * math.hypot(*(sum(v * trig(i * angle) for i, v in enumerate(values))
                            for trig in (math.sin, math.cos))) / len(values)


@unittest.skipUnless(all(shutil.which(t) or Path('/opt/homebrew/bin',t).is_file()
                         for t in ('ffmpeg','ffprobe')), '混音测试需要 FFmpeg')
class SoundMixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.video = cls.root / '原片.mp4'
        cls.silent = cls.root / '无声片.mp4'
        cls.music = cls.root / "音效 'a,b';[x].wav"
        ff('-f', 'lavfi', '-i', 'testsrc2=size=96x64:rate=24:duration=2',
           '-f', 'lavfi', '-i', 'sine=frequency=300:duration=2.25',
           '-f', 'lavfi', '-i', 'sine=frequency=600:duration=2',
           '-map', '0:v', '-map', '1:a', '-map', '2:a', '-c:v', 'libx264', '-c:a', 'aac', cls.video)
        ff('-i', cls.video, '-map', '0:v', '-c:v', 'copy', cls.silent)
        with wave.open(str(cls.music), 'wb') as wav:
            wav.setparams((1, 2, 48000, 0, 'NONE', ''))
            for hz in (800, 1000, 1200):
                data = array('h', (round(5300 * math.sin(math.tau * hz * i / 48000)) for i in range(12000)))
                wav.writeframes(data.tobytes())

    def test_preserves_picture_and_selects_original_audio(self):
        result = self.root / '新目录' / '配音.mp4'
        report = mix(self.video, result, {'originalStream': 1, 'originalVolume': .5})
        json.dumps(report)
        self.assertTrue(report['keptOriginal'])
        self.assertEqual(report['originalStream'], 1)
        self.assertEqual((report['duration'], report['audioCodec'], report['sampleRate']), (2, 'aac', 48000))
        pcm = samples(result)
        self.assertAlmostEqual(len(pcm), 96000, delta=1024)
        self.assertLess(amplitude(pcm, 300, .5), .002)
        self.assertGreater(amplitude(pcm, 600, .5), .035)
        def picture_hash(path):
            return ff('-i', path, '-map', '0:V:0', '-c:v', 'copy', '-f', 'hash', '-')
        self.assertEqual(picture_hash(result), picture_hash(self.video))

    def test_dialogue_ducks_only_bgm_and_recovers(self):
        target = self.root / '压乐.mp4'
        path = str(self.music)
        recipe = {
            'tracks': [
                {'path': path, 'kind': 'bgm', 'trimEnd': .25, 'loop': True},
                {'path': path, 'kind': 'bgm', 'trimStart': .25, 'trimEnd': .5, 'loop': True, 'volume': .5},
                {'path': path, 'kind': 'sfx', 'trimStart': .5, 'loop': True},
            ],
            'dialogue': [{'start': .6, 'end': 1.1}, {'start': .9, 'end': 1.4}],
            'duckFade': .2, 'duckVolume': .2,
        }
        report = mix(self.video, target, recipe)
        self.assertEqual(report['trackCount'], 3)
        self.assertEqual(report['dialogueCount'], 2)
        pcm = samples(target)
        for hz in (300, 800, 1000, 1200):
            base = amplitude(pcm, hz, .3)
            self.assertGreater(base, .04)
            is_music = hz in (800, 1000)
            self.assertAlmostEqual(amplitude(pcm, hz, .5) / base, .6 if is_music else 1, delta=.08)
            self.assertAlmostEqual(amplitude(pcm, hz, 1) / base, .2 if is_music else 1, delta=.06)
            self.assertAlmostEqual(amplitude(pcm, hz, 1.75) / base, 1, delta=.07)

    def test_trim_delay_fades_and_muting(self):
        target = self.root / '时间码.mp4'
        clip = {'path': os.path.relpath(self.music), 'kind': 'voice', 'trimStart': .25,
                'trimEnd': .5, 'loop': True, 'start': .4, 'duration': 1.2, 'fadeIn': .4, 'fadeOut': .4}
        report = mix(self.video, target, {'keepOriginal': False, 'tracks': [clip]})
        self.assertFalse(report['keptOriginal'])
        pcm = samples(target)
        self.assertLess(amplitude(pcm, 300, .95), .002)
        self.assertLess(amplitude(pcm, 800, .55), .002)
        self.assertLess(amplitude(pcm, 1200, 1.05), .002)
        normal = amplitude(pcm, 1000, .95)
        self.assertGreater(normal, .09)
        for t in (.6, 1.4):
            self.assertAlmostEqual(amplitude(pcm, 1000, t) / normal, .5, delta=.05)
        for t in (.25, 1.75):
            self.assertLess(amplitude(pcm, 1000, t), .002)

    def test_silent_source_and_clip_truncated_at_picture_end(self):
        target = self.root / '贴尾.mp4'
        report = mix(self.silent, target, {'tracks': [{'path': str(self.music), 'start': 1.8}]})
        self.assertFalse(report['keptOriginal'])
        pcm = samples(target)
        self.assertAlmostEqual(len(pcm), 96000, delta=1024)
        self.assertGreater(amplitude(pcm, 800, 1.9), .08)
        quiet = self.root / '静音.mp4'
        mix(self.video, quiet, {'keepOriginal': False})
        self.assertLess(max(map(abs, samples(quiet))), .001)

    def test_original_delay_survives_mix_at_fractional_frame_rate(self):
        delayed = self.root / '错开起点.mp4'
        target = self.root / '保留音画同步.mp4'
        ff('-f', 'lavfi', '-i', 'testsrc2=size=64x48:rate=24000/1001:duration=2',
           '-itsoffset', '0.42', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1',
           '-c:v', 'libx264', '-c:a', 'aac', delayed)
        report = mix(delayed, target, {})
        self.assertAlmostEqual(report['duration'], 2.002, places=5)
        pcm = samples(target)
        self.assertLess(amplitude(pcm, 440, .3), .002)
        self.assertGreater(amplitude(pcm, 440, .5), .08)
        self.assertGreater(amplitude(pcm, 440, 1.3), .08)
        self.assertLess(amplitude(pcm, 440, 1.55), .002)

    def test_rejects_bad_recipes_and_existing_paths(self):
        target = self.root / '错误.mp4'
        for recipe in ({'tracks': 'wrong'}, {'keepOriginal': 1}, {'originalVolume': math.nan},
                       {'duckFade': math.inf}, {'originalStream': 4}, {'dialogue': [{'start': 1, 'end': 1}]},
                       {'tracks': [{'path': 'https://example.invalid/local.mp3'}]},
                       *({'tracks': [{'path': str(self.music), **bad}]} for bad in
                         ({'start': 2}, {'trimEnd': .8}, {'trimStart': .75}, {'fadeOut': 1}, {'loop': 'true'},
                          {'kind': 'x'}, {'volume': '1;anullsrc'}, {'duration': -1}, {'filter': 'anull'}))):
            with self.subTest(recipe=recipe), self.assertRaises(ValueError):
                mix(self.video, target, recipe)
            self.assertFalse(target.exists())
        original = self.video.read_bytes()
        with self.assertRaises(FileExistsError):
            mix(self.video, self.video, {})
        self.assertEqual(self.video.read_bytes(), original)
        target.symlink_to(self.root / '悬空.mp4')
        with self.assertRaises(FileExistsError):
            mix(self.video, target, {})
        self.assertTrue(target.is_symlink())

    def test_conflict_at_publish_preserves_concurrent_output(self):
        target = self.root / '并发.mp4'
        link = os.link
        def racing_link(src, dst):
            target.write_bytes(b'other writer')
            link(src, dst)
        with patch('server.sound_mix.os.link', side_effect=racing_link), self.assertRaises(FileExistsError):
            mix(self.video, target, {})
        self.assertEqual(target.read_bytes(), b'other writer')
        self.assertFalse(list(self.root.glob('.mix-*')))
