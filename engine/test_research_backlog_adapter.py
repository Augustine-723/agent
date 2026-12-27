"""Unit tests for engine/research_backlog_adapter.py (isolated temp files only)."""
import json
import os
import tempfile
import unittest

import research_backlog_adapter as rba


class TestResearchBacklogAdapter(unittest.TestCase):
    def test_authorization_dedup_and_bounded_import(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "research.json")
            dst = os.path.join(td, "autodev_backlog.json")
            json.dump({
                "items": [
                    {"id": "done-1", "status": "completed", "approved_for_autodev": True},
                    {"id": "unapproved-1", "status": "queued", "hypothesis": "skip me"},
                    {"id": "dup-1", "status": "queued", "approved_for_autodev": True, "hypothesis": "already exists"},
                    {"id": "ok-1", "status": "queued", "approved_for_autodev": True, "hypothesis": "H1 test", "priority": 1},
                    {"id": "ok-2", "status": "queued", "approved_for_autodev": True, "hypothesis": "H2 test", "priority": 2},
                ]
            }, open(src, "w"))
            json.dump({
                "objectives": [{"id": "dup-1", "status": "completed"}]
            }, open(dst, "w"))

            # Dry run does not mutate target
            dr = rba.adapt_research_backlog(src, dst, max_new=1, dry_run=True)
            self.assertEqual(dr["added_ids"], ["ok-1"])
            self.assertEqual(len(json.load(open(dst))["objectives"]), 1)

            # Real run writes atomically and honors max_new=1
            res1 = rba.adapt_research_backlog(src, dst, max_new=1, dry_run=False)
            self.assertEqual(res1["added_ids"], ["ok-1"])
            objs = json.load(open(dst))["objectives"]
            self.assertEqual(len(objs), 2)
            self.assertTrue(objs[1]["requires_objective_receipt"])

            # Second run picks ok-2 without duplicating ok-1 or dup-1
            res2 = rba.adapt_research_backlog(src, dst, max_new=2, dry_run=False)
            self.assertEqual(res2["added_ids"], ["ok-2"])

            # Third run is idempotent no-op
            res3 = rba.adapt_research_backlog(src, dst, max_new=2, dry_run=False)
            self.assertEqual(res3["added_count"], 0)


if __name__ == "__main__":
    unittest.main()
