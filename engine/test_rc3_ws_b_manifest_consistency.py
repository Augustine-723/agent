"""Workstream B artifact consistency regression tests (reproduced on 47dc9eb first)."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import runtime19
import studio


class TestRC3WSBManifestConsistency(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self._orig_root = studio.ROOT
        studio.ROOT = self.tmp / "state"
        studio.ROOT.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        studio.ROOT = self._orig_root
        self._tmp.cleanup()

    def _reg(self, pid, tid, text):
        p = self.tmp / f"{tid}_{len(text)}" / "report.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return runtime19.register_deliverable(pid, str(p), task_id=tid)

    def test_empty_manifest_with_existing_task_files_raises(self):
        pid = runtime19.project("wsb-empty", "Empty Manifest", "Detect [] vs _tasks/")
        self._reg(pid, "t-1", "important-v1")
        mp = studio.ROOT / "workspaces" / pid / "artifacts" / "_manifest.json"
        mp.write_text("[]", encoding="utf-8")
        with self.assertRaises(RuntimeError):
            runtime19.deliverables(pid, task_id="t-1")

    def test_manifest_rollback_hiding_v2_on_disk_raises_never_downgrades(self):
        pid = runtime19.project("wsb-rollback", "Rollback", "Detect rolled-back manifest")
        r1 = self._reg(pid, "t-1", "content-v1")
        r2 = self._reg(pid, "t-1", "content-v2")
        self.assertEqual((r1["version"], r2["version"]), (1, 2))
        mp = studio.ROOT / "workspaces" / pid / "artifacts" / "_manifest.json"
        # Roll back manifest to ONLY v1 while v2 file still sits on disk!
        mp.write_text(json.dumps([r1]), encoding="utf-8")
        with self.assertRaises(RuntimeError):
            runtime19.deliverables(pid, task_id="t-1")

    def test_pure_text_project_with_empty_manifest_and_no_tasks_dir_ok(self):
        pid = runtime19.project("wsb-text", "Text Only", "No artifacts")
        art_dir = studio.ROOT / "workspaces" / pid / "artifacts"
        art_dir.mkdir(parents=True, exist_ok=True)
        (art_dir / "_manifest.json").write_text("[]", encoding="utf-8")
        self.assertEqual(runtime19.deliverables(pid), [])

    def test_malformed_entry_for_task_b_does_not_block_healthy_task_a(self):
        pid = runtime19.project("wsb-isolate", "Task Isolation", "Isolate malformed task")
        ra = self._reg(pid, "task-a", "healthy-a")
        rb = self._reg(pid, "task-b", "broken-b")
        mp = studio.ROOT / "workspaces" / pid / "artifacts" / "_manifest.json"
        entries = json.loads(mp.read_text(encoding="utf-8"))
        for e in entries:
            if e.get("task_id") == "task-b":
                e.pop("relpath", None)
        mp.write_text(json.dumps(entries), encoding="utf-8")
        # Healthy task-a MUST still succeed when queried specifically!
        da = runtime19.deliverables(pid, task_id="task-a")
        self.assertEqual(len(da), 1)
        self.assertEqual(da[0]["sha256"], ra["sha256"])
        # Broken task-b MUST still raise RuntimeError!
        with self.assertRaises(RuntimeError):
            runtime19.deliverables(pid, task_id="task-b")

    def test_retry_registration_after_interrupted_orphan_does_not_fail_or_overwrite(self):
        pid = runtime19.project("wsb-orphan", "Orphan Retry", "Handle orphan v1 on disk")
        art_dir = studio.ROOT / "workspaces" / pid / "artifacts"
        orphan = art_dir / "_tasks" / "t-o" / "v1" / "report.md"
        orphan.parent.mkdir(parents=True, exist_ok=True)
        orphan.write_text("interrupted-partial", encoding="utf-8")
        src = self.tmp / "fresh" / "report.md"
        src.parent.mkdir(parents=True, exist_ok=True)
        src.write_text("clean-retry", encoding="utf-8")
        reg = runtime19.register_deliverable(pid, str(src), task_id="t-o")
        self.assertEqual(reg["version"], 2, "must allocate v2 without overwriting orphaned v1")
        got = runtime19.deliverable(pid, "report.md", task_id="t-o", version=2, expected_sha256=reg["sha256"])
        self.assertEqual(got["content"], "clean-retry")


if __name__ == "__main__":
    unittest.main()
