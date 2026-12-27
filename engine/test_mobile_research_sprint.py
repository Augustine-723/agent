"""Strict acceptance tests closing all 6 review findings on 6e764aa."""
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

    def test_real_scope_and_take_budget_priority_and_durable_checkpoint(self):
        # Submit low-priority short health check first
        short_tid = runtime19.submit(
            None,
            "Check system health",
            request_id="dec27-short-check",
            system_inspection=True,
            allow_readonly_tools=True,
        )
        # Submit Dec 27 owner multi-part research task second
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

        # Verify actual dispatch17.scope() ceiling allows 300s / retry_limit=2
        with store.transaction(write=False) as db:
            _, sys_policy = dispatch17.scope(db, "system-inspection")
        self.assertEqual(sys_policy["seconds"], 300)
        self.assertEqual(sys_policy["retry_limit"], 2)

        # Real _take() MUST select owner research task (priority 80) BEFORE short task (priority 50)
        # and grant effective timeout=300 (NOT clamped to 150!)
        taken1 = dispatch17._take({"agy": True, "codex": True}, project_filter="system-inspection")
        self.assertIsNotNone(taken1)
        self.assertEqual(taken1["task_id"], tid)
        self.assertEqual(taken1["timeout"], 300)
        with store.transaction(write=False) as db:
            db_r1 = dict(db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone())
        self.assertEqual(db_r1["attempts"], 1)

        # Attach simulated worker_identity and simulate Attempt 1 timing out
        expected_input_id = hashlib.sha256(f"system-inspection|{tid}|{prompt}".encode("utf-8")).hexdigest()
        worker_id = {"pid": 99999, "host": "host-a", "boot_id": "boot-1"}
        with store.transaction() as db:
            ctx = json.loads(taken1["context"])
            ctx["worker_identity"] = worker_id
            db.execute("UPDATE dispatch17 SET state='RUNNING', context=? WHERE task_id=?", (json.dumps(ctx), tid))
            taken1 = dict(db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone())

        r1 = dispatch17._finish(taken1, None, None, "CLI timed out", None)
        self.assertEqual(r1["state"], "QUEUED")
        with store.transaction(write=False) as db:
            after_t1 = db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone()
        cp = json.loads(after_t1["context"])["checkpoint"]
        self.assertEqual(cp["schema_version"], 1)
        self.assertEqual(cp["input_identity"], expected_input_id)
        self.assertEqual(cp["worker_identity"], worker_id)
        self.assertEqual(cp["last_run_token"], db_r1["run_token"])
        self.assertIsInstance(cp["completed_findings"], list)
        self.assertIsInstance(cp["intermediate_artifacts"], list)
        self.assertIsInstance(cp["remaining_objectives"], list)
        self.assertEqual(cp["failed_attempt"], 1)

        # Advance retry_at to verify Attempt 2 REALLY passes _take() (effective retry_limit=2, timeout=300)
        with store.transaction() as db:
            db.execute("UPDATE dispatch17 SET retry_at=0 WHERE task_id=?", (tid,))
        taken2 = dispatch17._take({"agy": True, "codex": True}, project_filter="system-inspection")
        self.assertIsNotNone(taken2)
        self.assertEqual(taken2["task_id"], tid)
        self.assertEqual(taken2["timeout"], 300)
        with store.transaction() as db:
            db.execute("UPDATE dispatch17 SET state='RUNNING' WHERE task_id=?", (tid,))
            db_r2 = dict(db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone())
        self.assertEqual(db_r2["attempts"], 2)

        finding_text = "Completed 3 prioritized improvements with falsifiable hypotheses."
        r2 = dispatch17._finish(db_r2, {"finding": finding_text, "artifacts": []}, "sess-2", "", 0)
        self.assertEqual(r2["state"], "COMPLETED")

        # Short health check still runs with bounded 150s timeout
        taken_short = dispatch17._take({"agy": True, "codex": True}, project_filter="system-inspection")
        self.assertIsNotNone(taken_short)
        self.assertEqual(taken_short["task_id"], short_tid)
        self.assertEqual(taken_short["timeout"], 150)

        # Verify durable deliverable SHA-256 round-trip
        src = self.tmp / "report.md"
        src.write_text(finding_text, encoding="utf-8")
        reg = runtime19.register_deliverable("system-inspection", str(src), task_id=tid)
        cand, _, sha, _ = runtime19.open_deliverable("system-inspection", "report.md", task_id=tid, version=reg["version"])
        self.assertEqual(sha, hashlib.sha256(finding_text.encode("utf-8")).hexdigest())
        self.assertEqual(Path(cand).read_text(encoding="utf-8"), finding_text)

    def test_exact_dec27_chinese_message_through_handle_message(self):
        rt = mock.Mock()
        rt.submit.return_value = "task-submitted-1"
        cfg = dc.DiscordAuthConfig(
            owner_user_ids=frozenset({"owner-1"}),
            allowed_channel_ids=frozenset({"chan-1"}),
            approval_secret="secret",
            allow_dm=False,
            default_project_id="system-inspection",
        )
        comp = dc.DiscordCompanion(cfg, runtime_mod=rt)

        # Exact Dec 27 mobile message MUST route to activity_report (window=today) via handle_message()
        res_rep = comp.handle_message(
            user_id="owner-1",
            channel_id="chan-1",
            text="幫我整理今天的自主開發活動報告",
            is_dm=False,
        )
        self.assertTrue(res_rep["ok"], res_rep)
        self.assertEqual(res_rep["action"], "activity_report")
        self.assertEqual(res_rep["window"], "today")
        rt.submit.assert_not_called()

        # Concrete Chinese research task must NOT be misrouted as activity_report
        self.assertFalse(ar.is_activity_query("幫我研究如何提升 DuoAI 的自主問題發現與長期記憶能力"))

    def test_autodev_status_distinguishes_fresh_and_stale_quota(self):
        cfg = dc.DiscordAuthConfig(
            owner_user_ids=frozenset({"owner-1"}),
            allowed_channel_ids=frozenset({"chan-1"}),
            approval_secret="secret",
            allow_dm=False,
            default_project_id="system-inspection",
        )
        comp = dc.DiscordCompanion(cfg, runtime_mod=mock.Mock())
        now = time.time()

        # Case 1: Fresh observation -> quota_stale=False
        sd_fresh = self.tmp / "autodev_fresh"
        sd_fresh.mkdir()
        (sd_fresh / "autodev_state.json").write_text(json.dumps({"paused": False, "sessions": []}), encoding="utf-8")
        (sd_fresh / "autodev_backlog.json").write_text(json.dumps({"objectives": [{"id": "a", "status": "completed"}]}), encoding="utf-8")
        (sd_fresh / "autodev_quota_ledger.json").write_text(
            json.dumps({
                "updated_at": now - 30,
                "last_decision": {"idle_reason": "no_pending_work_surplus_replan", "recommended_interval_s": 900, "next_tick_at": now + 600},
                "providers": {
                    "agy": {"windows": {"short": {"left_pct": 92.5, "at": now - 30}, "weekly": {"left_pct": 51.0, "at": now - 30}}},
                },
            }),
            encoding="utf-8",
        )
        res_fresh = comp._autodev_control("status", state_dir=sd_fresh)
        self.assertTrue(res_fresh["ok"])
        self.assertFalse(res_fresh["quota_stale"])
        self.assertIn("即時觀測", res_fresh["reply"])

        # Case 2: Stale observation (2 hours old) -> quota_stale=True
        sd_stale = self.tmp / "autodev_stale"
        sd_stale.mkdir()
        (sd_stale / "autodev_state.json").write_text(json.dumps({"paused": False, "sessions": []}), encoding="utf-8")
        (sd_stale / "autodev_backlog.json").write_text(json.dumps({"objectives": []}), encoding="utf-8")
        (sd_stale / "autodev_quota_ledger.json").write_text(
            json.dumps({
                "updated_at": now - 7200,
                "last_decision": {"idle_reason": "no_pending_work", "recommended_interval_s": 3600, "next_tick_at": now + 300},
                "providers": {
                    "agy": {"windows": {"short": {"left_pct": 80.0, "at": now - 7200}, "weekly": {"left_pct": 50.0, "at": now - 7200}}},
                },
            }),
            encoding="utf-8",
        )
        res_stale = comp._autodev_control("status", state_dir=sd_stale)
        self.assertTrue(res_stale["ok"])
        self.assertTrue(res_stale["quota_stale"])
        self.assertIn("已過期", res_stale["reply"])


if __name__ == "__main__":
    unittest.main()
