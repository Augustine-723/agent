"""Integration tests for research_backlog_adapter using shared autodev_ctl.lock."""
import concurrent.futures
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

import autonomous_dev_loop as adl
import research_backlog_adapter as rba


class TestResearchBacklogAdapterSharedCtlLock(unittest.TestCase):
    def test_uses_exact_shared_ctl_lock_with_scheduler(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "research.json"
            dst = Path(td) / "autodev_backlog.json"
            worker_lock = Path(td) / "autodev.lock"
            expected_ctl = adl._ctl_lock_path(worker_lock)
            self.assertEqual(rba.shared_ctl_lock_path(dst, worker_lock), expected_ctl)
            src.write_text(json.dumps({
                "items": [{"id": "s-1", "status": "queued", "approved_for_autodev": True, "hypothesis": "h"}]
            }), encoding="utf-8")
            res = rba.adapt_research_backlog(src, dst, worker_lock_path=worker_lock, max_new=1)
            self.assertEqual(res["added_ids"], ["s-1"])
            self.assertTrue(expected_ctl.is_file())
            self.assertFalse(worker_lock.exists())  # Never acquires long-lived worker lock!

    def test_concurrent_imports_and_corrupt_backlog_handling(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "research.json"
            dst = Path(td) / "autodev_backlog.json"
            src.write_text(json.dumps({
                "items": [
                    {"id": f"c-{i}", "status": "queued", "approved_for_autodev": True, "hypothesis": f"H{i}"}
                    for i in range(6)
                ]
            }), encoding="utf-8")
            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
                results = list(ex.map(lambda _: rba.adapt_research_backlog(src, dst, max_new=6), range(6)))
            self.assertEqual(sum(r["added_count"] for r in results), 6)
            data = json.loads(dst.read_text(encoding="utf-8"))
            self.assertEqual(len(data["objectives"]), 6)

            # Corrupt JSON rejected rather than silently overwritten
            dst.write_text("{corrupt", encoding="utf-8")
            with self.assertRaises(json.JSONDecodeError):
                rba.adapt_research_backlog(src, dst, max_new=1)

    def test_symlink_escape_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            real_target = Path(td) / "outside.json"
            real_target.write_text('{"objectives": []}', encoding="utf-8")
            link = Path(td) / "autodev_backlog.json"
            os.symlink(real_target, link)
            src = Path(td) / "research.json"
            src.write_text(json.dumps({
                "items": [{"id": "sym-1", "status": "queued", "approved_for_autodev": True, "hypothesis": "h"}]
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                rba.adapt_research_backlog(src, link, max_new=1)

    def test_validate_completion_claim_strict(self):
        with tempfile.TemporaryDirectory() as td:
            rp = Path(td) / "receipt.md"
            raw = b"Ran 5 tests in 0.01s\n\nOK\n"
            rp.write_bytes(raw)
            good = hashlib.sha256(raw).hexdigest()
            self.assertTrue(rba.validate_completion_claim({"id": "t1", "receipt_sha256": good}, str(rp))[0])
            self.assertFalse(rba.validate_completion_claim({"id": "t1", "receipt_sha256": "é" * 64}, str(rp))[0])
            self.assertFalse(rba.validate_completion_claim({"id": "t1", "receipt_sha256": "0" * 64}, str(rp))[0])
            self.assertFalse(rba.validate_completion_claim({"id": "t1"}, str(Path(td) / "missing.md"))[0])


if __name__ == "__main__":
    unittest.main()
