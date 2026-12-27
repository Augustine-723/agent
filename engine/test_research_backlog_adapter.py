"""Hardened unit tests for engine/research_backlog_adapter.py (isolated temp files only)."""
import concurrent.futures
import hashlib
import json
import os
import tempfile
import unittest

import research_backlog_adapter as rba


class TestResearchBacklogAdapter(unittest.TestCase):
    def test_authorization_dedup_case_insensitive_and_bounded_import(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "research.json")
            dst = os.path.join(td, "autodev_backlog.json")
            with open(src, "w", encoding="utf-8") as f:
                json.dump({
                    "items": [
                        {"id": "done-1", "status": "completed", "approved_for_autodev": True},
                        {"id": "unapproved-1", "status": "queued", "hypothesis": "skip me"},
                        {"id": "DUP-1", "status": "queued", "approved_for_autodev": True, "hypothesis": "dup case"},
                        {"id": "ok-1", "status": "queued", "approved_for_autodev": True, "hypothesis": "H1", "priority": 1},
                        {"id": "ok-2", "status": "queued", "approved_for_autodev": True, "hypothesis": "H2", "priority": 2},
                    ]
                }, f)
            with open(dst, "w", encoding="utf-8") as f:
                json.dump({"objectives": [{"id": "dup-1", "status": "completed"}]}, f)

            dr = rba.adapt_research_backlog(src, dst, max_new=1, dry_run=True)
            self.assertEqual(dr["added_ids"], ["ok-1"])
            with open(dst, encoding="utf-8") as f:
                self.assertEqual(len(json.load(f)["objectives"]), 1)

            res1 = rba.adapt_research_backlog(src, dst, max_new=1, dry_run=False)
            self.assertEqual(res1["added_ids"], ["ok-1"])

            res2 = rba.adapt_research_backlog(src, dst, max_new=2, dry_run=False)
            self.assertEqual(res2["added_ids"], ["ok-2"])

            res3 = rba.adapt_research_backlog(src, dst, max_new=2, dry_run=False)
            self.assertEqual(res3["added_count"], 0)

    def test_concurrent_imports_never_duplicate_or_corrupt(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "research.json")
            dst = os.path.join(td, "autodev_backlog.json")
            with open(src, "w", encoding="utf-8") as f:
                json.dump({
                    "items": [
                        {"id": f"conc-{i}", "status": "queued", "approved_for_autodev": True, "hypothesis": f"H{i}"}
                        for i in range(6)
                    ]
                }, f)
            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
                futs = [ex.submit(rba.adapt_research_backlog, src, dst, max_new=6) for _ in range(6)]
                results = [f.result() for f in futs]
            total_added = sum(r["added_count"] for r in results)
            self.assertEqual(total_added, 6)
            with open(dst, encoding="utf-8") as f:
                ids = [o["id"] for o in json.load(f)["objectives"]]
            self.assertEqual(len(ids), 6)
            self.assertEqual(len(set(ids)), 6)

    def test_validate_completion_claim_rejects_missing_bad_sha_and_nonhex(self):
        with tempfile.TemporaryDirectory() as td:
            rp = os.path.join(td, "receipt.md")
            content = b"Ran 4 tests in 0.02s\n\nOK\n"
            with open(rp, "wb") as f:
                f.write(content)
            good_sha = hashlib.sha256(content).hexdigest()

            ok, _ = rba.validate_completion_claim({"id": "t1", "receipt_sha256": good_sha}, rp)
            self.assertTrue(ok)
            bad1, r1 = rba.validate_completion_claim({"id": "t1"}, os.path.join(td, "nope.md"))
            self.assertFalse(bad1)
            self.assertEqual(r1, "missing_receipt_file")
            bad2, r2 = rba.validate_completion_claim({"id": "t1", "receipt_sha256": "0" * 64}, rp)
            self.assertFalse(bad2)
            self.assertEqual(r2, "receipt_sha256_mismatch")
            bad3, r3 = rba.validate_completion_claim({"id": "t1", "receipt_sha256": "é" * 64}, rp)
            self.assertFalse(bad3)
            self.assertEqual(r3, "invalid_expected_sha256_format")


if __name__ == "__main__":
    unittest.main()
