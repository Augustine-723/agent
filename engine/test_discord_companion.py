"""Unit & real-contract tests for engine/discord_companion.py."""
import inspect
import pathlib
import tempfile
import unittest

import discord_companion as dc
import runtime19


class _ContractRuntime:
    """Enforces the exact parameter signature of runtime19.submit/control/workspace."""
    def __init__(self):
        self.submitted = []
        self.controlled = []
        self._submit_sig = inspect.signature(runtime19.submit)

    def submit(self, project_id, instruction, **kw):
        # Fail if DiscordCompanion passes any unexpected kwarg (like execution_policy=...)
        self._submit_sig.bind(project_id, instruction, **kw)
        if kw.get("system_inspection") and project_id not in (None, ""):
            raise ValueError("system inspection scope must be projectless")
        if kw.get("system_inspection") and not kw.get("allow_readonly_tools"):
            raise PermissionError("system inspection scope requires explicit read-only tool authorization")
        tid = f"deadbeef{len(self.submitted):024d}"
        self.submitted.append((project_id, instruction, kw, tid))
        return tid

    def control(self, project_id, task_id, op):
        self.controlled.append((project_id, task_id, op))
        return {"ok": True, "op": op}

    def workspace(self, project_id):
        return {
            "tasks": [{
                "task_id": "deadbeef000000000000000000000000",
                "state": "RUNNING",
                "prompt": "TOP_SECRET_PROMPT_SHOULD_NOT_LEAK",
            }]
        }

    @staticmethod
    def _safe_deliverable_name(name):
        return runtime19._safe_deliverable_name(name)


