from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from server.media import image_suffix, make_poster, probe


class TestMedia(unittest.TestCase):
    def test_signatures_and_truncated_uploads(self):
        self.assertEqual(image_suffix(b"\x89PNG\r\n\x1a\n"), ".png")
        self.assertEqual(image_suffix(b"\xff\xd8\xff\xe0"), ".jpg")
        self.assertEqual(image_suffix(b"RIFF\x0c\0\0\0WEBPVP8 "), ".webp")
        with self.assertRaises(ValueError):
            image_suffix(b"not a picture")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "fake.png"
            path.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(48))
            with self.assertRaisesRegex(ValueError, "结束块"):
                probe(path, "image")

    def test_decode_metadata_poster_and_codec(self):
        ffmpeg = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "video.mp4"
            poster = Path(work) / "poster.jpg"
            for codec in ("mpeg4", "libx264"):
                subprocess.run([ffmpeg, "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i", "color=red:s=64x48:r=8",
                                "-t", "0.5", "-c:v", codec, "-pix_fmt", "yuv420p", str(path)], check=True, timeout=30)
                if codec == "mpeg4":
                    with self.assertRaisesRegex(ValueError, "H.264"):
                        probe(path, "video")
            self.assertEqual(probe(path, "video"), {"width": 64, "height": 48, "duration": 0.5, "fps": 8.0})
            make_poster(path, poster)
            self.assertEqual(image_suffix(poster.read_bytes()), ".jpg")
            self.assertEqual(probe(poster, "image"), {"width": 64, "height": 48})
            color = subprocess.check_output([ffmpeg, "-v", "error", "-protocol_whitelist", "file,pipe", "-i", str(poster),
                                             "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"])
            self.assertGreater(color[0], 240)
            self.assertLess(max(color[1:]), 20)
