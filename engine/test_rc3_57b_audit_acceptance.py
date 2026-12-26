"""Independent behavioral acceptance tests for all 3 57b4e06 audit findings (WS1, WS2, WS3)."""
import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discord_companion as dc
import discord_live_bot as dlb
import dispatch17
import runtime19
import studio


class TestRC357BAuditAcceptance(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self._orig_root = studio.ROOT
        studio.ROOT = self.tmp / "state"
        studio.ROOT.mkdir(parents=True, exist_ok=True)
        self.cfg = dc.DiscordAuthConfig(
            owner_user_ids=frozenset({"owner-1"}),
            allowed_channel_ids=frozenset({"123"}),
            approval_secret="test-secret-key",
            allow_dm=False,
            default_project_id="ws-proj",
        )

    def tearDown(self):
        studio.ROOT = self._orig_root
        self._tmp.cleanup()

    def test_ws1_unresolved_publishing_marker_blocks_before_retry_and_recovers_after_retry(self):
        pid = runtime19.project("ws1-sigkill", "SIGKILL Ordering", "Marker ordering")
        art_dir = studio.ROOT / "workspaces" / pid / "artifacts"

        # 1. Simulate SIGKILL during FIRST publication (v1 copied + .publishing marker remains, not in manifest)
        v1_dir = art_dir / "_tasks" / "t-1" / "v1"
        v1_dir.mkdir(parents=True, exist_ok=True)
        (v1_dir / "report.md").write_text("partial-v1", encoding="utf-8")
        (v1_dir / "report.md.publishing").write_text("", encoding="utf-8")
        # Watcher BEFORE retry MUST raise RuntimeError (never deliver [])
        with self.assertRaises(RuntimeError):
            runtime19.deliverables(pid, task_id="t-1")
        # Retry cleanly quarantines v1+marker and publishes v2
        src = self.tmp / "retry" / "report.md"
        src.parent.mkdir(parents=True, exist_ok=True)
        src.write_text("clean-v2", encoding="utf-8")
        r2 = runtime19.register_deliverable(pid, str(src), task_id="t-1")
        self.assertEqual(r2["version"], 2)
        listed = runtime19.deliverables(pid, task_id="t-1")
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["version"], 2)

        # 2. Simulate SIGKILL during SECOND publication (v3 copied + marker remains while v2 is committed)
        v3_dir = art_dir / "_tasks" / "t-1" / "v3"
        v3_dir.mkdir(parents=True, exist_ok=True)
        (v3_dir / "report.md").write_text("partial-v3", encoding="utf-8")
        (v3_dir / "report.md.publishing").write_text("", encoding="utf-8")
        with self.assertRaises(RuntimeError):
            runtime19.deliverables(pid, task_id="t-1")
        # Retry resolves stale marker and publishes v4 cleanly
        src4 = self.tmp / "retry4" / "report.md"
        src4.parent.mkdir(parents=True, exist_ok=True)
        src4.write_text("clean-v4", encoding="utf-8")
        r4 = runtime19.register_deliverable(pid, str(src4), task_id="t-1")
        self.assertEqual(r4["version"], 4)
        self.assertEqual(sorted(d["version"] for d in runtime19.deliverables(pid, task_id="t-1")), [2, 4])

    def test_ws1_post_commit_marker_does_not_bypass_rollback_detection(self):
        pid = runtime19.project("ws1-postcommit", "Post-commit Marker", "Rollback guard")
        f1 = self.tmp / "a" / "report.md"
        f2 = self.tmp / "b" / "report.md"
        f1.parent.mkdir(parents=True, exist_ok=True)
        f2.parent.mkdir(parents=True, exist_ok=True)
        f1.write_text("v1", encoding="utf-8")
        f2.write_text("v2", encoding="utf-8")
        r1 = runtime19.register_deliverable(pid, str(f1), task_id="t-rb")
        r2 = runtime19.register_deliverable(pid, str(f2), task_id="t-rb")
        art_dir = studio.ROOT / "workspaces" / pid / "artifacts"
        # Leave stale .publishing marker after commit AND roll back manifest to v1 only
        (art_dir / r2["relpath"]).with_name("report.md.publishing").write_text("", encoding="utf-8")
        mp = art_dir / "_manifest.json"
        mp.write_text(json.dumps([r1]), encoding="utf-8")
        with self.assertRaises(RuntimeError):
            runtime19.deliverables(pid, task_id="t-rb")

    def test_ws2_subsecond_same_second_and_equal_timestamp_blocked(self):
        attempt_ts = 1798288957.0269353
        cases = [
            ("same_second_6ms_before", 1798288957.0201244, 1),
            ("exact_equal_timestamp", 1798288957.0269353, 1),
            ("strictly_after_strong_match", 1798288957.0500000, 2),
        ]
        for label, checked_at, expected_sends in cases:
            with self.subTest(label=label):
                db = self.tmp / f"{label}.sqlite"
                w = dc.SQLiteWatchedTasks(db)
                w.watch("task-A", "ws-proj", "123", reply_message_id="m-1", now_ts=1798288957)
                calls = []

                class _RT:
                    def workspace(self, pid):
                        return {"tasks": [{"task_id": "task-A", "state": "COMPLETED", "result": {"summary": "ok"}}]}

                    def _safe_deliverable_name(self, name):
                        return True

                comp = dc.DiscordCompanion(self.cfg, runtime_mod=_RT(), watched_tasks=w)

                async def _send(ch, note, files):
                    calls.append(ch)
                    if len(calls) == 1:
                        raise TimeoutError("lost_ack")
                    return "msg-2"

                def _reconcile(item):
                    return {
                        "found": False,
                        "status": "not_found",
                        "authoritative": True,
                        "scan_provenance": {
                            "complete_scan": True,
                            "permission_ok": True,
                            "consistency": "strong",
                            "scope": "ch:123/task:task-A",
                            "checked_at": checked_at,
                        },
                    }

                asyncio.run(dlb.process_pending_deliveries(watcher=w, rt=_RT(), comp=comp, send_fn=_send, now_ts=attempt_ts))
                self.assertAlmostEqual(w.get_task("task-A")["send_attempt_at"], attempt_ts, places=5)
                w2 = dc.SQLiteWatchedTasks(db)
                asyncio.run(dlb.process_pending_deliveries(watcher=w2, rt=_RT(), comp=comp, send_fn=_send, reconcile_fn=_reconcile, now_ts=attempt_ts + 2.0))
                asyncio.run(dlb.process_pending_deliveries(watcher=w2, rt=_RT(), comp=comp, send_fn=_send, reconcile_fn=_reconcile, now_ts=attempt_ts + 3.0))
                self.assertEqual(len(calls), expected_sends)

    def test_ws3_trusted_recovery_eligibility_readonly_only(self):
        # 1. Read-only system_inspection task receives server-generated trusted recovery metadata
        tid_ro = runtime19.submit(
            None,
            "Check disk usage and failed services.",
            request_id="ro-rec-1",
            system_inspection=True,
            allow_readonly_tools=True,
        )
        # 2. Normal EXECUTION project task does NOT receive recovery metadata (negative control)
        pid = runtime19.project("ws3-exec", "Exec Project", "Normal project", mode="AUTONOMOUS")
        tid_ex = runtime19.submit(pid, "Update configuration file.", request_id="ex-rec-1")

        with dispatch17.store.transaction(write=False) as db:
            ro_ctx = json.loads(db.execute("SELECT context FROM dispatch17 WHERE task_id=?", (tid_ro,)).fetchone()["context"])
            ex_ctx = json.loads(db.execute("SELECT context FROM dispatch17 WHERE task_id=?", (tid_ex,)).fetchone()["context"])

        self.assertIn("recovery", ro_ctx)
        self.assertEqual(ro_ctx["recovery"]["trusted_source"], "runtime19_server_policy")
        self.assertTrue(ro_ctx["recovery"]["idempotent"])
        self.assertNotIn("recovery", ex_ctx)


if __name__ == "__main__":
    unittest.main()