class TestDiscordCompanion(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.rt = _ContractRuntime()
        self.cfg = dc.DiscordAuthConfig(
            owner_user_ids=frozenset({"owner-1"}),
            allowed_channel_ids=frozenset({"chan-priv"}),
            approval_secret="super-secret-signing-key-32bytes",
        )
        self.comp = dc.DiscordCompanion(self.cfg, runtime_mod=self.rt, clock=lambda: self.now)

    def test_fail_closed_auth_and_dm_disabled_by_default(self):
        self.assertEqual(self.comp.handle_message(user_id="attacker", channel_id="chan-priv", text="check cpu")["error"], "unauthorized_user")
        self.assertEqual(self.comp.handle_message(user_id="owner-1", channel_id="chan-public", text="check cpu")["error"], "unauthorized_channel")
        self.assertEqual(self.comp.handle_message(user_id="owner-1", channel_id="dm-1", is_dm=True, text="check cpu")["error"], "dm_not_authorized")

        empty_cfg = dc.DiscordAuthConfig(frozenset(), frozenset(), "x" * 24)
        self.assertEqual(dc.DiscordCompanion(empty_cfg, runtime_mod=self.rt).handle_message(user_id="owner-1", channel_id="chan-priv", text="hi")["error"], "owner_allowlist_not_configured")

    def test_submit_matches_real_runtime19_contract(self):
        res = self.comp.handle_message(user_id="owner-1", channel_id="chan-priv", text="Check CPU and RAM usage on Ubuntu host.")
        self.assertTrue(res["ok"], res)
        proj, _, kw, _ = self.rt.submitted[0]
        self.assertIsNone(proj)  # projectless required by runtime19.submit()
        self.assertTrue(kw["system_inspection"])
        self.assertTrue(kw["allow_readonly_tools"])

    def test_status_redacts_prompt_and_keeps_full_task_id(self):
        # Overview hides raw UUIDs (progressive disclosure) and caps at 3 items
        st_ov = self.comp.handle_message(user_id="owner-1", channel_id="chan-priv", text="/status system-inspection")
        self.assertTrue(st_ov["ok"])
        self.assertIn("Working", st_ov["reply"])
        self.assertNotIn("deadbeef000000000000000000000000", st_ov["reply"])
        self.assertNotIn("TOP_SECRET_PROMPT_SHOULD_NOT_LEAK", str(st_ov))

        # Explicit task ID query still returns full exact ID for control/debugging
        st = self.comp.handle_message(user_id="owner-1", channel_id="chan-priv", text="/status system-inspection deadbeef000000000000000000000000")
        self.assertTrue(st["ok"])
        self.assertIn("deadbeef000000000000000000000000", st["reply"])
        self.assertNotIn("TOP_SECRET_PROMPT_SHOULD_NOT_LEAK", str(st))

        ctl = self.comp.handle_message(user_id="owner-1", channel_id="chan-priv", text="/cancel system-inspection deadbeef000000000000000000000000")
        self.assertTrue(ctl["ok"])
        self.assertEqual(self.rt.controlled[0][2], "cancel")

    def test_language_matched_friendly_ack(self):
        rz = self.comp.handle_message(user_id="owner-1", channel_id="chan-priv", text="檢查目前 Ubuntu 主機的 CPU 與記憶體狀態")
        self.assertTrue(rz["ok"])
        self.assertIn("已收到", rz["reply"])
        self.assertNotIn("system-inspection", rz["reply"])
        self.assertNotIn("deadbeef", rz["reply"])

        re_ = self.comp.handle_message(user_id="owner-1", channel_id="chan-priv", text="Check CPU and RAM usage on Ubuntu host.")
        self.assertTrue(re_["ok"])
        self.assertIn("Got it", re_["reply"])
        self.assertNotIn("system-inspection", re_["reply"])

    def test_projectless_rejects_non_readonly_and_escalation(self):
        r1 = self.comp.handle_message(user_id="owner-1", channel_id="chan-priv", text="hello there")
        self.assertFalse(r1["ok"])
        self.assertEqual(r1["error"], "readonly_inspection_required")

        r2 = self.comp.handle_message(user_id="owner-1", channel_id="chan-priv", text="Fix bug and deploy production server")
        self.assertFalse(r2["ok"])
        self.assertEqual(r2["error"], "readonly_inspection_required")

    def test_approval_token_single_use_scoped_expiring_and_exact_context(self):
        tok, _ = self.comp.issue_approval_token(
            action="deploy_production", task_id="t-1234", candidate_sha="abc1234", scope="duo-engine", ttl_s=60
        )
        self.assertEqual(self.comp.handle_message(user_id="owner-1", channel_id="chan-priv", text=f"/approve {tok}", approval_expectation={"bad": 1})["error"], "invalid_approval_context")
        self.assertEqual(self.comp.verify_and_consume_approval(tok, expected_action="deploy_production", expected_task_id="t-1234", expected_sha="wrong", expected_scope="duo-engine"), (False, "candidate_sha_mismatch"))
        self.assertEqual(self.comp.verify_and_consume_approval(tok, expected_action="deploy_production", expected_task_id="t-1234", expected_sha="abc1234", expected_scope="duo-engine"), (True, "approved"))
        self.assertEqual(self.comp.verify_and_consume_approval(tok, expected_action="deploy_production", expected_task_id="t-1234", expected_sha="abc1234", expected_scope="duo-engine"), (False, "approval_already_consumed"))

        with self.assertRaises(ValueError):
            self.comp.issue_approval_token(action="destructive_op", task_id="t-9", candidate_sha="def5678", scope="db", ttl_s=0)

        tok2, _ = self.comp.issue_approval_token(action="destructive_op", task_id="t-9", candidate_sha="def5678", scope="db", ttl_s=10)
        self.now += 10  # exact boundary must expire (>=)
        self.assertEqual(self.comp.verify_and_consume_approval(tok2, expected_action="destructive_op", expected_task_id="t-9", expected_sha="def5678", expected_scope="db"), (False, "approval_expired"))

    def test_notification_redacts_secrets_neutralizes_mentions_and_dedups(self):
        m1 = self.comp.format_notification(
            event_key="t1",
            level="completed",
            summary="Done @everyone @here token=abc123xyz",
            task_id="deadbeef1234",
            artifacts=[".env", "REPORT.md", "secrets.json"],
        )
        self.assertIn("REPORT.md", m1)
        self.assertNotIn(".env", m1)
        self.assertNotIn("secrets.json", m1)
        self.assertNotIn("abc123xyz", m1)
        self.assertIn("[REDACTED]", m1)
        self.assertNotIn("@everyone", m1)
        self.assertNotIn("@here", m1)
        self.assertIsNone(self.comp.format_notification(
            event_key="t1", level="completed", summary="Done @everyone @here token=abc123xyz",
            task_id="deadbeef1234", artifacts=[".env", "REPORT.md", "secrets.json"],
        ))
        self.now += 60
        self.assertIsNotNone(self.comp.format_notification(event_key="t1", level="completed", summary="Done", task_id="deadbeef1234", artifacts=["REPORT.md"]))

    def test_sqlite_approval_store_survives_restart_and_prevents_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "approvals.sqlite"
            store_a = dc.SQLiteApprovalStore(db_path)
            comp_a = dc.DiscordCompanion(self.cfg, runtime_mod=self.rt, clock=lambda: self.now, approval_store=store_a)
            tok, _ = comp_a.issue_approval_token(
                action="deploy_production", task_id="t-restart", candidate_sha="dead123", scope="duo-engine", ttl_s=120
            )
            # Simulate process restart: completely new store & companion instances reading same SQLite file
            store_b = dc.SQLiteApprovalStore(db_path)
            comp_b = dc.DiscordCompanion(self.cfg, runtime_mod=self.rt, clock=lambda: self.now, approval_store=store_b)
            self.assertEqual(
                comp_b.verify_and_consume_approval(
                    tok, expected_action="deploy_production", expected_task_id="t-restart", expected_sha="dead123", expected_scope="duo-engine"
                ),
                (True, "approved"),
            )
            # Second restart: replay must STILL be rejected!
            store_c = dc.SQLiteApprovalStore(db_path)
            comp_c = dc.DiscordCompanion(self.cfg, runtime_mod=self.rt, clock=lambda: self.now, approval_store=store_c)
            self.assertEqual(
                comp_c.verify_and_consume_approval(
                    tok, expected_action="deploy_production", expected_task_id="t-restart", expected_sha="dead123", expected_scope="duo-engine"
                ),
                (False, "approval_already_consumed"),
            )

    def test_sqlite_message_dedup_survives_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "dedup.sqlite"
            d1 = dc.SQLiteMessageDedup(db_path)
            self.assertTrue(d1.claim("1234567890", now_ts=100))
            self.assertFalse(d1.claim("1234567890", now_ts=101))
            d2 = dc.SQLiteMessageDedup(db_path)  # restart
            self.assertFalse(d2.claim("1234567890", now_ts=102))
            self.assertTrue(d2.claim("9876543210", now_ts=102))

    def test_sqlite_watched_tasks_survive_restart_and_deliver_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "watch.sqlite"
            w1 = dc.SQLiteWatchedTasks(db_path)
            w1.watch("task-1", "system-inspection", "1583090422375252018", "msg-1", now_ts=100)
            w1.update_state("task-1", "RUNNING", now_ts=105)
            # Restart
            w2 = dc.SQLiteWatchedTasks(db_path)
            pending = w2.list_pending()
            self.assertEqual(len(pending), 1)
            self.assertEqual(pending[0]["last_state"], "RUNNING")
            self.assertTrue(w2.mark_delivered("task-1", "COMPLETED", now_ts=120))
            self.assertFalse(w2.mark_delivered("task-1", "COMPLETED", now_ts=121))  # single delivery
            w3 = dc.SQLiteWatchedTasks(db_path)
            self.assertEqual(w3.list_pending(), [])

    def test_long_report_attaches_full_content_without_silent_truncation(self):
        long_zh = "已完成檢查。\n\n" + ("第一段內容非常重要。" * 150) + "\ntoken=leak123"
        summary, blob = dc.prepare_report_summary_and_attachment(long_zh)
        self.assertIsNotNone(blob)
        self.assertIn("完整內容", summary)
        self.assertNotIn("leak123", blob.decode("utf-8"))
        self.assertIn("[REDACTED]", blob.decode("utf-8"))
        self.assertGreater(len(blob.decode("utf-8")), 1000)

        short_en = "All systems healthy."
        s2, b2 = dc.prepare_report_summary_and_attachment(short_en)
        self.assertEqual(s2, short_en)
        self.assertIsNone(b2)

    def test_sqlite_approval_concurrent_replay_exactly_one_wins(self):
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "race.sqlite"
            store = dc.SQLiteApprovalStore(db_path)
            comp = dc.DiscordCompanion(self.cfg, runtime_mod=self.rt, clock=lambda: self.now, approval_store=store)
            tok, _ = comp.issue_approval_token(
                action="deploy_production", task_id="t-race", candidate_sha="cafebabe", scope="duo-engine", ttl_s=120
            )
            barrier = threading.Barrier(6)
            wins = []
            wlock = threading.Lock()

            def worker():
                local_store = dc.SQLiteApprovalStore(db_path)
                local_comp = dc.DiscordCompanion(self.cfg, runtime_mod=self.rt, clock=lambda: self.now, approval_store=local_store)
                barrier.wait()
                ok, _ = local_comp.verify_and_consume_approval(
                    tok, expected_action="deploy_production", expected_task_id="t-race", expected_sha="cafebabe", expected_scope="duo-engine"
                )
                with wlock:
                    wins.append(ok)

            threads = [threading.Thread(target=worker) for _ in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(sum(1 for w in wins if w), 1)


if __name__ == "__main__":
    unittest.main()
