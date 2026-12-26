import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest

import activity_report as ar


class TestActivityReport(unittest.TestCase):
    def test_natural_language_detection_and_windows(self):
        self.assertTrue(ar.is_activity_query("Duo 今天做了什麼？"))
        self.assertTrue(ar.is_activity_query("What did you do this week?"))
        self.assertFalse(ar.is_activity_query("Please fix the typo in README.md"))
        self.assertEqual(ar.detect_window("今天有什麼進度"), "today")
        self.assertEqual(ar.detect_window("What did Duo do this week?"), "week")
        self.assertEqual(ar.detect_window("過去 24 小時完成了什麼"), "24h")

    def test_evidence_tiers_never_trust_mode_or_exit_code(self):
        now = time.time()
        with tempfile.TemporaryDirectory() as td:
            sd = Path(td)
            r_tested = sd / "r_tested.md"
            r_tested.write_text("Ran 5 tests in 0.01s\n\nOK\n", encoding="utf-8")
            state = {
                "paused": False,
                "sessions": [
                    {
                        # Model agreement + textual test output WITHOUT structured acceptance_receipt
                        # must count as tested_capabilities (claim) but NOT objectively_verified.
                        "started_at": now - 100,
                        "outcome": "COMPLETED",
                        "exit_code": 0,
                        "agent": "agy",
                        "duration_s": 12.0,
                        "organization": {"mode": "single", "reason": "single_agent_sufficient"},
                        "receipt_file": str(r_tested),
                        "memory_recalled": True,
                        "peer_review": {"agreed": True, "verdict": "APPROVED"},
                    },
                    {
                        # Structured task-specific acceptance_receipt with actual tool receipts counts as verified.
                        "started_at": now - 80,
                        "outcome": "COMPLETED",
                        "exit_code": 0,
                        "agent": "agy",
                        "duration_s": 8.0,
                        "organization": {"mode": "single", "reason": "single_agent_sufficient"},
                        "acceptance_receipt": {"verified": True, "tool_receipts": ["test_ri004_http_acceptance:5/5"]},
                    },
                    {
                        # deterministic mode + exit_code=0 WITHOUT acceptance evidence must NOT count as verified
                        "started_at": now - 50,
                        "outcome": "COMPLETED",
                        "exit_code": 0,
                        "agent": "deterministic",
                        "duration_s": 1.0,
                        "organization": {"mode": "deterministic", "reason": "allowlisted_check"},
                    },
                ],
                "replans": [{"ts": now - 30, "outcome": "enqueued", "objective_id": "obj-next"}],
            }
            (sd / "autodev_state.json").write_text(json.dumps(state), encoding="utf-8")
            (sd / "autodev_backlog.json").write_text(json.dumps({"objectives": [{"id": "obj-next", "status": "pending"}]}), encoding="utf-8")
            con = sqlite3.connect(sd / "studio.sqlite")
            con.execute("CREATE TABLE dispatch17 (state TEXT)")
            con.executemany("INSERT INTO dispatch17 VALUES (?)", [("DONE",), ("RUNNING",)])
            con.commit()
            con.close()
            ri = sd / "RESEARCH_ISSUES.md"
            ri.write_text("## Open Issues\n### RI-004 — Black-box gap\n## Resolved Findings\n", encoding="utf-8")

            data = ar.collect_activity(
                "24h",
                now=now,
                state_dir=sd,
                repos=(),
                research_issues_path=ri,
                include_live_host=False,
            )
            self.assertEqual(data["sessions_total"], 3)
            self.assertEqual(data["completed_sessions"], 3)
            self.assertEqual(data["tested_capabilities"], 1)
            self.assertEqual(data["objectively_verified"], 1)
            self.assertEqual(data["user_visible_improvements"], 0)
            self.assertEqual(data["receipts_recorded"], 1)
            self.assertEqual(data["memory_recalled"], 1)
            self.assertEqual(data["replans_count"], 1)
            self.assertEqual(data["dispatch17_snapshot"], {"DONE": 1, "RUNNING": 1})
            self.assertEqual(data["open_research_issues"][0]["id"], "RI-004")

            txt = ar.format_report(data, zh=True)
            self.assertIn("已測試 **1**/3", txt)
            self.assertIn("獨立驗證 1", txt)
            self.assertIn("使用者可見改善 **0**", txt)
            self.assertIn("自主決策與理由", txt)
            self.assertIn("dispatch17", txt)
            self.assertIn("obj-next", txt)

    def test_config_defaults_and_override(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "activity_report_config.json"
            self.assertEqual(ar.load_config(cfg_path)["daily_time"], "22:00")
            cfg_path.write_text(json.dumps({"daily_time": "21:30", "weekly_enabled": False}), encoding="utf-8")
            loaded = ar.load_config(cfg_path)
            self.assertEqual(loaded["daily_time"], "21:30")
            self.assertFalse(loaded["weekly_enabled"])
            self.assertEqual(loaded["timezone"], "Asia/Taipei")

    def test_full_report_artifact_saved(self):
        with tempfile.TemporaryDirectory() as td:
            out = ar._save_full_report_artifact("digest-test/1", "full content", state_dir=td)
            self.assertTrue(out.is_file())
            self.assertEqual(out.read_text(encoding="utf-8"), "full content")


if __name__ == "__main__":
    unittest.main()
