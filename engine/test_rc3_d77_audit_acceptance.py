"""Independent behavioral acceptance tests for all 3 d77d2e6 audit findings (WS1, WS2, WS3)."""
import asyncio
import errno
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discord_companion as dc
import discord_live_bot as dlb
import dispatch17
import runtime19
import studio


class TestRC3D77AuditAcceptance(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self._orig_root = studio.ROOT
        studio.ROOT = self.tmp / "state"
        studio.ROOT.mkdir(parents=True, exist_ok=True)
        self.db_path = self.tmp / "watcher.sqlite"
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

    def test_ws1_interrupted_first_and_second_publication_recovers_listing_and_delivery(self):
        pid = runtime19.project("ws1-int", "WS1 Interrupted", "ENOSPC manifest write")
        orig_save = runtime19._save_artifact_manifest
        calls = {"n": 0}

        def _fail_once(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise OSError(errno.ENOSPC, "No space left on device")
            return orig_save(*args, **kwargs)

        # 1. Interrupted FIRST publication (v1)
        f1 = self.tmp / "f1" / "report.md"
        f1.parent.mkdir(parents=True, exist_ok=True)
        f1.write_text("first-pub", encoding="utf-8")
        with mock.patch.object(runtime19, "_save_artifact_manifest", side_effect=_fail_once):
            with self.assertRaises(OSError):
                runtime19.register_deliverable(pid, str(f1), task_id="task-1")
        # Retry succeeds and listing MUST succeed (no HTTP 502!)
        r1 = runtime19.register_deliverable(pid, str(f1), task_id="task-1")
        listed1 = runtime19.deliverables(pid, task_id="task-1")
        self.assertEqual(len(listed1), 1)
        self.assertEqual(listed1[0]["sha256"], r1["sha256"])

        # 2. Interrupted SECOND publication (v2)
        calls["n"] = 0
        f2 = self.tmp / "f2" / "report.md"
        f2.parent.mkdir(parents=True, exist_ok=True)
        f2.write_text("second-pub", encoding="utf-8")
        with mock.patch.object(runtime19, "_save_artifact_manifest", side_effect=_fail_once):
            with self.assertRaises(OSError):
                runtime19.register_deliverable(pid, str(f2), task_id="task-1")
        r2 = runtime19.register_deliverable(pid, str(f2), task_id="task-1")
        listed2 = runtime19.deliverables(pid, task_id="task-1")
        self.assertEqual(sorted(d["sha256"] for d in listed2), sorted([r1["sha256"], r2["sha256"]]))

        # Rollback check MUST STILL raise RuntimeError!
        mp = studio.ROOT / "workspaces" / pid / "artifacts" / "_manifest.json"
        orig_mp = mp.read_text(encoding="utf-8")
        data = json.loads(orig_mp)
        mp.write_text(json.dumps([data[0]]), encoding="utf-8")
        with self.assertRaises(RuntimeError):
            runtime19.deliverables(pid, task_id="task-1")
        mp.write_text(orig_mp, encoding="utf-8")
        self.assertEqual(len(runtime19.deliverables(pid, task_id="task-1")), 2)

    def test_ws2_exact_reconciliation_scope_and_send_attempt_at_matrix(self):
        # Matrix: watcher created at 1000, send attempt at 1100, expected channel=123, task=task-A
        cases = [
            ("scan_at_999", 999, "ch:123/task:task-A", "strong", 1),
            ("pre_send_scan_at_1010", 1010, "ch:123/task:task-A", "strong", 1),
            ("wrong_channel_456", 1105, "ch:456/task:task-A", "strong", 1),
            ("prefix_channel_1234", 1105, "ch:1234/task:task-A", "strong", 1),
            ("wrong_task_task_B", 1105, "ch:123/task:task-B", "strong", 1),
            ("eventual_consistency", 1105, "ch:123/task:task-A", "eventual", 1),
            ("valid_fresh_strong_match", 1105, "ch:123/task:task-A", "strong", 2),
        ]
        for label, checked_at, scope, consistency, expected_calls in cases:
            with self.subTest(label=label):
                db = self.tmp / f"{label}.sqlite"
                w = dc.SQLiteWatchedTasks(db)
                w.watch("task-A", "ws-proj", "123", reply_message_id="m-1", now_ts=1000)
                calls = []

                class _RT:
                    def workspace(self, pid):
                        return {"tasks": [{"task_id": "task-A", "state": "COMPLETED", "result": {"summary": "ok"}}]}

                    def _safe_deliverable_name(self, name):
                        return True

                comp = dc.DiscordCompanion(self.cfg, runtime_mod=_RT(), watched_tasks=w)

                async def _send(ch, note, files):
                    calls.append((ch, note))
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
                            "consistency": consistency,
                            "scope": scope,
                            "checked_at": checked_at,
                        },
                    }

                # Pass 1: send attempt at 1100 -> TimeoutError -> PENDING_VERIFY (send_attempt_at=1100 persisted!)
                asyncio.run(dlb.process_pending_deliveries(watcher=w, rt=_RT(), comp=comp, send_fn=_send, now_ts=1100))
                self.assertEqual(w.get_task("task-A")["send_attempt_at"], 1100)
                # Pass 2: reopen watcher and reconcile
                w2 = dc.SQLiteWatchedTasks(db)
                asyncio.run(dlb.process_pending_deliveries(watcher=w2, rt=_RT(), comp=comp, send_fn=_send, reconcile_fn=_reconcile, now_ts=1120))
                # Pass 3: retry if authorized by valid absence
                asyncio.run(dlb.process_pending_deliveries(watcher=w2, rt=_RT(), comp=comp, send_fn=_send, reconcile_fn=_reconcile, now_ts=1130))
                self.assertEqual(len(calls), expected_calls, f"{label}: expected {expected_calls} sends, got {len(calls)}")

    def test_ws3_all_reaper_entrypoints_agree_and_explicit_none_fails_closed(self):
        # Capture identity while process is ALIVE, then let it exit (matching real _execute_cli())
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.5)"], start_new_session=True)
        ident = dispatch17.capture_worker_identity(p.pid)
        p.wait(timeout=5)
        self.assertIsNotNone(ident)
        ctx = {
            "worker_identity": ident,
            "recovery": {"input_version": "v1", "idempotent": True, "failure_kind": "crash"},
        }
        orig_db = dispatch17.store.ROOT if hasattr(dispatch17.store, "ROOT") else None
        for mode in ("reap_default", "take_default", "tick_default", "reap_explicit_none", "take_explicit_none"):
            with self.subTest(mode=mode):
                st_dir = self.tmp / f"d17_{mode}"
                st_dir.mkdir(parents=True, exist_ok=True)
                with mock.patch.object(studio, "ROOT", st_dir):
                    with dispatch17.store.transaction() as db:
                        dispatch17.init(db)
                        db.execute(
                            """INSERT INTO dispatch17
                               (project_id,task_id,agent_id,prompt,priority,owner,resource_budget,approval_state,
                                expected_artifacts,timeout,retry_limit,idempotency_key,state,round,context,attempts,run_token,expires)
                               VALUES ('p','t','codex','do',50,'duo','{}','SCOPED','[]',60,1,'k','RUNNING',1,?,1,'tok1',1.0)""",
                            (json.dumps(ctx),),
                        )
                    if mode == "reap_default":
                        dispatch17.reap_expired_leases()
                    elif mode == "take_default":
                        dispatch17._take({"codex": True})
                    elif mode == "tick_default":
                        dispatch17.tick(availability={"codex": True})
                    elif mode == "reap_explicit_none":
                        dispatch17.reap_expired_leases(fence_verifier=None)
                    elif mode == "take_explicit_none":
                        dispatch17._take({"codex": True}, fence_verifier=None)
                    with dispatch17.store.transaction(write=False) as db:
                        st = db.execute("SELECT state FROM dispatch17 WHERE project_id='p' AND task_id='t'").fetchone()["state"]
                    if mode.endswith("_default"):
                        self.assertEqual(st, "QUEUED", f"{mode} must recover eligible expired task")
                    else:
                        self.assertEqual(st, "FAILED", f"{mode} must fail closed when fence_verifier=None")


if __name__ == "__main__":
    unittest.main()
