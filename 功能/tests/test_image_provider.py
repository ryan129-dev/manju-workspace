import base64
import binascii
import http.client
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import zlib

from server import image_provider as adapter


def png(width=48, height=32):
    def chunk(kind, content):
        return struct.pack(">I", len(content)) + kind + content + struct.pack(">I", binascii.crc32(kind + content))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = (b"\0" + b"\x55\x66\x77" * width) * height
    return adapter.PNG + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")


class TestImageProvider(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.job = {"prompt": "保留参考图中的角色，云海远景", "ratio": "16:9"}

    @patch.object(adapter, "_request", return_value={"id": "up-1"})
    def test_reference_delivery_and_unpinned_model(self, request):
        self.assertEqual(adapter.submit(self.job, []), "up-1")
        payload = request.call_args.args[1]
        self.assertEqual(payload["references"], [])
        self.assertEqual(payload["prompt"], self.job["prompt"])
        self.assertEqual(payload["size"], "1536x1024")
        self.assertNotIn("model", payload)
        self.assertNotIn("modelProfile", payload)
        img = self.root / "参考图.png"
        img.write_bytes(png())
        self.assertEqual(adapter.submit(self.job, [img]), "up-1")
        payload = request.call_args.args[1]
        self.assertEqual(payload["prompt"], self.job["prompt"])
        self.assertEqual(payload["references"][0]["kind"], "upload")
        self.assertEqual(payload["references"][0]["name"], img.name)
        self.assertTrue(payload["references"][0]["dataUrl"].startswith("data:image/png;base64,"))

    @patch.object(adapter, "_request")
    def test_invalid_inputs_do_not_submit(self, request):
        bad = self.root / "no.png"
        bad.write_bytes(b"bad")
        for refs in ([bad], [bad] * 4):
            with self.assertRaises(RuntimeError):
                adapter.submit(self.job, refs)
        request.assert_not_called()

    @patch.object(adapter, "MAX_REFERENCE", 2048)
    @patch.object(adapter, "_request", return_value={"id": "up-1"})
    def test_oversize_reference_upload_preserves_original(self, request):
        frame = png()
        note = b"tEXt" + b"note\0" + b"x" * 2200
        chunk = struct.pack(">I", len(note) - 4) + note + struct.pack(">I", binascii.crc32(note))
        original = frame[:-12] + chunk + frame[-12:]
        path = self.root / "原图.png"
        path.write_bytes(original)
        adapter.submit(self.job, [path])
        ref = request.call_args.args[1]["references"][0]
        mime, encoded = ref["dataUrl"].split(",", 1)
        raw = base64.b64decode(encoded, validate=True)
        self.assertEqual((ref["name"], mime), ("原图.jpg", "data:image/jpeg;base64"))
        self.assertTrue(raw.startswith(b"\xff\xd8\xff"))
        self.assertLessEqual(len(raw), adapter.MAX_REFERENCE)
        self.assertEqual(path.read_bytes(), original)

    @patch.object(adapter, "_request")
    def test_statuses_and_exact_output(self, request):
        job = self.job
        for status in ("queued", "running", "failed", "cancelled", "unknown"):
            request.return_value = {"status": status}
            if status in ("queued", "running"):
                self.assertIsNone(adapter.poll("up-1", job, self.root))
            else:
                with self.assertRaises(RuntimeError):
                    adapter.poll("up-1", job, self.root)
        done = {"status": "completed", "assetId": "asset-1", "params": {"model": "reported", "requestedModel": "route"}}
        request.side_effect = [done, png()]
        result = adapter.poll("up-1", job, self.root)
        self.assertEqual(result["model"], "reported")
        self.assertEqual(result["requestedModel"], "route")
        self.assertEqual(result["sourceSize"], "48x32")
        self.assertEqual(result["outputSize"], "48x27")
        self.assertEqual(struct.unpack(">II", result["file"].read_bytes()[16:24]), (48, 27))
        self.assertEqual([f.name for f in self.root.iterdir()], ["up-1.png"])

    @patch.object(adapter, "_engine_port", return_value=45678)
    @patch.object(http.client, "HTTPConnection")
    def test_http_retry_and_ambiguous_submission(self, connection, engine_port):
        conn = connection.return_value
        conn.getresponse.side_effect = http.client.RemoteDisconnected()
        with self.assertRaisesRegex(RuntimeError, "提交结果不确定"):
            adapter.submit(self.job, [])
        conn.request.assert_called_once()
        connection.assert_called_with("127.0.0.1", 45678, timeout=20)
        with self.assertRaises(ConnectionError):
            adapter.poll("up-1", self.job, self.root)
        denied = MagicMock(status=429)
        denied.read.return_value = json.dumps({"error": "temporarily busy"}).encode()
        conn.getresponse.side_effect = None
        conn.getresponse.return_value = denied
        with self.assertRaisesRegex(ConnectionError, "429"):
            adapter.poll("up-1", self.job, self.root)
        denied.status = 404
        with self.assertRaisesRegex(RuntimeError, "404"):
            adapter.poll("up-1", self.job, self.root)
