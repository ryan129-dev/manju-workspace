import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path

from asset_inventory import DATABASE, SAMPLES, main
from server.project_library import project_id
from server.store import Store, dump


class InventoryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.samples = self.root / SAMPLES
        self.store = Store(self.root / DATABASE, self.root, self.samples)

    def report(self, status=0, verify=True):
        args = ["--workspace", str(self.root)]
        if verify:
            args.append("--verify")
        output = io.StringIO()
        with redirect_stdout(output):
            result = main(args)
        self.assertEqual(result, status, output.getvalue())
        return output.getvalue()

    def test_seed_files_are_shared_and_need_no_import_metadata(self):
        self.samples.mkdir(parents=True)
        with self.store.connect() as db:
            _, state = self.store._read(db)
        for asset in state["assets"]:
            for url in (asset["url"], asset["image"]):
                (self.samples / Path(url).name).write_bytes(url.encode())
        sub = self.root / "项目/子项目"
        Store(sub / DATABASE, sub, self.samples)
        before = {p: p.stat().st_mtime_ns for p in self.root.rglob("*")}
        report = self.report()
        self.assertIn("核对 2 张视频封面", report)
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.root.rglob("*")})
        (self.samples / "keyart.webp").unlink()
        self.assertIn("clip 文件缺失", self.report(1))

    def add_image(self, store):
        file = Path("资产/本地导入/one/image.png")
        dest = store.root / file
        dest.parent.mkdir(parents=True)
        dest.write_bytes(b"image")
        asset = {"id": "one", "type": "image", "url": "/api/media/one",
                 "importSignature": ["image.png", "image", sha256(b"image").hexdigest()]}
        dest.with_name("meta.json").write_text(json.dumps(asset))
        with store.connect(True) as db:
            db.execute("UPDATE project SET body=?", (dump({"script": {"text": ""}, "assets": [asset]}),))
            db.execute("INSERT INTO media VALUES(?,?,NULL)", ("one", str(file)))
        return dest

    def test_duplicates_hash_mismatch_and_unregistered_project(self):
        image = self.add_image(self.store)
        sub = self.root / "项目/甲"
        self.add_image(Store(sub / DATABASE, sub, self.samples))
        (self.root / "项目/乙").mkdir()
        report = self.report()
        self.assertIn("#projects/" + project_id("甲"), report)
        self.assertNotIn(project_id("乙"), report)
        self.assertIn("未登记的项目目录有 乙", report)
        self.assertIn("1 组跨项目", report)
        image.write_bytes(b"changed")
        self.assertIn("SHA-256 不符", self.report(1))

    def test_missing_import_and_unsafe_sample_path(self):
        self.add_image(self.store)
        with self.store.connect(True) as db:
            db.execute("DELETE FROM media")
            _, state = self.store._read(db)
            state["assets"].append({"id": "bad", "type": "image", "url": "/design-media/../x.png"})
            self.store._write(db, state)
        report = self.report(1, verify=False)
        self.assertIn("one 没有媒体登记", report)
        self.assertIn("bad 没有媒体登记", report)


if __name__ == "__main__":
    unittest.main()
