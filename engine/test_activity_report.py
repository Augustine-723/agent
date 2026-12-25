"""Unit tests for unified deterministic activity_report.py."""
import json
import pathlib
import tempfile
import time
import unittest

import activity_report as ar


class TestActivityReport(unittest.TestCase):
    def test_natural_language_detection_and_windows(self):
        self.assertTrue(ar.is_activity_query("你今天做了什麼？"))
        self.assertTrue(ar.is_activity_query("What did you do this week?"))
        self.assertFalse(ar.is_activity_query("Check CPU usage now."))
        self.assertEqual(ar.detect_window("本週進度如何"), "week")
        self.assertEqual(ar.detect_window("What happened today?"), "today")
        self.assertEqual(ar.detect_window("過去 24 小時"), "24h")

    def test_distinguishes_completed_from_objectively_verified(self):
        now = time.time()
        with tempfile.TemporaryDirectory() as tmp:
            sd = pathlib.Path(tmp)
            (sd / "autodev_state.json").write_text(json.dumps({
                "paused": False,
                "sessions": [
                    {"started_at": now - 60, "outcome": "COMPLETED", "organization": {"mode": "single"}, "agent": "agy", "duration_s": 10.0},
                    {"started_at": now - 50, "outcome": "COMPLETED", "organization": {"mode": "deterministic"}, "agent": "none", "duration_s": 1.0},
                    {"started_at": now - 40, "outcome": "DISPUTED", "organization": {"mode": "peer_review"}, "agent": "agy", "duration_s": 12.0, "peer_review": {"provider": "codex"}},
                ],
            }))
            (sd / "autodev_backlog.json").write_text(json.dumps({"objectives": [{"id": "o-next", "status": "pending"}]}))
            data = ar.collect_activity("24h", now=now, state_dir=sd, repos=(), include_live_host=False)
            self.assertEqual(data["sessions_total"], 3)
            self.assertEqual(data["completed_sessions"], 2)
            self.assertEqual(data["objectively_verified"], 1)  # ONLY deterministic!
            self.assertEqual(data["disputed"], 1)
            zh = ar.format_report(data, zh=True)
            self.assertIn("完成 2", zh)
            self.assertIn("客觀驗證 1", zh)


if __name__ == "__main__":
    unittest.main()
