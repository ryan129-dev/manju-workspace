from contextlib import ExitStack
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from server import video_provider as video


class Response(io.BytesIO):
    def __init__(self, content):
        super().__init__(content)
        self.headers = {"Content-Length": str(len(content))}


def packet(payload):
    return Response(json.dumps(payload).encode())


class VideoProviderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.keyfile = self.root / "globalrouter.key"
        stack=ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(video, "KEY_FILE", self.keyfile))
        stack.enter_context(patch.dict(os.environ, {"MANJU_GLOBALROUTER_API_KEY": ""}))
        self.job = {"id": "job-one", "prompt": "镜头缓缓推近", "duration": 2.75, "ratio": "16:9"}
        self.frame = self.root / "frame.webp"
        self.frame.write_bytes(b"RIFF" + b"\x00"*4 + b"WEBP" + b"fixture")

    def test_unconfigured_does_not_borrow_generic_key_or_contact_gateway(self):
        with patch.dict(os.environ, {"GLOBALROUTER_API_KEY": "unrelated", "GR_API_KEY": "unrelated"}), \
                patch.object(video, "build_opener") as opener:
            cap = video.capability()
            opener.assert_not_called()
        self.assertFalse(cap["available"])
        self.assertIn("MANJU_GLOBALROUTER_API_KEY", cap["detail"])

    def test_capability_reads_changed_project_key_and_requires_model(self):
        self.keyfile.write_text("fixture-one\n")
        self.assertEqual(video._key(), "fixture-one")
        self.keyfile.write_text("fixture-two")
        self.assertEqual(video._key(), "fixture-two")
        with patch.object(video, "_json", side_effect=[{"data":[]},{"data":[{"id":video.MODEL}]}]):
            self.assertFalse(video.capability()["available"])
            self.assertTrue(video.capability()["available"])

    def test_sd25_capability_checks_its_own_catalog_entry(self):
        with patch.object(video, "_json", side_effect=[{"data":[{"id":video.MODEL}]},
                                                      {"data":[{"id":"doubao-seedance-2.5"}]}]):
            unavailable = video.capability(video.PROFILE_SD25)
            self.assertFalse(unavailable["available"])
            self.assertEqual(unavailable["videoProfile"], video.PROFILE_SD25)
            self.assertEqual(unavailable["maxReferenceImages"], 30)
            self.assertTrue(video.capability(video.PROFILE_SD25)["available"])

    def test_submits_an_uploaded_first_frame_with_stable_job_id(self):
        self.keyfile.write_text("fixture")
        with patch.object(video, "_request", side_effect=[packet({"url":"https://example.invalid/frame.webp"}),
                                                           packet({"id":"upstream_task_one"})]) as send:
            self.assertEqual(video.submit(self.job, [self.frame]), "upstream_task_one")
        first, second = send.call_args_list
        self.assertEqual(first.args[0], "/uploads")
        self.assertIn(self.frame.read_bytes(), first.kwargs["body"])
        self.assertEqual(second.args[0], "/videos")
        self.assertEqual(second.kwargs["job_id"], "job-one")
        body = json.loads(second.kwargs["body"])
        self.assertEqual(body["duration"], 4)
        self.assertEqual(body["frame_images"], [{"type":"image_url", "frame_type":"first_frame",
                                                "image_url":{"url":"https://example.invalid/frame.webp"}}])
        self.assertEqual(body["prompt"], self.job["prompt"])
        self.assertEqual((body["model"], body["resolution"], body["generate_audio"]),
                         ("doubao-seedance-2.0", "720p", False))

    def test_sd25_multimodal_uploads_all_references_in_prompt_order(self):
        self.keyfile.write_text("fixture")
        job = {**self.job, "videoProfile":video.PROFILE_SD25, "videoInputMode":"reference", "duration":5}
        refs = [self.root/name for name in ("keeper.png", "swordsman.png", "bridge.png")]
        urls = ["https://example.invalid/"+p.name for p in refs]
        with patch.object(video, "_upload", side_effect=urls) as upload, \
                patch.object(video, "_json", return_value={"id":"sd25_task"}) as create:
            self.assertEqual(video.submit(job, refs), "sd25_task")
        self.assertEqual([call.args[0] for call in upload.call_args_list], refs)
        self.assertEqual(create.call_args.args, ("/videos",))
        self.assertEqual(create.call_args.kwargs["job_id"], job["id"])
        body = json.loads(create.call_args.kwargs["body"])
        self.assertEqual(body, {
            "model":"doubao-seedance-2.5", "resolution":"480p", "aspect_ratio":"16:9",
            "duration":5, "generate_audio":True, "prompt":job["prompt"],
            "provider":{"provider_id":"doubao","options":{"doubao":{"omni_reference_task_type":"reference","output_format":"mp4"}}},
            "input_references":[{"type":"image_url","image_url":{"url":url}} for url in urls],
        })

    def test_sd25_first_frame_follows_source_ratio_and_retains_profile_on_poll(self):
        self.keyfile.write_text("fixture")
        job = {**self.job, "videoProfile":video.PROFILE_SD25, "duration":29.5}
        with patch.object(video, "_upload", return_value="https://example.invalid/frame"), \
                patch.object(video, "_json", return_value={"id":"gr_test"}) as create:
            video.submit(job,[self.frame])
        body = json.loads(create.call_args.kwargs["body"])
        self.assertEqual((body["aspect_ratio"], body["duration"], body["frame_images"][0]["frame_type"]),
                         ("adaptive",30,"first_frame"))
        self.assertNotIn("input_references",body)
        with patch.object(video, "_json", return_value={"status":"completed"}), \
                patch.object(video, "_save_video", return_value={}):
            result = video.poll("gr_test",job,self.root)
        self.assertEqual(result["model"],"doubao-seedance-2.5")
        self.assertEqual(result["provider"],"GlobalRouter · Seedance 2.5")

    def test_invalid_sd25_reference_count_or_duration_does_not_upload(self):
        job = {**self.job, "videoProfile":video.PROFILE_SD25, "videoInputMode":"reference"}
        with patch.object(video, "_request") as req, patch.object(video, "_upload") as upload:
            for duration, count in [(5,0),(5,31),(31,1)]:
                with self.subTest(duration=duration,count=count), self.assertRaises(RuntimeError):
                    video.submit({**job, "duration":duration},[self.frame]*count)
            upload.assert_not_called()
            req.assert_not_called()

    def test_invalid_inputs_stop_before_upload(self):
        with patch.object(video, "_request") as req:
            for value, frames in [(16, [self.frame]), (0, [self.frame]), (4, []), (4, [self.frame]*2)]:
                with self.subTest(value=value, frames=len(frames)), self.assertRaises(RuntimeError):
                    video.submit({**self.job, "duration":value}, frames)
            req.assert_not_called()

    def test_poll_pending_transient_and_terminal_states(self):
        with patch.object(video, "_request", side_effect=[packet({"status":"in_progress"}),
               ConnectionError("HTTP 429"), packet({"status":"failed","error":{"code":"CONTENT_REJECTED"}})]):
            self.assertIsNone(video.poll("upstream_one", self.job, self.root))
            with self.assertRaisesRegex(ConnectionError, "429"):
                video.poll("upstream_one", self.job, self.root)
            with self.assertRaisesRegex(RuntimeError, "CONTENT_REJECTED"):
                video.poll("upstream_one", self.job, self.root)

    @unittest.skipUnless(shutil.which("ffprobe") or Path("/opt/homebrew/bin/ffprobe").exists(), "ffprobe required")
    def test_verified_media_is_saved_atomically_and_invalid_file_preserves_it(self):
        ffmpeg = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
        if not Path(ffmpeg).is_file():
            self.skipTest("ffmpeg required to synthesize the fixture")
        sample = self.root / "fixture.mp4"
        subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "color=black:s=32x32:d=0.2",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(sample)], check=True, timeout=15)
        content = sample.read_bytes()
        with patch.object(video, "_request", side_effect=[packet({"status":"completed"}), Response(content),
                                                          packet({"status":"completed"}), Response(b"bad response")]):
            result = video.poll("upstream_one", self.job, self.root)
            self.assertEqual(result["file"].read_bytes(), content)
            self.assertFalse(result["transcoded"])
            self.assertGreater(result["duration"], 0)
            self.assertEqual(result["model"], video.MODEL)
            with self.assertRaisesRegex(RuntimeError, "MP4"):
                video.poll("upstream_one", self.job, self.root)
            self.assertEqual(result["file"].read_bytes(), content)

    def test_non_h264_mp4_becomes_browser_video(self):
        ffmpeg = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
        ffprobe = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"
        for codec, encoder, with_audio in (("hevc","libx265",True), ("mpeg4","mpeg4",False)):
            with self.subTest(codec=codec):
                src = self.root / (codec + ".mp4")
                args = [ffmpeg, "-v", "error", "-nostdin", "-f", "lavfi", "-i", "color=blue:s=64x48:r=8"]
                if with_audio:
                    args += ["-f", "lavfi", "-i", "sine=frequency=440"]
                args += ["-c:v", encoder]
                if codec == "hevc":
                    args += ["-x265-params", "log-level=error:pools=1"]
                subprocess.run([*args, "-t", "0.5", "-pix_fmt", "yuv420p", str(src)],
                               check=True, timeout=30, capture_output=True)
                raw = src.read_bytes()
                with patch.object(video, "_request", side_effect=[packet({"status":"completed"}), Response(raw)]):
                    result = video.poll("same_remote", self.job, self.root)
                self.assertEqual(result["sourceCodec"], codec)
                self.assertTrue(result["transcoded"])
                self.assertEqual(result["outputSize"], "64x48")
                self.assertAlmostEqual(result["duration"], .5, places=2)
                metadata = subprocess.check_output([ffprobe, "-v", "error", "-protocol_whitelist", "file,pipe",
                    "-show_entries", "stream=codec_name,pix_fmt", "-of", "json", str(result["file"])], timeout=20)
                tracks = json.loads(metadata)["streams"]
                self.assertEqual(tracks[0], {"codec_name": "h264", "pix_fmt": "yuv420p"})
                self.assertEqual([t["codec_name"] for t in tracks[1:]], ["aac"] if with_audio else [])

    def test_download_limits_preserve_installed_file_on_rejection(self):
        target = self.root / "same_remote.mp4"
        target.write_bytes(b"existing")
        for declared in (False, True):
            body = Response(bytes(10))
            if not declared:
                body.headers.clear()
            with self.subTest(declared=declared), patch.object(video, "_request", return_value=body), \
                    patch.object(video, "MAX_VIDEO_BYTES", 6), self.assertRaisesRegex(RuntimeError, "下载大小"):
                video._save_video("same_remote", self.root)
            self.assertEqual(target.read_bytes(), b"existing")
        with patch.object(video, "_request", return_value=Response(b"abc")), \
                patch.object(video.time, "monotonic", side_effect=[0,1000]), self.assertRaisesRegex(ConnectionError, "超时"):
            video._save_video("same_remote", self.root)
        self.assertEqual(target.read_bytes(), b"existing")


if __name__ == "__main__":
    unittest.main()
