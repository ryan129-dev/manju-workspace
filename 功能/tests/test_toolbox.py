"""Small end-to-end tests for the local toolbox, without a project or GPU."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import toolbox
from server.video_quality import check_video


def ffmpeg(*args):
    exe = shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'
    subprocess.run([exe, '-nostdin', '-v', 'error', *args], check=True, timeout=30)


@unittest.skipUnless(all(shutil.which(t) or Path('/opt/homebrew/bin',t).is_file()
                         for t in ('ffmpeg','ffprobe')), '工具箱测试需要 FFmpeg')
class ToolboxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        cls.source = root / '原片.mp4'
        cls.tone = root / '音乐.wav'
        ffmpeg('-f', 'lavfi', '-i', 'testsrc2=s=96x64:r=24:d=1',
               '-f', 'lavfi', '-i', 'sine=frequency=300:sample_rate=48000:duration=1',
               '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', cls.source)
        ffmpeg('-f', 'lavfi', '-i', 'sine=frequency=880:sample_rate=48000:duration=1', cls.tone)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.output = Path(folder.name) / '样片.mp4'
        self.receipt = self.output.with_suffix('.制作记录.json')
        self.recipe = {'steps': [
            {'tool': 'edit', 'options': {'segments': [{'start': .5, 'end': 1}, {'end': .25}]}},
            {'tool': 'mix', 'options': {'tracks': [{'kind': 'bgm', 'path': str(self.tone), 'volume': .4}]}},
        ]}

    def test_edit_then_mix_checks_output_and_records_reproducible_recipe(self):
        source_hash = hashlib.sha256(self.source.read_bytes()).hexdigest()
        result = toolbox.produce('run', self.source, self.output, self.recipe)
        self.assertEqual((result['output'], result['receipt']), (str(self.output), str(self.receipt)))
        record = json.loads(self.receipt.read_text(encoding='utf-8'))
        self.assertEqual(record['recipe'], self.recipe)
        self.assertEqual(record['sourceSha256'], source_hash)
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), source_hash)
        self.assertEqual(record['videoSha256'], hashlib.sha256(self.output.read_bytes()).hexdigest())
        edit, mix = record['steps']
        self.assertEqual((edit['tool'], mix['tool']), ('edit', 'mix'))
        self.assertEqual(edit['metrics']['segmentCount'], 2)
        self.assertEqual(mix['metrics']['trackCount'], 1)
        self.assertNotIn('.tools-', self.receipt.read_text(encoding='utf-8'))
        quality = record['quality']
        self.assertEqual(result['quality'], quality)
        self.assertTrue(quality['decoded'])
        self.assertTrue(quality['constantCadence'])
        self.assertEqual(quality['largeGaps'], [])
        self.assertEqual((quality['frames'], quality['duration'], quality['audioTracks']), (18, .75, 1))
        self.assertLess(abs(quality['audioEndOffsets'][0]), .025)
        self.assertFalse(check_video(self.output, self.source)['sameAudio'])

    def test_check_compares_audio_packets_even_when_container_changes(self):
        ffmpeg('-i', self.source, '-map', '0', '-c', 'copy', '-metadata', 'title=对照', self.output)
        report = check_video(self.output, self.source)
        self.assertTrue(report['sameAudio'])
        self.assertEqual(len(report['audioSha256']), 1)
        raw = subprocess.check_output([sys.executable, '-B', toolbox.__file__, 'check', self.output,
                                       '--compare-audio', self.source], timeout=30)
        self.assertEqual(json.loads(raw), report)
        silent = self.output.with_name('无声.mp4')
        ffmpeg('-i', self.source, '-an', '-c:v', 'copy', silent)
        missing = check_video(silent, self.source)
        self.assertEqual(missing['audioTracks'], 0)
        self.assertFalse(missing['sameAudio'])
        self.assertTrue(missing['warnings'])

    def test_existing_output_or_receipt_is_never_replaced(self):
        for occupied in (self.output, self.receipt):
            with self.subTest(path=occupied):
                occupied.write_bytes(b'keep')
                with self.assertRaisesRegex(ValueError, '已存在'):
                    toolbox.produce('run', self.source, self.output, self.recipe)
                self.assertEqual(occupied.read_bytes(), b'keep')
                self.assertEqual(list(self.output.parent.iterdir()), [occupied])
                occupied.unlink()

    def test_failed_second_step_leaves_no_output_receipt_or_scratch(self):
        self.recipe['steps'][1]['options']['tracks'][0]['volume'] = -1
        with self.assertRaises(ValueError):
            toolbox.produce('run', self.source, self.output, self.recipe)
        self.assertEqual(list(self.output.parent.iterdir()), [])
