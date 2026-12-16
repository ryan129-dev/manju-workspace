"""Exercise the native RGB pipes without opening a project or starting a server."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1] / 'server' / 'native' / 'vt_stream.mm'


@unittest.skipUnless(sys.platform == 'darwin' and shutil.which('xcrun'), '需要 macOS 和 xcrun')
class VideoToolboxStreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory(prefix='vt-stream-test-')
        cls.addClassCleanup(directory.cleanup)
        cls.root = Path(directory.name)
        cls.exe = cls.root / 'vt_stream'
        env = dict(os.environ, TMPDIR=str(cls.root), CLANG_MODULE_CACHE_PATH=str(cls.root / 'cache'))
        sdk = subprocess.run(['xcrun', '--show-sdk-path'], capture_output=True, text=True, env=env,
                             timeout=30)
        headers = Path(sdk.stdout.strip()) / 'System/Library/Frameworks/VideoToolbox.framework/Headers'
        if sdk.returncode or not (headers / 'VTFrameProcessor_FrameRateConversion.h').exists():
            raise unittest.SkipTest('需要支持 VTFrameRateConversion 的 macOS SDK')
        cmd = ['xcrun', 'clang++', '-std=c++17', '-fobjc-arc', '-mmacosx-version-min=15.4',
               '-O3', str(SOURCE), '-o', str(cls.exe)]
        for framework in ('Foundation', 'CoreVideo', 'CoreMedia', 'VideoToolbox', 'Metal'):
            cmd.extend(['-framework', framework])
        subprocess.run(cmd, cwd=cls.root, env=env, check=True, timeout=90)

    def run_frames(self, table, data, width=1, height=1):
        path = self.root / 'positions.txt'
        path.write_text(table, encoding='ascii')
        return subprocess.run([self.exe, str(width), str(height), path], input=data,
                              cwd=self.root, capture_output=True, timeout=60)

    def test_integer_copy_repeats_and_skips(self):
        frames = [bytes(range(i, i+18)) for i in range(12)]
        result = self.run_frames('0\n0\n1.0\n7\n11', b''.join(frames), 3, 2)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b''.join(frames[i] for i in (0, 0, 1, 7, 11)))
        self.assertEqual(result.stderr, b'')

    def test_v3_short_exposure_and_occlusion_rejection(self):
        # Smooth motion, hard occlusion, intermediate falloff and coloured edges.
        side = bytes([110]*3 + [255]*3 + [140]*3 + [200, 100, 100])
        centre = bytes([100]*3 + [0]*3 + [100]*3 + [100, 100, 100])
        result = self.run_frames('0\n0  1\t2\n2\n', side + centre + side, 4)
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = bytes([104]*3 + [20]*3 + [110]*3 + [136, 100, 100])
        self.assertEqual(result.stdout, side + expected + side)

    def test_progress_counts_outputs_and_consumes_unrequested_tail(self):
        table = ''.join(f'{i} {i+1} {i+2}\n{i+2}\n' for i in range(0, 24, 2))
        data = bytes([96]) * 3 * 25
        result = self.run_frames(table, data + bytes(3 * 40000))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, data[:-3])
        self.assertEqual(result.stderr, b'progress 12\nprogress 24\n')
        truncated = self.run_frames(table, data + b'xx')
        self.assertNotEqual(truncated.returncode, 0)
        self.assertIn('不完整', truncated.stderr.decode())

    def test_invalid_input(self):
        for table in ('', '\n', '-1', 'nan', 'inf', '1e100', '0.7.2', '1 2', '0 1 2 3',
                      '0 0 1', '0 2 1', '0 1 2\n1', '2\n1 2 3', '0 1 4', '4'):
            with self.subTest(table=table):
                result = self.run_frames(table, bytes(12))
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('帧位置', result.stderr.decode())
        for w, h in ((0, 1), (-1, 2), (8193, 1), (2, 4321), ('12x', 2)):
            with self.subTest(width=w, height=h):
                result = self.run_frames('0', b'', w, h)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('尺寸', result.stderr.decode())

    def test_fractional_samples_on_supported_device(self):
        check = subprocess.run([self.exe, '--check'], cwd=self.root, timeout=60, capture_output=True)
        self.assertEqual(check.stdout, b'')
        if check.returncode and ('无法访问 Metal' in check.stderr.decode() or
                                 '不支持 VideoToolbox' in check.stderr.decode()):
            self.skipTest(check.stderr.decode().strip())
        self.assertEqual(check.returncode, 0, check.stderr)
        w, h = 1280, 720
        size = w * h * 3
        data = bytes([80]) * size + bytes([120]) * size
        result = self.run_frames('0\n0.125 0.5 0.75\n0.75\n0.75\n1', data, w, h)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(result.stdout), size * 5)
        frames = [result.stdout[i*size:(i+1)*size] for i in range(5)]
        self.assertEqual(frames[0] + frames[-1], data)
        self.assertEqual(frames[2], frames[3])
        self.assertAlmostEqual(frames[1][size//2], 99, delta=3)
        self.assertAlmostEqual(frames[2][size//2], 110, delta=3)
