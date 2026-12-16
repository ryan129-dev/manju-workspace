"""Concurrency and retry guards for billable generation jobs."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from server.app import Context
from server.generation_prompt import submitted_prompt
from server.store import Problem


class TestJobGuards(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.ctx = Context(self.root)
        self.store = self.ctx.store
        self.img = dict(shotId="SH-01", origin="shot", source="shot", kind="image", prompt="相同的生成要求")
        self.video = {**self.img, "source": "frame", "kind": "video"}
        env = patch.dict(os.environ, {"MANJU_GLOBALROUTER_API_KEY": ""})
        env.start()
        self.addCleanup(env.stop)

    def test_concurrent_tabs_alias_the_same_active_job_and_retries_survive_completion(self):
        requests = [{**self.img, "requestId": label} for label in ("tab-a", "tab-b", "tab-c")]
        with ThreadPoolExecutor(max_workers=3) as pool:
            rows = list(pool.map(self.store.create_job, requests))
        jid = rows[0]["id"]
        self.assertEqual({j["id"] for j in rows}, {jid})
        self.assertEqual(len(self.store.pending()), 1)
        self.store.transition(jid, "queued", "submitting")
        self.store.transition(jid, "submitting", "running", remote="mock")
        self.store.finish(jid, self.root/"fixture.png", None, {"model":"fixture"})
        rebuilt = Context(self.root).store
        for request in requests:
            job = rebuilt.create_job(request)
            self.assertEqual((job["id"], job["status"]), (jid, "completed"))
            with self.assertRaises(Problem):
                rebuilt.create_job({**request, "prompt":"different"})
        self.assertNotEqual(rebuilt.create_job({**self.img, "requestId":"new-take"})["id"], jid)

    def test_full_snapshot_changed_inputs_start_separate_jobs(self):
        first = self.store.create_job({**self.img, "requestId":"first"})["id"]
        snapshot = self.store.snapshot()
        snapshot["state"]["shots"][0]["duration"] = 6
        self.store.save(snapshot["revision"], snapshot["state"])
        duration = self.store.create_job({**self.img, "requestId":"different-duration"})["id"]
        snapshot = self.store.snapshot()
        graph = snapshot["state"]["graphs"][0]
        graph["edges"] = [edge for edge in graph["edges"] if edge["from"] != "ref-a"]
        self.store.save(snapshot["revision"], snapshot["state"])
        refs = self.store.create_job({**self.img, "requestId":"different-refs"})["id"]
        self.assertEqual(len({first, duration, refs}), 3)
        self.assertEqual(self.store.create_job({**self.img, "requestId":"first"})["id"], first)

    def test_previous_database_request_ids_are_recovered(self):
        initial = self.store.create_job({**self.img, "requestId":"old-request"})
        with self.store.connect(write=True) as db:
            db.execute("DROP TABLE job_requests")
            db.execute("UPDATE jobs SET spec=json_remove(spec,'$.submittedPrompt') WHERE id=?", (initial["id"],))
        rebuilt = Context(self.root).store
        self.assertEqual(rebuilt.create_job({**self.img, "requestId":"old-request"})["id"], initial["id"])
        preview = {"refs":["scene","character"], "prompt":submitted_prompt("image",self.img["prompt"])}
        alias = rebuilt.create_job({**self.img,"requestId":"new-alias","preview":preview})
        self.assertEqual(alias["id"], initial["id"])
        self.assertEqual(alias["inputs"], {"refs":preview["refs"],"prompt":self.img["prompt"],"exact":False})

    def test_gr25_explicit_keyframe_has_its_own_first_frame_receipt(self):
        request = {**self.video, 'origin':'frame'}
        old = self.store.create_job({**request, 'requestId':'old-first'})
        packet = self.store.snapshot()
        packet['state']['videoProfile'] = 'gr-seedance-2.5'
        self.store.save(packet['revision'], packet['state'])
        new = self.store.create_job({**request, 'requestId':'new-first'})
        self.assertNotEqual(old['id'], new['id'])
        self.assertEqual(new['inputs']['refs'], ['frame0'])
        self.assertEqual(new['inputs']['videoInputMode'], 'first_frame')
        self.assertEqual(self.store.create_job({**request, 'requestId':'old-first'}), old)
        with self.assertRaises(Problem):
            self.store.create_job({**request, 'source':'shot', 'requestId':'image-is-not-a-shot'})

    def test_canvas_submits_only_reviewed_inputs_and_preserves_original_receipt(self):
        raw = self.img['prompt']
        expected = {'refs':['scene','character'], 'prompt':submitted_prompt('image',raw)}
        request = {**self.img, 'preview':expected, 'requestId':'preview'}
        for wrong in ({**expected,'refs':['character','scene']}, {**expected,'prompt':raw+'（改动）'}):
            with self.assertRaises(Problem):
                self.store.create_job({**request,'preview':wrong})
        self.assertEqual(self.store.snapshot(True)['jobs'], [])
        accepted = self.store.create_job(request)
        self.assertEqual(accepted['inputs'], {**expected,'exact':True})
        snapshot = self.store.snapshot()
        g = snapshot['state']['graphs'][0]
        g['edges'] = [e for e in g['edges'] if not e['from'].startswith('ref-')]
        self.store.save(snapshot['revision'],snapshot['state'])
        self.assertEqual(self.store.create_job(request)['id'], accepted['id'])
        with self.assertRaises(Problem):
            self.store.create_job({**request,'requestId':'after-edit','preview':{**expected,'refs':[]}})

    def test_account_change_guard_allows_same_key_and_finished_jobs(self):
        keyfile = self.root/"功能/data/globalrouter.key"
        self.ctx.save_video_key({"apiKey":"account-a"})
        self.store.create_job({**self.img, "requestId":"active-image"})
        self.ctx.save_video_key({"apiKey":"account-b"})
        jid = self.store.create_job({**self.video, "requestId":"active-video"})["id"]
        for state, next_state in (("queued", "submitting"), ("submitting", "running"), ("running", "failed")):
            with self.subTest(state=state):
                self.assertEqual(self.ctx.save_video_key({"apiKey":" account-b "}), {"saved":True})
                with self.assertRaises(Problem) as caught:
                    self.ctx.save_video_key({"apiKey":"account-c"})
                self.assertEqual(caught.exception.status, 409)
                self.assertEqual(keyfile.read_text().strip(), "account-b")
                self.store.transition(jid, state, next_state)
        self.ctx.save_video_key({"apiKey":"account-c"})
        self.assertEqual(keyfile.read_text().strip(), "account-c")
        self.assertEqual(keyfile.stat().st_mode & 0o777, 0o600)

    def test_enqueue_waits_until_key_install_finishes(self):
        replacing, release, starting = threading.Event(), threading.Event(), threading.Event()
        install = self.ctx._write_video_key

        def slow_install(dest, key):
            replacing.set()
            if not release.wait(3):
                raise TimeoutError("test key install was not released")
            install(dest, key)

        def enqueue():
            starting.set()
            return self.store.create_job({**self.video, "requestId":"queued-after-rotation"})

        with patch.object(self.ctx, "_write_video_key", side_effect=slow_install), ThreadPoolExecutor(max_workers=2) as pool:
            rotation = pool.submit(self.ctx.save_video_key, {"apiKey":"account-a"})
            try:
                self.assertTrue(replacing.wait(2))
                job = pool.submit(enqueue)
                self.assertTrue(starting.wait(2))
                with self.assertRaises(FutureTimeout):
                    job.result(timeout=.12)
            finally:
                release.set()
            self.assertTrue(rotation.result(timeout=2)["saved"])
            self.assertEqual(job.result(timeout=2)["status"], "queued")


if __name__ == "__main__":
    unittest.main()
