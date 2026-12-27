"""End-to-end acceptance tests for the P0 Mobile Autonomous Research Reliability Sprint."""
import hashlib
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import activity_report as ar
import discord_companion as dc
import dispatch17
import research17 as store
import runtime19
import studio


class TestMobileResearchSprint(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self._orig_root = studio.ROOT
        studio.ROOT = self.tmp / "state"
        studio.ROOT.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        studio.ROOT = self._orig_root
        self._tmp.cleanup()

    def test_dec27_long_horizon_research_gets_priority_checkpoint_recovery_and_exceeds_150s(self):
        prompt = (
            "幫我研究如何提升 DuoAI 的自主問題發現、適應性多代理協作、長期記憶與持續學習能力。\n\n"
            "檢查現有架構及過往實驗證據，找出最有價值的三項改善方向，提出可證偽假說與驗收方法。"
        )
        tid = runtime19.submit(
            None,
            prompt,
            request_id="dec27-mobile-research",
            system_inspection=True,
            allow_readonly_tools=True,
        )
        with store.transaction(write=False) as db:
            row = db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["timeout"], 300)
        self.assertEqual(row["retry_limit"], 2)
        self.assertGreaterEqual(row["priority"], 80)

        # Short health check stays bounded at 150s / retry_limit=1
        short_tid = runtime19.submit(
            None,
            "Check system health",
            request_id="dec27-short-check",
            system_inspection=True,
            allow_readonly_tools=True,
        )
        with store.transaction(write=False) as db:
            srow = db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (short_tid,)).fetchone()
        self.assertEqual(srow["timeout"], 150)
        self.assertEqual(srow["retry_limit"], 1)

        # Simulate Attempt 1 timing out (>150s logical step) -> durable checkpoint persisted & QUEUED
        with store.transaction() as db:
            db.execute(
                "UPDATE dispatch17 SET state='RUNNING', attempts=1, run_token='tok-1', agent_id='agy' WHERE task_id=?",
                (tid,),
            )
            row1 = dict(db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone())
        r1 = dispatch17._finish(row1, None, None, "CLI timed out", None)
        self.assertEqual(r1["state"], "QUEUED")
        with store.transaction(write=False) as db:
            after_t1 = db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone()
        ctx1 = json.loads(after_t1["context"])
        self.assertEqual(ctx1["checkpoint"]["stage"], "timeout_recovery")
        self.assertEqual(ctx1["checkpoint"]["failed_attempt"], 1)
        self.assertIn("timed out", ctx1["checkpoint"]["resume_hint"])

        # Simulate Attempt 2 resuming from checkpoint and completing cleanly
        with store.transaction() as db:
            db.execute(
                "UPDATE dispatch17 SET state='RUNNING', attempts=2, run_token='tok-2', agent_id='agy' WHERE task_id=?",
                (tid,),
            )
            row2 = dict(db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone())
        finding_text = "Completed 3 prioritized improvements with falsifiable hypotheses."
        r2 = dispatch17._finish(
            row2,
            {"finding": finding_text, "artifacts": []},
            "sess-2",
            "",
            0,
        )
        self.assertEqual(r2["state"], "COMPLETED")
        # Register & verify durable deliverable integrity
        src = self.tmp / "report.md"
        src.write_text(finding_text, encoding="utf-8")
        reg = runtime19.register_deliverable("system-inspection", str(src), task_id=tid)
        cand, _, sha, _ = runtime19.open_deliverable("system-inspection", "report.md", task_id=tid, version=reg["version"])
        self.assertEqual(sha, hashlib.sha256(finding_text.encode("utf-8")).hexdigest())
        self.assertEqual(Path(cand).read_text(encoding="utf-8"), finding_text)

    def test_chinese_activity_report_routing_and_task_separation(self):
        for q in (
            "今天做了什麼",
            "總結今天的進度",
            "最近有什麼成果",
            "給我看看今日摘要",
            "過去24小時工作報告",
            "這週完成了什麼",
        ):
            self.assertTrue(ar.is_activity_query(q), f"Expected activity query match for: {q}")

        # Explicit multi-part research task must NOT be misclassified as activity report
        task_msg = "幫我研究如何提升 DuoAI 的自主問題發現與長期記憶能力"
        self.assertFalse(ar.is_activity_query(task_msg))

    def test_autodev_status_surfaces_live_quota_ledger_and_cooldown(self):
        sd = self.tmp / "autodev_state"
        sd.mkdir()
        (sd / "autodev_state.json").write_text(json.dumps({"paused": False, "sessions": []}), encoding="utf-8")
        (sd / "autodev_backlog.json").write_text(json.dumps({"objectives": [{"id": "a", "status": "completed"}]}), encoding="utf-8")
        now = time.time()
        (sd / "autodev_quota_ledger.json").write_text(
            json.dumps({
                "last_decision": {
                    "idle_reason": "no_pending_work_surplus_replan",
                    "recommended_interval_s": 900,
                    "next_tick_at": now + 600,
                },
                "providers": {
                    "agy": {"windows": {"short": {"left_pct": 92.5}, "weekly": {"left_pct": 51.0}}},
                    "codex": {"windows": {"short": {"left_pct": 100.0}, "weekly": {"left_pct": 95.0}}},
                },
            }),
            encoding="utf-8",
        )
        cfg = dc.DiscordAuthConfig(
            owner_user_ids=frozenset({"owner-1"}),
            allowed_channel_ids=frozenset({"chan-1"}),
            approval_secret="secret",
            allow_dm=False,
            default_project_id="system-inspection",
        )
        comp = dc.DiscordCompanion(cfg, runtime_mod=mock.Mock())
        res = comp._autodev_control("status", state_dir=sd)
        self.assertTrue(res["ok"])
        self.assertEqual(res["action"], "autodev_status")
        self.assertIn("no_pending_work_surplus_replan", res["reply"])
        self.assertIn("900s", res["reply"])
        self.assertIn("agy 5h:92.5% / 週:51.0%", res["reply"])
        self.assertIn("codex 5h:100.0% / 週:95.0%", res["reply"])


if __name__ == "__main__":
    unittest.main()
