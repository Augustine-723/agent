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

    def test_mid_execution_checkpoint_fencing_tamper_rejection_and_resume_consumption(self):
        prompt = (
            "幫我研究如何提升 DuoAI 的自主問題發現、適應性多代理協作、長期記憶與持續學習能力。\n\n"
            "檢查現有架構及過往實驗證據，找出最有價值的三項改善方向，提出可證偽假說與驗收方法。"
        )
        tid = runtime19.submit(
            None,
            prompt,
            request_id="dec27-cp-midrun",
            system_inspection=True,
            allow_readonly_tools=True,
        )
        t1 = dispatch17._take({"agy": True, "codex": True}, project_filter="system-inspection")
        worker_id = {"pid": 42424, "host": "host-a", "boot_id": "boot-x"}
        with store.transaction() as db:
            ctx = json.loads(t1["context"])
            ctx["worker_identity"] = worker_id
            db.execute("UPDATE dispatch17 SET state='RUNNING', context=? WHERE task_id=?", (json.dumps(ctx), tid))
            r1 = dict(db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone())

        # Persist real intermediate finding & artifact inside AUTHORIZED task-specific checkpoint dir
        task_ckpt_dir = dispatch17._task_checkpoint_dir("system-inspection", tid)
        task_ckpt_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        step1_art = task_ckpt_dir / "step1_notes.md"
        orig_bytes = b"# Step 1 Findings\nVerified dispatch17 scope ceiling and owner priority.\n"
        step1_art.write_bytes(orig_bytes)
        expected_step1_sha = hashlib.sha256(orig_bytes).hexdigest()

        # Artifact outside task-specific checkpoint scope MUST be rejected
        outside_art = self.tmp / "outside.md"
        outside_art.write_bytes(b"outside scope")
        with self.assertRaises(ValueError):
            dispatch17.record_checkpoint(
                "system-inspection", tid, r1["run_token"], intermediate_artifacts=[outside_art]
            )

        # Stale/wrong fencing token MUST be rejected
        bad_cp = dispatch17.record_checkpoint(
            "system-inspection", tid, "wrong-token", completed_findings=["should not save"]
        )
        self.assertFalse(bad_cp["ok"])
        self.assertEqual(bad_cp["reason"], "fenced_out_or_not_running")

        # Valid fenced mid-execution checkpoint succeeds
        ok_cp = dispatch17.record_checkpoint(
            "system-inspection",
            tid,
            r1["run_token"],
            completed_findings=["Audited dispatch17.scope() and runtime19.submit()"],
            intermediate_artifacts=[step1_art],
            remaining_objectives=["Synthesize 3 falsifiable hypotheses"],
            stage="step1_complete",
        )
        self.assertTrue(ok_cp["ok"])
        self.assertEqual(ok_cp["checkpoint"]["worker_identity"], worker_id)
        self.assertEqual(ok_cp["checkpoint"]["intermediate_artifacts"][0]["sha256"], expected_step1_sha)

        # Simulate timeout after meaningful progress -> checkpoint fields MUST survive!
        fin1 = dispatch17._finish(r1, None, None, "CLI timed out", None)
        self.assertEqual(fin1["state"], "QUEUED")
        with store.transaction(write=False) as db:
            row_queued = dict(db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone())

        # Tampered artifact MUST fail verification (fail closed -> None) AND never leak into serialized prompt
        step1_art.write_bytes(b"TAMPERED")
        self.assertIsNone(dispatch17.load_verified_checkpoint(row_queued))

        # Restored exact bytes pass verification with intact findings, generation, & worker identity
        step1_art.write_bytes(orig_bytes)
        verified = dispatch17.load_verified_checkpoint(row_queued)
        self.assertIsNotNone(verified)
        self.assertEqual(verified["generation"], 1)
        self.assertEqual(verified["completed_findings"], ["Audited dispatch17.scope() and runtime19.submit()"])
        self.assertEqual(verified["remaining_objectives"], ["Synthesize 3 falsifiable hypotheses"])
        self.assertEqual(verified["intermediate_artifacts"][0]["sha256"], expected_step1_sha)
        self.assertEqual(verified["worker_identity"], worker_id)

        # Mismatched prompt/input_identity MUST fail closed
        tampered_row = {**row_queued, "prompt": row_queued["prompt"] + " INJECTED"}
        self.assertIsNone(dispatch17.load_verified_checkpoint(tampered_row))

    def test_cross_system_owner_priority_defers_autodev_worker(self):
        prompt = "幫我研究如何提升 DuoAI 的自主問題發現。\n\n檢查現有架構及過往實驗證據，提出可證偽假說。"
        runtime19.submit(
            None, prompt, request_id="owner-prio-cross", system_inspection=True, allow_readonly_tools=True
        )
        accel_engine = Path("/home/augustine/DuoAI-quota-accel/engine")
        if not accel_engine.is_dir():
            self.skipTest("DuoAI-quota-accel worktree not present")
        sys.path.insert(0, str(accel_engine))
        try:
            import quota_scheduler as qs
            db_path = studio.ROOT / "studio.sqlite"
            active, reason = qs.detect_owner_active(studio_db_path=db_path, cli_leases_dir=self.tmp / "empty-leases")
            self.assertTrue(active)
            self.assertEqual(reason, "dispatch17_active:1")
            now = time.time()
            q = {
                "at": now,
                "available": {"o": True, "g": True},
                "snapshot": {
                    "at": now,
                    "o": {"rows": [
                        {"group": "codex", "window": "5 h", "unit": "%", "left": 24.0, "exhausted": False, "reset": (now + 7200) * 1000},
                        {"group": "codex", "window": "168 h", "unit": "%", "left": 50.0, "exhausted": False, "reset": (now + 86400) * 1000},
                    ]},
                    "g": {"rows": [
                        {"group": "Gemini Models", "bucket": "gemini-5h", "window": "5h", "unit": "%", "left": 24.0, "exhausted": False, "reset": (now + 7200) * 1000},
                        {"group": "Gemini Models", "bucket": "gemini-weekly", "window": "weekly", "unit": "%", "left": 50.0, "exhausted": False, "reset": (now + 86400) * 1000},
                    ]},
                },
            }
            dec = qs.recommend_schedule(
                q, [{"id": "bg-exp", "status": "pending", "category": "experiment"}], now_ts=now, owner_active=active
            )
            self.assertEqual(dec["action"], "defer_owner")
            self.assertEqual(dec["idle_reason"], "owner_reserved_capacity")
        finally:
            if str(accel_engine) in sys.path:
                sys.path.remove(str(accel_engine))

    def test_contextual_discord_progress_and_final_report_delivery(self):
        tid = runtime19.submit(
            None,
            "幫我研究如何提升 DuoAI 的自主問題發現。\n\n檢查現有架構及過往實驗證據，提出可證偽假說。",
            request_id="ctx-prog-1",
            system_inspection=True,
            allow_readonly_tools=True,
        )
        db_path = self.tmp / "companion.sqlite"
        watcher = dc.SQLiteWatchedTasks(db_path)
        watcher.watch(tid, "system-inspection", "chan-1", "msg-req-1")
        watcher.record_message_task("msg-ack-1", tid, "system-inspection")
        cfg = dc.DiscordAuthConfig(
            owner_user_ids=frozenset({"owner-1"}),
            allowed_channel_ids=frozenset({"chan-1"}),
            approval_secret="secret",
            allow_dm=False,
            default_project_id="system-inspection",
        )
        comp = dc.DiscordCompanion(cfg, runtime_mod=runtime19, watched_tasks=watcher)

        # 1. Contextual progress query while task is QUEUED
        prog = comp.handle_message(
            user_id="owner-1",
            channel_id="chan-1",
            text="目前進度如何",
            is_dm=False,
            reply_to_message_id="msg-ack-1",
        )
        self.assertTrue(prog["ok"], prog)
        self.assertEqual(prog["task_id"], tid)

        # 2. Register final report artifact & verify contextual full-report retrieval SHA-256
        report_txt = "# Final Verified Report\nAll acceptance gates passed.\n"
        rsrc = self.tmp / "report.md"
        rsrc.write_text(report_txt, encoding="utf-8")
        reg = runtime19.register_deliverable("system-inspection", str(rsrc), task_id=tid)
        rep = comp.handle_message(
            user_id="owner-1",
            channel_id="chan-1",
            text="把完整報告給我",
            is_dm=False,
            reply_to_message_id="msg-ack-1",
        )
        self.assertTrue(rep["ok"], rep)
        self.assertEqual(rep["action"], "full_report")
        self.assertEqual(rep["artifact_meta"][0]["sha256"], reg["sha256"])
        self.assertEqual(reg["sha256"], hashlib.sha256(report_txt.encode("utf-8")).hexdigest())

    def test_execute_cli_auto_flushes_checkpoint_on_timeout_and_resumes_with_findings(self):
        import os
        import stat
        prompt = (
            "幫我研究如何提升 DuoAI 的自主問題發現。\n\n"
            "檢查現有架構及過往實驗證據，找出最有價值的三項改善方向，提出可證偽假說與驗收方法。"
        )
        tid = runtime19.submit(
            None, prompt, request_id="live-ckpt-auto-flush", system_inspection=True, allow_readonly_tools=True
        )
        # Create an isolated executable fake codex CLI that writes real progress.json + artifact
        bin_dir = self.tmp / "fakebin"
        bin_dir.mkdir()
        seen_prompts = self.tmp / "seen_prompts.jsonl"
        fake_codex = bin_dir / "codex"
        fake_codex.write_text(
            f"""#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path
prompt = sys.stdin.read()
with open({str(seen_prompts)!r}, "a", encoding="utf-8") as f:
    f.write(json.dumps({{"prompt": prompt}}) + "\\n")
ckpt_dir = Path(os.environ["DUO_CHECKPOINT_DIR"])
ckpt_file = Path(os.environ["DUO_CHECKPOINT_FILE"])
if "[Verified Checkpoint Resume]" not in prompt:
    (ckpt_dir / "step1_notes.md").write_text("STEP1 VERIFIED FACTS", encoding="utf-8")
    ckpt_file.write_text(json.dumps({{
        "stage": "step1_complete",
        "completed_findings": ["Step 1 completed before timeout"],
        "intermediate_artifacts": ["step1_notes.md"],
        "remaining_objectives": ["Complete Step 2 synthesis"],
    }}), encoding="utf-8")
    time.sleep(15)
msg = json.dumps({{"type": "item.completed", "item": {{"type": "agent_message", "text": json.dumps({{"finding": "Step 2 resumed cleanly without repeating Step 1.", "next_step": "done"}})}}}})
print(msg, flush=True)
""",
            encoding="utf-8",
        )
        fake_codex.chmod(fake_codex.stat().st_mode | stat.S_IEXEC)

        # Attempt 1: run real _execute_cli with short 2s timeout -> auto-flushes progress.json before returning timeout!
        t1 = dispatch17._take({"codex": True, "agy": False}, project_filter="system-inspection")
        with store.transaction() as db:
            db.execute("UPDATE dispatch17 SET state='RUNNING', timeout=2 WHERE task_id=?", (tid,))
            r1 = dict(db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone())
        with mock.patch.dict(os.environ, {"PATH": f"{bin_dir}:{os.environ.get('PATH', '')}"}):
            res1, sess1, reason1, code1 = dispatch17._execute_cli(r1, response_schema=dispatch17.SCHEMA)
        self.assertIsNone(res1)
        self.assertEqual(reason1, "CLI timed out")

        # _finish persists the automatically flushed checkpoint cleanly
        fin1 = dispatch17._finish(r1, res1, sess1, reason1, code1)
        self.assertEqual(fin1["state"], "QUEUED")
        with store.transaction(write=False) as db:
            after1 = dict(db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone())
        cp = dispatch17.load_verified_checkpoint(after1)
        self.assertIsNotNone(cp)
        self.assertEqual(cp["completed_findings"], ["Step 1 completed before timeout"])
        self.assertEqual(cp["remaining_objectives"], ["Complete Step 2 synthesis"])
        self.assertEqual(cp["intermediate_artifacts"][0]["name"], "step1_notes.md")
        expected_sha = hashlib.sha256(b"STEP1 VERIFIED FACTS").hexdigest()
        self.assertEqual(cp["intermediate_artifacts"][0]["sha256"], expected_sha)

        # Attempt 2: real _take() + _execute_cli() receives verified checkpoint & completes WITHOUT repeating Step 1!
        with store.transaction() as db:
            db.execute("UPDATE dispatch17 SET retry_at=0, timeout=10 WHERE task_id=?", (tid,))
        t2 = dispatch17._take({"codex": True, "agy": False}, project_filter="system-inspection")
        with store.transaction() as db:
            db.execute("UPDATE dispatch17 SET state='RUNNING' WHERE task_id=?", (tid,))
            r2 = dict(db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone())
        with mock.patch.dict(os.environ, {"PATH": f"{bin_dir}:{os.environ.get('PATH', '')}"}):
            res2, sess2, reason2, code2 = dispatch17._execute_cli(r2, response_schema=dispatch17.SCHEMA)
        self.assertIsNotNone(res2, f"Expected resumed completion, got reason={reason2}")
        self.assertIn("resumed cleanly", res2["finding"])
        prompts = [json.loads(line)["prompt"] for line in seen_prompts.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(prompts), 2)
        self.assertNotIn("[Verified Checkpoint Resume]", prompts[0])
        self.assertIn("[Verified Checkpoint Resume]", prompts[1])
        self.assertIn("Step 1 completed before timeout", prompts[1])
        self.assertIn(expected_sha[:12], prompts[1])

    def test_parent_process_captures_stream_json_checkpoints_from_readonly_cli(self):
        import os
        import stat
        prompt = (
            "幫我研究如何提升 DuoAI 的自主問題發現。\n\n"
            "檢查現有架構及過往實驗證據，找出最有價值的三項改善方向，提出可證偽假說與驗收方法。"
        )
        tid = runtime19.submit(
            None, prompt, request_id="readonly-stream-ckpt", system_inspection=True, allow_readonly_tools=True
        )
        bin_dir = self.tmp / "fakebin_ro"
        bin_dir.mkdir()
        seen_prompts = self.tmp / "seen_ro.jsonl"
        fake_agy = bin_dir / "agy"
        # Read-only stub: NEVER writes to DUO_CHECKPOINT_DIR or DUO_CHECKPOINT_FILE!
        # Emits TWO sequential structured stream-json stage events to stdout, then sleeps until timeout.
        fake_agy.write_text(
            f"""#!/usr/bin/env python3
import json, sys, time
prompt = sys.argv[-1]
with open({str(seen_prompts)!r}, "a", encoding="utf-8") as f:
    f.write(json.dumps({{"prompt": prompt}}) + "\\n")
if "[Verified Checkpoint Resume]" not in prompt:
    print(json.dumps({{"event": "stage", "text": "RO Stage 1: identified autodev replan length gap"}}), flush=True)
    time.sleep(0.5)
    print(json.dumps({{"event": "stage", "text": "RO Stage 2: drafted immutable checkpoint fix"}}), flush=True)
    time.sleep(15)
out = {{"event": "result", "result": {{"status": "SUCCESS", "conversation_id": "ro-s2", "structured_output": {{"finding": "RO Stage 3 completed from parent-captured checkpoint.", "next_step": "done"}}}}}}
print(json.dumps(out), flush=True)
""",
            encoding="utf-8",
        )
        fake_agy.chmod(fake_agy.stat().st_mode | stat.S_IEXEC)

        dispatch17._take({"agy": True, "codex": False}, project_filter="system-inspection")
        with store.transaction() as db:
            db.execute("UPDATE dispatch17 SET state='RUNNING', timeout=3 WHERE task_id=?", (tid,))
            r1 = dict(db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone())
        with mock.patch.dict(os.environ, {"PATH": f"{bin_dir}:{os.environ.get('PATH', '')}", "DUO_ENABLE_STREAM_CHECKPOINT": "1"}):
            res1, sess1, reason1, code1 = dispatch17._execute_cli(r1, response_schema=dispatch17.SCHEMA)
        self.assertIsNone(res1)
        self.assertEqual(reason1, "CLI timed out")

        fin1 = dispatch17._finish(r1, res1, sess1, reason1, code1)
        self.assertEqual(fin1["state"], "QUEUED")
        with store.transaction(write=False) as db:
            after1 = dict(db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone())
        cp = dispatch17.load_verified_checkpoint(after1)
        self.assertIsNotNone(cp)
        self.assertEqual(cp["generation"], 1)
        self.assertIn("RO Stage 1: identified autodev replan length gap", cp["completed_findings"])
        self.assertIn("RO Stage 2: drafted immutable checkpoint fix", cp["completed_findings"])
        # BOTH immutable content-addressed stage artifacts must remain valid with matching SHA-256!
        self.assertEqual(len(cp["intermediate_artifacts"]), 2)
        self.assertTrue(all(a["name"].startswith("stream_stage_") for a in cp["intermediate_artifacts"]))

        # Attempt 2 consumes the parent-captured verified checkpoint without repeating Stages 1-2!
        with store.transaction() as db:
            db.execute("UPDATE dispatch17 SET retry_at=0, timeout=10 WHERE task_id=?", (tid,))
        dispatch17._take({"agy": True, "codex": False}, project_filter="system-inspection")
        with store.transaction() as db:
            db.execute("UPDATE dispatch17 SET state='RUNNING' WHERE task_id=?", (tid,))
            r2 = dict(db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone())
        with mock.patch.dict(os.environ, {"PATH": f"{bin_dir}:{os.environ.get('PATH', '')}", "DUO_ENABLE_STREAM_CHECKPOINT": "1"}):
            res2, sess2, reason2, code2 = dispatch17._execute_cli(r2, response_schema=dispatch17.SCHEMA)
        self.assertIsNotNone(res2, f"Expected resumed completion, got reason={reason2}")
        self.assertIn("RO Stage 3 completed", res2["finding"])
        prompts = [json.loads(line)["prompt"] for line in seen_prompts.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(prompts), 2)
        self.assertIn("RO Stage 1: identified autodev replan length gap", prompts[1])
        self.assertIn("RO Stage 2: drafted immutable checkpoint fix", prompts[1])


if __name__ == "__main__":
    unittest.main()
