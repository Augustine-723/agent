"""Unit & real-contract tests for engine/discord_companion.py."""
import asyncio
import inspect
import pathlib
import tempfile
import unittest

import discord_companion as dc
import discord_live_bot as dlb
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
            self.assertFalse(w2.mark_delivered("task-1", "COMPLETED", now_ts=120))  # receipt required
            self.assertTrue(w2.mark_delivered("task-1", "COMPLETED", now_ts=120, message_id="msg-1-ok"))
            self.assertFalse(w2.mark_delivered("task-1", "COMPLETED", now_ts=121, message_id="msg-1-dup"))  # single delivery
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

    def test_delivery_recovers_after_transient_send_failure_without_rerun_or_duplicate(self):
        """Regression test for D1: failed send must NOT be suppressed or marked delivered."""
        class _CompletedRuntime:
            def __init__(self):
                self.submit_calls = 0

            def submit(self, *args, **kwargs):
                self.submit_calls += 1
                raise AssertionError("executor must not be rerun during delivery recovery")

            def workspace(self, project_id):
                return {
                    "tasks": [
                        {
                            "task_id": "task-A",
                            "state": "COMPLETED",
                            "result": {"finding": "Report A completed cleanly.", "artifacts": []},
                        },
                        {
                            "task_id": "task-B",
                            "state": "COMPLETED",
                            "result": {"finding": "Report B completed cleanly.", "artifacts": []},
                        },
                    ]
                }

            def fetch_artifact_bytes(self, project_id, name, **kwargs):
                return None

            @staticmethod
            def _safe_deliverable_name(name):
                return runtime19._safe_deliverable_name(name)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "watch_d1.sqlite"
            watcher = dc.SQLiteWatchedTasks(db_path)
            watcher.watch("task-A", "system-inspection", "chan-priv", "msg-a", now_ts=1000)
            watcher.watch("task-B", "system-inspection", "chan-priv", "msg-b", now_ts=1001)
            rt = _CompletedRuntime()

            send_attempts = {"task-A": 0, "task-B": 0}
            received = {"task-A": 0, "task-B": 0}
            fail_a = True

            async def fake_send(channel_id, note, files):
                key = "task-A" if "Report A" in note else "task-B"
                send_attempts[key] += 1
                if key == "task-A" and fail_a:
                    raise RuntimeError("transient_discord_503")
                received[key] += 1
                return f"msg-{key}-{send_attempts[key]}"

            # Tick 1: task-A hits uncertain 503 -> PENDING_VERIFY (no blind resend); task-B delivers in same pass
            stats1 = asyncio.run(
                dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=self.comp, send_fn=fake_send, now_ts=self.now)
            )
            self.assertEqual(stats1["failed"], 1)
            self.assertEqual(stats1["pending_verify"], 1)
            self.assertEqual(stats1["delivered"], 1)
            self.assertEqual(send_attempts, {"task-A": 1, "task-B": 1})
            self.assertEqual(received, {"task-A": 0, "task-B": 1})
            self.assertEqual(watcher.get_task("task-A")["delivery_state"], dc.DELIVERY_PENDING_VERIFY)

            # Tick 2: without reconcile_fn, task-A MUST NOT be blindly resent
            self.now += 15.0
            fail_a = False
            stats2 = asyncio.run(
                dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=self.comp, send_fn=fake_send, now_ts=self.now)
            )
            self.assertEqual(stats2["attempted"], 0)
            self.assertEqual(stats2["pending_verify"], 1)
            self.assertEqual(send_attempts, {"task-A": 1, "task-B": 1})

            # Tick 3: reconcile_fn confirms message is NOT present WITH authoritative scan provenance -> transitions back to PENDING
            stats3 = asyncio.run(
                dlb.process_pending_deliveries(
                    watcher=watcher,
                    rt=rt,
                    comp=self.comp,
                    send_fn=fake_send,
                    reconcile_fn=lambda item: {
                        "status": "not_found",
                        "found": False,
                        "authoritative": True,
                        "scan_provenance": {
                            "complete_scan": True,
                            "permission_ok": True,
                            "consistency": "strong",
                            "scope": "chan-priv/done-task-A",
                            "checked_at": self.now,
                        },
                    },
                    now_ts=self.now,
                )
            )
            self.assertEqual(stats3["attempted"], 0)
            self.assertEqual(watcher.get_task("task-A")["delivery_state"], dc.DELIVERY_PENDING)

            # Tick 4: next pass retries and delivers once (still inside 30s cooldown)
            stats4 = asyncio.run(
                dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=self.comp, send_fn=fake_send, now_ts=self.now)
            )
            self.assertEqual(stats4["failed"], 0)
            self.assertEqual(stats4["delivered"], 1)
            self.assertEqual(send_attempts, {"task-A": 2, "task-B": 1})
            self.assertEqual(received, {"task-A": 1, "task-B": 1})
            self.assertEqual(watcher.list_pending(), [])

            # Tick 5: simulated restart with new SQLiteWatchedTasks handle must not resend
            restarted_watcher = dc.SQLiteWatchedTasks(db_path)
            stats5 = asyncio.run(
                dlb.process_pending_deliveries(watcher=restarted_watcher, rt=rt, comp=self.comp, send_fn=fake_send)
            )
            self.assertEqual(stats5["attempted"], 0)
            self.assertEqual(send_attempts, {"task-A": 2, "task-B": 1})
            self.assertEqual(received, {"task-A": 1, "task-B": 1})
            self.assertEqual(rt.submit_calls, 0)

    def test_dedup_suppression_does_not_mark_task_delivered(self):
        """If format_notification returns None, watcher must keep the task pending."""
        class _OneTaskRuntime:
            def workspace(self, project_id):
                return {
                    "tasks": [
                        {
                            "task_id": "task-S",
                            "state": "COMPLETED",
                            "result": {"finding": "Report S ready.", "artifacts": []},
                        }
                    ]
                }

            def fetch_artifact_bytes(self, project_id, name, **kwargs):
                return None

            @staticmethod
            def _safe_deliverable_name(name):
                return runtime19._safe_deliverable_name(name)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "watch_dedup.sqlite"
            watcher = dc.SQLiteWatchedTasks(db_path)
            watcher.watch("task-S", "system-inspection", "chan-priv", "msg-s", now_ts=1000)

            # Pre-populate dedup cache with the exact same notification payload
            self.assertIsNotNone(
                self.comp.format_notification(
                    event_key="done-task-S",
                    level="completed",
                    summary="Done.\nReport S ready.",
                    task_id="task-S",
                    artifacts=[],
                    show_task_id=False,
                )
            )
            sent = []

            async def fake_send(channel_id, note, files):
                sent.append(note)
                return f"msg-s-{len(sent)}"

            stats1 = asyncio.run(
                dlb.process_pending_deliveries(watcher=watcher, rt=_OneTaskRuntime(), comp=self.comp, send_fn=fake_send)
            )
            self.assertEqual(stats1["skipped"], 1)
            self.assertEqual(stats1["delivered"], 0)
            self.assertEqual(sent, [])
            self.assertEqual([r["task_id"] for r in watcher.list_pending()], ["task-S"])

            # After cooldown elapses, it delivers once and clears pending
            self.now += 60.0
            stats2 = asyncio.run(
                dlb.process_pending_deliveries(watcher=watcher, rt=_OneTaskRuntime(), comp=self.comp, send_fn=fake_send)
            )
            self.assertEqual(stats2["delivered"], 1)
            self.assertEqual(len(sent), 1)
            self.assertEqual(watcher.list_pending(), [])

    def test_forget_notification_clears_only_target_key(self):
        self.assertIsNotNone(self.comp.format_notification(event_key="done-A", level="completed", summary="A done"))
        self.assertIsNotNone(self.comp.format_notification(event_key="done-B", level="completed", summary="B done"))
        self.comp.forget_notification("done-A")
        self.assertIsNotNone(self.comp.format_notification(event_key="done-A", level="completed", summary="A done"))
        self.assertIsNone(self.comp.format_notification(event_key="done-B", level="completed", summary="B done"))

    def test_d2_ambiguous_timeout_enters_pending_verify_without_blind_resend(self):
        """Regression test for D2: post-accept TimeoutError must NOT blindly resend."""
        class _OneTaskRuntime:
            def workspace(self, project_id):
                return {
                    "tasks": [
                        {
                            "task_id": "task-T",
                            "state": "COMPLETED",
                            "result": {"finding": "Report T delivered.", "artifacts": []},
                        }
                    ]
                }

            def fetch_artifact_bytes(self, project_id, name, **kwargs):
                return None

            @staticmethod
            def _safe_deliverable_name(name):
                return runtime19._safe_deliverable_name(name)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "watch_d2.sqlite"
            watcher = dc.SQLiteWatchedTasks(db_path)
            watcher.watch("task-T", "system-inspection", "chan-priv", "msg-t", now_ts=1000)
            rt = _OneTaskRuntime()
            receiver_visible = []
            call_count = 0

            async def timeout_after_accept(channel_id, note, files):
                nonlocal call_count
                call_count += 1
                receiver_visible.append(note)
                raise TimeoutError("ack_lost_after_accept")

            # Tick 1: receiver accepts, but caller sees TimeoutError
            stats1 = asyncio.run(
                dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=self.comp, send_fn=timeout_after_accept, now_ts=1000)
            )
            self.assertEqual(stats1["failed"], 1)
            self.assertEqual(stats1["pending_verify"], 1)
            self.assertEqual(len(receiver_visible), 1)
            row = watcher.get_task("task-T")
            self.assertEqual(row["delivery_state"], dc.DELIVERY_PENDING_VERIFY)
            self.assertEqual(row["delivered"], 0)
            self.assertIsNotNone(row["idempotency_key"])

            # Tick 2: without reconcile_fn, MUST NOT blindly resend even after cooldown
            self.now += 60.0
            stats2 = asyncio.run(
                dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=self.comp, send_fn=timeout_after_accept, now_ts=1060)
            )
            self.assertEqual(stats2["attempted"], 0)
            self.assertEqual(stats2["pending_verify"], 1)
            self.assertEqual(call_count, 1)
            self.assertEqual(len(receiver_visible), 1)

            # Tick 3: reconcile_fn confirms receipt -> DELIVERED with message_id, zero extra sends
            stats3 = asyncio.run(
                dlb.process_pending_deliveries(
                    watcher=watcher,
                    rt=rt,
                    comp=self.comp,
                    send_fn=timeout_after_accept,
                    reconcile_fn=lambda item: {"found": True, "message_id": "msg-reconciled-1"},
                    now_ts=1075,
                )
            )
            self.assertEqual(stats3["reconciled"], 1)
            self.assertEqual(stats3["delivered"], 1)
            self.assertEqual(call_count, 1)
            self.assertEqual(len(receiver_visible), 1)
            final_row = watcher.get_task("task-T")
            self.assertEqual(final_row["delivery_state"], dc.DELIVERY_DELIVERED)
            self.assertEqual(final_row["message_id"], "msg-reconciled-1")
            self.assertEqual(watcher.list_pending(), [])

    def test_d2_reconcile_confirmed_absent_allows_safe_retry(self):
        class _OneTaskRuntime:
            def workspace(self, project_id):
                return {"tasks": [{"task_id": "task-R", "state": "COMPLETED", "result": {"finding": "Report R.", "artifacts": []}}]}

            def fetch_artifact_bytes(self, project_id, name, **kwargs):
                return None

            @staticmethod
            def _safe_deliverable_name(name):
                return runtime19._safe_deliverable_name(name)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "watch_d2_absent.sqlite"
            watcher = dc.SQLiteWatchedTasks(db_path)
            watcher.watch("task-R", "system-inspection", "chan-priv", "msg-r", now_ts=1000)
            rt = _OneTaskRuntime()
            sends = []

            async def flaky_send(channel_id, note, files):
                sends.append(note)
                if len(sends) == 1:
                    raise ConnectionResetError("reset_before_accept")
                return "msg-sent-2"

            asyncio.run(dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=self.comp, send_fn=flaky_send, now_ts=1000))
            self.assertEqual(watcher.get_task("task-R")["delivery_state"], dc.DELIVERY_PENDING_VERIFY)

            # Reconcile confirms message is NOT present WITH authoritative scan provenance
            asyncio.run(
                dlb.process_pending_deliveries(
                    watcher=watcher,
                    rt=rt,
                    comp=self.comp,
                    send_fn=flaky_send,
                    reconcile_fn=lambda item: {
                        "status": "not_found",
                        "found": False,
                        "authoritative": True,
                        "scan_provenance": {
                            "complete_scan": True,
                            "permission_ok": True,
                            "consistency": "strong",
                            "scope": "chan-priv/done-task-R",
                            "checked_at": 1010,
                        },
                    },
                    now_ts=1010,
                )
            )
            self.assertEqual(watcher.get_task("task-R")["delivery_state"], dc.DELIVERY_PENDING)

            # Next pass safely sends once and records message_id
            stats = asyncio.run(dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=self.comp, send_fn=flaky_send, now_ts=1020))
            self.assertEqual(stats["delivered"], 1)
            self.assertEqual(len(sends), 2)
            row = watcher.get_task("task-R")
            self.assertEqual(row["delivery_state"], dc.DELIVERY_DELIVERED)
            self.assertEqual(row["message_id"], "msg-sent-2")

    def test_d3_aged_out_task_uses_direct_lookup_fallback(self):
        """Regression test for D3: task missing from workspace()'s latest-40 list is still delivered."""
        class _PagedRuntime:
            def __init__(self):
                self.lookup_calls = []

            def workspace(self, project_id):
                return {"tasks": [{"task_id": f"recent-{i}", "state": "COMPLETED", "result": {"finding": "x"}} for i in range(40)]}

            def get_task(self, project_id, task_id):
                self.lookup_calls.append((project_id, task_id))
                if task_id == "old-task-41":
                    return {
                        "task_id": "old-task-41",
                        "state": "COMPLETED",
                        "result": {"finding": "Old task finding recovered via direct lookup.", "artifacts": []},
                    }
                return None

            def fetch_artifact_bytes(self, project_id, name, **kwargs):
                return None

            @staticmethod
            def _safe_deliverable_name(name):
                return runtime19._safe_deliverable_name(name)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "watch_d3.sqlite"
            watcher = dc.SQLiteWatchedTasks(db_path)
            watcher.watch("old-task-41", "system-inspection", "chan-priv", "msg-old", now_ts=1000)
            rt = _PagedRuntime()
            sent = []

            async def fake_send(channel_id, note, files):
                sent.append(note)
                return "msg-old-delivered"

            stats = asyncio.run(dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=self.comp, send_fn=fake_send, now_ts=1000))
            self.assertEqual(stats["delivered"], 1)
            self.assertEqual(stats["skipped"], 0)
            self.assertEqual(len(sent), 1)
            self.assertIn("Old task finding", sent[0])
            self.assertEqual(rt.lookup_calls, [("system-inspection", "old-task-41")])
            self.assertEqual(watcher.get_task("old-task-41")["message_id"], "msg-old-delivered")

    def test_d4_missing_or_corrupt_required_artifact_blocks_delivery(self):
        """Regression test for D4: missing/corrupt required artifact must NOT mark task delivered."""
        import hashlib

        good_blob = b"verified report bytes"
        good_sha = hashlib.sha256(good_blob).hexdigest()

        class _ArtifactRuntime:
            def __init__(self):
                self.blobs = {}

            def workspace(self, project_id):
                return {
                    "tasks": [
                        {
                            "task_id": "task-art",
                            "state": "COMPLETED",
                            "result": {
                                "finding": "See attached report.",
                                "artifacts": [{"name": "summary.md", "sha256": good_sha, "size": len(good_blob)}],
                            },
                        }
                    ]
                }

            def fetch_artifact_bytes(self, project_id, name, **kwargs):
                return self.blobs.get(name)

            @staticmethod
            def _safe_deliverable_name(name):
                return runtime19._safe_deliverable_name(name)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "watch_d4.sqlite"
            watcher = dc.SQLiteWatchedTasks(db_path)
            watcher.watch("task-art", "system-inspection", "chan-priv", "msg-art", now_ts=1000)
            rt = _ArtifactRuntime()
            sent = []

            async def fake_send(channel_id, note, files):
                sent.append((note, files))
                return "msg-art-ok"

            # Tick 1: missing artifact -> BLOCKED_ARTIFACT, zero sends, delivered=0
            stats1 = asyncio.run(dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=self.comp, send_fn=fake_send, now_ts=1000))
            self.assertEqual(stats1["blocked"], 1)
            self.assertEqual(stats1["delivered"], 0)
            self.assertEqual(sent, [])
            row1 = watcher.get_task("task-art")
            self.assertEqual(row1["delivery_state"], dc.DELIVERY_BLOCKED_ARTIFACT)
            self.assertEqual(row1["delivered"], 0)
            self.assertIn("missing_artifact:summary.md", row1["last_error"])

            # Tick 2: corrupt bytes (sha256 mismatch) -> still BLOCKED_ARTIFACT
            rt.blobs["summary.md"] = b"corrupted bytes"
            stats2 = asyncio.run(dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=self.comp, send_fn=fake_send, now_ts=1010))
            self.assertEqual(stats2["blocked"], 1)
            self.assertEqual(stats2["delivered"], 0)
            self.assertEqual(sent, [])
            self.assertIn("sha256_mismatch", watcher.get_task("task-art")["last_error"])

            # Tick 3: valid artifact present -> unblocks and delivers with attachment
            rt.blobs["summary.md"] = good_blob
            stats3 = asyncio.run(dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=self.comp, send_fn=fake_send, now_ts=1020))
            self.assertEqual(stats3["delivered"], 1)
            self.assertEqual(len(sent), 1)
            self.assertEqual(len(sent[0][1]), 1)
            self.assertEqual(sent[0][1][0], (good_blob, "summary.md"))
            final_row = watcher.get_task("task-art")
            self.assertEqual(final_row["delivery_state"], dc.DELIVERY_DELIVERED)
            self.assertEqual(final_row["message_id"], "msg-art-ok")

    def test_d6_legacy_delivered_without_receipt_migrates_to_pending_verify(self):
        """Regression test for D6: legacy delivered=1 row with no message_id must be reconciled."""
        import sqlite3

        class _NoopRuntime:
            def workspace(self, project_id):
                return {"tasks": []}

            @staticmethod
            def _safe_deliverable_name(name):
                return runtime19._safe_deliverable_name(name)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "legacy.sqlite"
            con = sqlite3.connect(db_path)
            con.execute(
                """CREATE TABLE discord_watched_tasks (
                    task_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    channel_id TEXT NOT NULL,
                    reply_message_id TEXT,
                    last_state TEXT NOT NULL DEFAULT 'QUEUED',
                    delivered INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                )"""
            )
            con.execute(
                """INSERT INTO discord_watched_tasks
                   (task_id, project_id, channel_id, reply_message_id, last_state, delivered, created_at, updated_at)
                   VALUES ('legacy-1', 'system-inspection', 'chan-priv', 'orig-1', 'COMPLETED', 1, 900, 950)"""
            )
            con.commit()
            con.close()

            watcher = dc.SQLiteWatchedTasks(db_path)
            row = watcher.get_task("legacy-1")
            self.assertEqual(row["delivery_state"], dc.DELIVERY_PENDING_VERIFY)
            self.assertEqual(row["last_error"], "legacy_unverified_delivery")
            self.assertEqual([r["task_id"] for r in watcher.list_unverified()], ["legacy-1"])
            self.assertEqual([r["task_id"] for r in watcher.list_pending()], ["legacy-1"])

            sent = []

            async def fake_send(channel_id, note, files):
                sent.append(note)
                return "should-not-send"

            # Without reconcile_fn: must NOT blind-resend
            stats1 = asyncio.run(
                dlb.process_pending_deliveries(watcher=watcher, rt=_NoopRuntime(), comp=self.comp, send_fn=fake_send, now_ts=1000)
            )
            self.assertEqual(stats1["pending_verify"], 1)
            self.assertEqual(sent, [])

            # With reconcile_fn confirming receipt: marks DELIVERED with receipt and zero sends
            stats2 = asyncio.run(
                dlb.process_pending_deliveries(
                    watcher=watcher,
                    rt=_NoopRuntime(),
                    comp=self.comp,
                    send_fn=fake_send,
                    reconcile_fn=lambda item: "msg-legacy-receipt" if item["task_id"] == "legacy-1" else None,
                    now_ts=1010,
                )
            )
            self.assertEqual(stats2["reconciled"], 1)
            self.assertEqual(sent, [])
            done_row = watcher.get_task("legacy-1")
            self.assertEqual(done_row["delivery_state"], dc.DELIVERY_DELIVERED)
            self.assertEqual(done_row["message_id"], "msg-legacy-receipt")
            self.assertEqual(watcher.list_unverified(), [])
            self.assertEqual(watcher.list_pending(), [])

    def test_expired_in_flight_lease_moves_to_pending_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "lease.sqlite"
            watcher = dc.SQLiteWatchedTasks(db_path)
            watcher.watch("task-lease", "system-inspection", "chan-priv", "msg-l", now_ts=1000)
            self.assertTrue(watcher.claim_for_delivery("task-lease", owner="w1", lease_s=30, idempotency_key="k1", now_ts=1000))
            # Concurrent claim must fail while lease is active
            self.assertFalse(watcher.claim_for_delivery("task-lease", owner="w2", lease_s=30, idempotency_key="k1", now_ts=1010))
            # Before expiry: untouched
            self.assertEqual(watcher.expire_stale_leases(now_ts=1029), 0)
            # At/after expiry: transitions to PENDING_VERIFY, never blind resend
            self.assertEqual(watcher.expire_stale_leases(now_ts=1030), 1)
            row = watcher.get_task("task-lease")
            self.assertEqual(row["delivery_state"], dc.DELIVERY_PENDING_VERIFY)
            self.assertEqual(row["last_error"], "in_flight_lease_expired")

    def test_fencing_token_blocks_stale_worker_and_unfenced_transitions(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "fence.sqlite"
            watcher = dc.SQLiteWatchedTasks(db_path)
            watcher.watch("task-f", "system-inspection", "chan-priv", "msg-f", now_ts=1000)

            self.assertTrue(
                watcher.claim_for_delivery("task-f", owner="w1", lease_s=30, now_ts=1000, lease_token="tok-1")
            )
            # Wrong token or un-fenced caller cannot finalize or mutate an active IN_FLIGHT row
            self.assertFalse(watcher.mark_delivered("task-f", "COMPLETED", now_ts=1005, message_id="m1", lease_token="wrong"))
            self.assertFalse(watcher.mark_delivered("task-f", "COMPLETED", now_ts=1005, message_id="m1"))
            self.assertFalse(watcher.mark_pending_retry("task-f", reason="nope", now_ts=1005))
            self.assertFalse(watcher.mark_pending_verify("task-f", reason="nope", now_ts=1005))

            # Expired token cannot finalize even before expire_stale_leases() runs
            self.assertFalse(watcher.mark_delivered("task-f", "COMPLETED", now_ts=1030, message_id="m1", lease_token="tok-1"))
            self.assertFalse(watcher.mark_pending_retry("task-f", reason="late", now_ts=1030, lease_token="tok-1"))
            self.assertFalse(watcher.mark_pending_verify("task-f", reason="late", now_ts=1030, lease_token="tok-1"))

            # Expire stale lease -> PENDING_VERIFY (never PENDING)
            self.assertEqual(watcher.expire_stale_leases(now_ts=1030), 1)
            row = watcher.get_task("task-f")
            self.assertEqual(row["delivery_state"], dc.DELIVERY_PENDING_VERIFY)
            self.assertIsNone(row["lease_token"])

    def test_missing_direct_lookup_marks_blocked_lookup(self):
        class _NoLookupRuntime:
            def workspace(self, project_id):
                return {"tasks": []}

            @staticmethod
            def _safe_deliverable_name(name):
                return runtime19._safe_deliverable_name(name)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "lookup.sqlite"
            watcher = dc.SQLiteWatchedTasks(db_path)
            watcher.watch("gone-1", "system-inspection", "chan-priv", "msg-g", now_ts=1000)

            async def fake_send(channel_id, note, files):
                return "should-not-send"

            stats = asyncio.run(
                dlb.process_pending_deliveries(watcher=watcher, rt=_NoLookupRuntime(), comp=self.comp, send_fn=fake_send, now_ts=1000)
            )
            self.assertEqual(stats["blocked"], 1)
            self.assertEqual(stats["delivered"], 0)
            row = watcher.get_task("gone-1")
            self.assertEqual(row["delivery_state"], dc.DELIVERY_BLOCKED_LOOKUP)
            self.assertIn("no_direct_lookup", row["last_error"])

    def test_empty_and_malformed_artifacts_block_safely(self):
        class _BadArtRuntime:
            def __init__(self, artifacts, blobs=None):
                self.artifacts = artifacts
                self.blobs = blobs or {}

            def workspace(self, project_id):
                return {
                    "tasks": [
                        {
                            "task_id": "task-bad-art",
                            "state": "COMPLETED",
                            "result": {"finding": "Check artifact.", "artifacts": self.artifacts},
                        }
                    ]
                }

            def fetch_artifact_bytes(self, project_id, name, **kwargs):
                return self.blobs.get(name)

            @staticmethod
            def _safe_deliverable_name(name):
                return runtime19._safe_deliverable_name(name)

        async def fake_send(channel_id, note, files):
            return "msg-ok"

        cases = [
            ("empty_required", [{"name": "a.md", "required": True}], {"a.md": b""}, "empty_artifact:a.md"),
            ("blank_required_name", [{"name": "   ", "required": True}], {}, "missing_artifact_name"),
            ("malformed_entry", [123], {}, "malformed_artifact_entry"),
            ("non_bytes_blob", [{"name": "a.md", "required": True}], {"a.md": "not-bytes"}, "invalid_artifact_type:a.md:str"),
        ]
        for label, artifacts, blobs, expected_err in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                db_path = pathlib.Path(tmp) / "bad_art.sqlite"
                watcher = dc.SQLiteWatchedTasks(db_path)
                watcher.watch("task-bad-art", "system-inspection", "chan-priv", "msg-b", now_ts=1000)
                stats = asyncio.run(
                    dlb.process_pending_deliveries(
                        watcher=watcher,
                        rt=_BadArtRuntime(artifacts, blobs),
                        comp=self.comp,
                        send_fn=fake_send,
                        now_ts=1000,
                    )
                )
                self.assertEqual(stats["blocked"], 1)
                self.assertEqual(stats["delivered"], 0)
                row = watcher.get_task("task-bad-art")
                self.assertEqual(row["delivery_state"], dc.DELIVERY_BLOCKED_ARTIFACT)
                self.assertEqual(row["last_error"], expected_err)

        # Explicit allow_empty=True succeeds
        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "empty_ok.sqlite"
            watcher = dc.SQLiteWatchedTasks(db_path)
            watcher.watch("task-bad-art", "system-inspection", "chan-priv", "msg-e", now_ts=1000)
            stats = asyncio.run(
                dlb.process_pending_deliveries(
                    watcher=watcher,
                    rt=_BadArtRuntime([{"name": "empty.txt", "allow_empty": True}], {"empty.txt": b""}),
                    comp=self.comp,
                    send_fn=fake_send,
                    now_ts=1000,
                )
            )
            self.assertEqual(stats["delivered"], 1)
            self.assertEqual(watcher.get_task("task-bad-art")["delivery_state"], dc.DELIVERY_DELIVERED)

    def test_legacy_delivered_with_message_id_still_requires_reconciliation(self):
        import sqlite3

        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "legacy_mid.sqlite"
            con = sqlite3.connect(db_path)
            con.execute(
                """CREATE TABLE discord_watched_tasks (
                    task_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    channel_id TEXT NOT NULL,
                    reply_message_id TEXT,
                    last_state TEXT NOT NULL DEFAULT 'QUEUED',
                    delivered INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    delivery_state TEXT NOT NULL DEFAULT 'PENDING',
                    message_id TEXT
                )"""
            )
            con.execute(
                """INSERT INTO discord_watched_tasks
                   (task_id, project_id, channel_id, reply_message_id, last_state, delivered, created_at, updated_at, delivery_state, message_id)
                   VALUES ('legacy-mid', 'system-inspection', 'chan-priv', 'orig-1', 'COMPLETED', 1, 900, 950, 'DELIVERED', 'unverified-id')"""
            )
            con.execute(
                """INSERT INTO discord_watched_tasks
                   (task_id, project_id, channel_id, reply_message_id, last_state, delivered, created_at, updated_at, delivery_state, message_id)
                   VALUES ('legacy-mid-pending', 'system-inspection', 'chan-priv', 'orig-2', 'COMPLETED', 1, 901, 951, 'PENDING', 'unverified-id-2')"""
            )
            con.commit()
            con.close()

            watcher = dc.SQLiteWatchedTasks(db_path)
            # Pre-existing unverified message_id on legacy schema without lease_token is moved to PENDING_VERIFY
            self.assertEqual(watcher.get_task("legacy-mid-pending")["delivery_state"], dc.DELIVERY_PENDING_VERIFY)
            self.assertEqual(watcher.get_task("legacy-mid-pending")["last_error"], "legacy_unverified_delivery")

    def test_send_without_receipt_enters_pending_verify(self):
        class _OneTaskRuntime:
            def workspace(self, project_id):
                return {"tasks": [{"task_id": "task-nr", "state": "COMPLETED", "result": {"finding": "Done.", "artifacts": []}}]}

            @staticmethod
            def _safe_deliverable_name(name):
                return runtime19._safe_deliverable_name(name)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "no_receipt.sqlite"
            watcher = dc.SQLiteWatchedTasks(db_path)
            watcher.watch("task-nr", "system-inspection", "chan-priv", "msg-nr", now_ts=1000)

            async def send_none(channel_id, note, files):
                return None

            stats = asyncio.run(
                dlb.process_pending_deliveries(watcher=watcher, rt=_OneTaskRuntime(), comp=self.comp, send_fn=send_none, now_ts=1000)
            )
            self.assertEqual(stats["delivered"], 0)
            self.assertEqual(stats["pending_verify"], 1)
            row = watcher.get_task("task-nr")
            self.assertEqual(row["delivery_state"], dc.DELIVERY_PENDING_VERIFY)
            self.assertEqual(row["last_error"], "missing_send_receipt")

    def test_partial_watcher_rejected_fail_closed(self):
        class _PartialWatcher:
            def list_pending(self):
                return []

            def update_state(self, *args, **kwargs):
                pass

            def mark_delivered(self, *args, **kwargs):
                return True

        async def fake_send(channel_id, note, files):
            return "msg-x"

        with self.assertRaises(TypeError):
            asyncio.run(
                dlb.process_pending_deliveries(watcher=_PartialWatcher(), rt=self.rt, comp=self.comp, send_fn=fake_send)
            )

    def test_definitive_failure_with_fenced_lease_preserves_dedup(self):
        class _OneTaskRuntime:
            def workspace(self, project_id):
                return {"tasks": [{"task_id": "task-fl", "state": "COMPLETED", "result": {"finding": "Report FL.", "artifacts": []}}]}

            @staticmethod
            def _safe_deliverable_name(name):
                return runtime19._safe_deliverable_name(name)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = pathlib.Path(tmp) / "fenced_fail.sqlite"
            watcher = dc.SQLiteWatchedTasks(db_path)
            watcher.watch("task-fl", "system-inspection", "chan-priv", "msg-fl", now_ts=1000)

            async def expire_and_fail(channel_id, note, files):
                watcher.expire_stale_leases(now_ts=2000)
                raise ConnectionRefusedError("late_refused")

            stats = asyncio.run(
                dlb.process_pending_deliveries(
                    watcher=watcher,
                    rt=_OneTaskRuntime(),
                    comp=self.comp,
                    send_fn=expire_and_fail,
                    lease_s=30,
                    now_ts=1000,
                )
            )
            self.assertEqual(stats["failed"], 1)
            self.assertEqual(stats["pending_verify"], 1)
            self.assertEqual(watcher.get_task("task-fl")["delivery_state"], dc.DELIVERY_PENDING_VERIFY)
            # Dedup entry must remain intact because mark_pending_retry was fenced out
            self.assertIsNone(
                self.comp.format_notification(
                    event_key="done-task-fl",
                    level="completed",
                    summary="Done.\nReport FL.",
                    task_id="task-fl",
                    artifacts=[],
                    show_task_id=False,
                )
            )

    def test_confirmed_non_acceptance_retries_without_reconciliation(self):
        import urllib.error

        class _FlaggedError(Exception):
            non_accepted = True

        class _CustomPreAccept(Exception):
            pass

        _CustomPreAccept.__name__ = "PreAcceptError"

        class _Http429Error(Exception):
            status = 429

        class _OneTaskRuntime:
            def __init__(self, tid):
                self.tid = tid

            def workspace(self, project_id):
                return {"tasks": [{"task_id": self.tid, "state": "COMPLETED", "result": {"finding": f"Report {self.tid}.", "artifacts": []}}]}

            @staticmethod
            def _safe_deliverable_name(name):
                return runtime19._safe_deliverable_name(name)

        cases = [
            ("connection_refused", ConnectionRefusedError("never connected")),
            ("pre_accept_error", dlb.PreAcceptError("rejected before accept")),
            ("custom_pre_accept_name", _CustomPreAccept("pre-accept")),
            ("non_accepted_flag", _FlaggedError("not accepted")),
            ("http_429_status", _Http429Error("rate limited")),
            ("urllib_http_429", urllib.error.HTTPError("https://example.invalid", 429, "Too Many Requests", {}, None)),
        ]
        for label, exc in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                tid = f"task-na-{label}"
                db_path = pathlib.Path(tmp) / f"{label}.sqlite"
                watcher = dc.SQLiteWatchedTasks(db_path)
                watcher.watch(tid, "system-inspection", "chan-priv", "msg-na", now_ts=1000)
                rt = _OneTaskRuntime(tid)
                attempts = 0

                async def flaky_send(channel_id, note, files):
                    nonlocal attempts
                    attempts += 1
                    if attempts == 1:
                        raise exc
                    return f"msg-{label}-ok"

                # Tick 1: confirmed non-acceptance -> returns to PENDING immediately (no PENDING_VERIFY)
                s1 = asyncio.run(
                    dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=self.comp, send_fn=flaky_send, now_ts=1000)
                )
                self.assertEqual(s1["failed"], 1)
                self.assertEqual(s1["pending_verify"], 0)
                self.assertEqual(watcher.get_task(tid)["delivery_state"], dc.DELIVERY_PENDING)

                # Tick 2: retries cleanly without reconcile_fn (even inside 30s cooldown)
                self.now += 5.0
                s2 = asyncio.run(
                    dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=self.comp, send_fn=flaky_send, now_ts=1005)
                )
                self.assertEqual(s2["delivered"], 1)
                self.assertEqual(attempts, 2)
                row = watcher.get_task(tid)
                self.assertEqual(row["delivery_state"], dc.DELIVERY_DELIVERED)
                self.assertEqual(row["message_id"], f"msg-{label}-ok")

    def test_uncertain_errors_enter_pending_verify_fail_closed(self):
        import urllib.error

        class _OneTaskRuntime:
            def __init__(self, tid):
                self.tid = tid

            def workspace(self, project_id):
                return {"tasks": [{"task_id": self.tid, "state": "COMPLETED", "result": {"finding": f"Report {self.tid}.", "artifacts": []}}]}

            @staticmethod
            def _safe_deliverable_name(name):
                return runtime19._safe_deliverable_name(name)

        cases = [
            ("timeout", TimeoutError("timed out")),
            ("conn_reset", ConnectionResetError("reset mid-stream")),
            ("broken_pipe", BrokenPipeError("broken pipe")),
            ("os_error", OSError("network unreachable")),
            ("http_502", urllib.error.HTTPError("https://example.invalid", 502, "Bad Gateway", {}, None)),
            ("http_503", urllib.error.HTTPError("https://example.invalid", 503, "Service Unavailable", {}, None)),
            ("http_504", urllib.error.HTTPError("https://example.invalid", 504, "Gateway Timeout", {}, None)),
            ("unknown_value_error", ValueError("unexpected response")),
        ]
        for label, exc in cases:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                tid = f"task-u-{label}"
                db_path = pathlib.Path(tmp) / f"{label}.sqlite"
                watcher = dc.SQLiteWatchedTasks(db_path)
                watcher.watch(tid, "system-inspection", "chan-priv", "msg-u", now_ts=1000)
                rt = _OneTaskRuntime(tid)
                attempts = 0

                async def fail_send(channel_id, note, files):
                    nonlocal attempts
                    attempts += 1
                    raise exc

                s1 = asyncio.run(
                    dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=self.comp, send_fn=fail_send, now_ts=1000)
                )
                self.assertEqual(s1["pending_verify"], 1)
                self.assertEqual(watcher.get_task(tid)["delivery_state"], dc.DELIVERY_PENDING_VERIFY)

                # Must NOT blindly resend without reconciliation
                self.now += 60.0
                s2 = asyncio.run(
                    dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=self.comp, send_fn=fail_send, now_ts=1060)
                )
                self.assertEqual(s2["attempted"], 0)
                self.assertEqual(attempts, 1)

    def test_reconcile_not_found_variants_transition_to_pending_and_deliver(self):
        class _OneTaskRuntime:
            def __init__(self, tid):
                self.tid = tid

            def workspace(self, project_id):
                return {"tasks": [{"task_id": self.tid, "state": "COMPLETED", "result": {"finding": f"Report {self.tid}.", "artifacts": []}}]}

            @staticmethod
            def _safe_deliverable_name(name):
                return runtime19._safe_deliverable_name(name)

        # Unverified / bare not-found variants MUST remain PENDING_VERIFY (never blind-retry)
        for label, outcome in [
            ("bool_false", False),
            ("dict_found_false", {"found": False}),
            ("dict_status_not_found", {"status": "not_found"}),
            ("str_not_found", "not_found"),
            ("bare_authoritative_no_provenance", {"found": False, "status": "not_found", "authoritative": True}),
        ]:
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                tid = f"task-nf-{label}"
                db_path = pathlib.Path(tmp) / f"{label}.sqlite"
                watcher = dc.SQLiteWatchedTasks(db_path)
                watcher.watch(tid, "system-inspection", "chan-priv", "msg-nf", now_ts=1000)
                watcher.mark_pending_verify(tid, reason="prior_timeout", now_ts=1001)
                rt = _OneTaskRuntime(tid)
                sent = []

                async def ok_send(channel_id, note, files):
                    sent.append(note)
                    return f"msg-{label}"

                asyncio.run(
                    dlb.process_pending_deliveries(
                        watcher=watcher,
                        rt=rt,
                        comp=self.comp,
                        send_fn=ok_send,
                        reconcile_fn=lambda item, o=outcome: o,
                        now_ts=1002,
                    )
                )
                self.assertEqual(watcher.get_task(tid)["delivery_state"], dc.DELIVERY_PENDING_VERIFY)
                self.assertEqual(sent, [])

        # Authoritative not-found WITH full verifiable scan_provenance transitions to PENDING and delivers once
        with tempfile.TemporaryDirectory() as tmp:
            tid = "task-nf-authoritative"
            db_path = pathlib.Path(tmp) / "auth.sqlite"
            watcher = dc.SQLiteWatchedTasks(db_path)
            watcher.watch(tid, "system-inspection", "chan-priv", "msg-nf", now_ts=1000)
            watcher.mark_pending_verify(tid, reason="prior_timeout", now_ts=1001)
            rt = _OneTaskRuntime(tid)
            sent = []

            async def ok_send(channel_id, note, files):
                sent.append(note)
                return "msg-auth"

            asyncio.run(
                dlb.process_pending_deliveries(
                    watcher=watcher,
                    rt=rt,
                    comp=self.comp,
                    send_fn=ok_send,
                    reconcile_fn=lambda item: {
                        "found": False,
                        "status": "not_found",
                        "authoritative": True,
                        "scan_provenance": {
                            "complete_scan": True,
                            "permission_ok": True,
                            "consistency": "strong",
                            "scope": f"chan-priv/done-{tid}",
                            "checked_at": 1002,
                        },
                    },
                    now_ts=1002,
                )
            )
            self.assertEqual(watcher.get_task(tid)["delivery_state"], dc.DELIVERY_PENDING)
            self.assertEqual(sent, [])

            s2 = asyncio.run(
                dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=self.comp, send_fn=ok_send, now_ts=1003)
            )
            self.assertEqual(s2["delivered"], 1)
            self.assertEqual(len(sent), 1)
            self.assertEqual(watcher.get_task(tid)["delivery_state"], dc.DELIVERY_DELIVERED)


if __name__ == "__main__":
    unittest.main()
