"""Black-box HTTP acceptance suite for RI-004 recovery through Duo/runtime19/dispatch17.

Uses an isolated temporary SQLite store and an ephemeral localhost Duo ThreadingHTTPServer.
No live services, production DBs, secrets, or real CLI agents are touched.
"""
import json
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

import Duo
import dispatch17
import recovery_contract as rc
import research17 as store
import runtime19
import studio


class TestRI004HttpRecoveryAcceptance(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state_dir = self.tmp / "state"
        self.enterContext(patch.object(studio, "ROOT", self.state_dir))
        # Keep dispatch deterministic and offline: never spawn real CLI subprocesses.
        self.enterContext(
            patch.object(
                dispatch17.orch,
                "quota_status",
                return_value={"all_exhausted": True, "available": {}},
            )
        )
        # Avoid background wake threads racing with test setup of expired leases.
        self.enterContext(patch.object(runtime19, "wake_dispatch", return_value=False))

        Duo.initialize_runtime()
        runtime19.configure_runtime_schedule()

        self.server = Duo.ThreadingHTTPServer(("127.0.0.1", 0), Duo.Handler)
        self.port = self.server.server_address[1]
        self.enterContext(patch.object(Duo, "host", f"127.0.0.1:{self.port}", create=True))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.server_close)

    def _post(self, path, payload):
        host = f"127.0.0.1:{self.port}"
        req = urllib.request.Request(
            f"http://{host}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Host": host,
                "Origin": f"http://{host}",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def _create_project(self, project_id, retry_limit=3):
        code, body = self._post(
            "/runtime19",
            {
                "action": "project",
                "project_id": project_id,
                "title": f"RI-004 {project_id}",
                "goal": "Verify HTTP lease recovery",
                "mode": "AUTONOMOUS",
                "agents": ["codex", "agy"],
            },
        )
        self.assertEqual(code, 200, body)
        if retry_limit != 1:
            with store.transaction() as db:
                row = db.execute("SELECT config FROM orch_projects WHERE id=?", (project_id,)).fetchone()
                cfg = json.loads(row["config"])
                cfg["dispatch17"]["retry_limit"] = retry_limit
                db.execute("UPDATE orch_projects SET config=? WHERE id=?", (json.dumps(cfg), project_id))

    def _submit_task(self, project_id, request_id, instruction="Run recovery check"):
        code, body = self._post(
            "/runtime19",
            {
                "action": "submit",
                "project_id": project_id,
                "request_id": request_id,
                "instruction": instruction,
            },
        )
        self.assertEqual(code, 200, body)
        return body["answer"]

    def _tick_http(self):
        code, body = self._post(
            "/scheduler15",
            {"action": "run", "id": "agent-runtime19"},
        )
        self.assertEqual(code, 200, body)
        return body["answer"]

    def _workspace_task(self, project_id, task_id):
        code, body = self._post(
            "/runtime19",
            {"action": "workspace", "project_id": project_id},
        )
        self.assertEqual(code, 200, body)
        tasks = body["answer"]["tasks"]
        return next(t for t in tasks if t["task_id"] == task_id)

    def _expire_lease(self, project_id, task_id, *, state="RUNNING", run_token="tok-expired",
                      attempts=1, retry_limit=3, context_patch=None, expires=1.0):
        with store.transaction() as db:
            row = db.execute(
                "SELECT context FROM dispatch17 WHERE project_id=? AND task_id=?",
                (project_id, task_id),
            ).fetchone()
            ctx = json.loads(row["context"])
            if context_patch:
                ctx.update(context_patch)
            rec = ctx.get("recovery")
            if isinstance(rec, dict) and rec.get("fenced") is True and "worker_identity" not in ctx:
                import socket
                ctx["worker_identity"] = {
                    "host": socket.gethostname(),
                    "boot_id": "00000000-0000-0000-0000-000000000000",
                    "pid": 999999,
                    "pgid": 999999,
                    "start_time_ticks": 1,
                }
            db.execute(
                """UPDATE dispatch17
                   SET state=?, agent_id='agy', run_token=?, attempts=?, retry_limit=?,
                       expires=?, context=?, reason=''
                   WHERE project_id=? AND task_id=?""",
                (state, run_token, attempts, retry_limit, expires, json.dumps(ctx), project_id, task_id),
            )
            stored = db.execute(
                "SELECT * FROM dispatch17 WHERE project_id=? AND task_id=?",
                (project_id, task_id),
            ).fetchone()
        return dict(stored), ctx

    def test_expired_lease_with_valid_fenced_checkpoint_recovers_on_http_tick(self):
        pid = "ri004-resume"
        self._create_project(pid, retry_limit=3)
        tid = self._submit_task(pid, "req-resume")

        ckpt = self.tmp / "resume.ckpt.json"
        art = self.tmp / "partial.txt"
        art.write_text("checkpointed-data", encoding="utf-8")

        with store.transaction(write=False) as db:
            base_ctx = json.loads(
                db.execute("SELECT context FROM dispatch17 WHERE project_id=? AND task_id=?", (pid, tid)).fetchone()["context"]
            )
        patch_ctx = {
            "checkpoint_path": str(ckpt),
            "recovery": {
                "input_version": "v2",
                "idempotent": True,
                "fenced": True,
            "fence_source": "lease_expiry_verified",
                "failure_kind": "crash",
            },
        }
        full_ctx = dict(base_ctx, **patch_ctx)
        rc.seal_checkpoint(
            ckpt,
            task_id=tid,
            input_version="v2",
            context_obj=full_ctx,
            step=4,
            state_obj={"cursor": 99},
            artifact_path=art,
        )

        self._expire_lease(
            pid, tid, state="RUNNING", run_token="tok-r1", attempts=1, retry_limit=3, context_patch=patch_ctx
        )

        self._tick_http()

        task_view = self._workspace_task(pid, tid)
        self.assertEqual(task_view["state"], "QUEUED")
        self.assertEqual(task_view["reason"], "identity_bound_checkpoint_verified")

        with store.transaction(write=False) as db:
            row = db.execute("SELECT * FROM dispatch17 WHERE project_id=? AND task_id=?", (pid, tid)).fetchone()
            ev = db.execute(
                "SELECT body FROM research17_events WHERE project=? AND task=? AND kind='recovery' ORDER BY seq DESC LIMIT 1",
                (pid, tid),
            ).fetchone()
        self.assertIsNone(row["run_token"])
        self.assertIsNone(row["expires"])
        self.assertGreater(row["retry_at"], time.time() - 5)
        ctx = json.loads(row["context"])
        self.assertIn("resume_from", ctx)
        self.assertEqual(ctx["resume_from"]["task_id"], tid)
        self.assertEqual(ctx["resume_from"]["input_version"], "v2")
        self.assertEqual(ctx["resume_from"]["last_step"], 4)
        self.assertEqual(ctx["resume_from"]["state"], {"cursor": 99})
        self.assertIsNotNone(ev)
        ev_body = json.loads(ev["body"])
        self.assertEqual(ev_body["strategy"], "resume_checkpoint")
        self.assertTrue(ev_body["requeued"])

    def test_expired_dispatched_lease_with_fenced_recovery_metadata_retries_on_http_tick(self):
        pid = "ri004-retry"
        self._create_project(pid, retry_limit=3)
        tid = self._submit_task(pid, "req-retry")

        self._expire_lease(
            pid,
            tid,
            state="DISPATCHED",
            run_token="tok-d1",
            attempts=1,
            retry_limit=3,
            context_patch={
                "recovery": {
                    "input_version": "v1",
                    "idempotent": True,
                    "fenced": True,
            "fence_source": "lease_expiry_verified",
                    "failure_kind": "crash",
                }
            },
        )

        self._tick_http()

        task_view = self._workspace_task(pid, tid)
        self.assertEqual(task_view["state"], "QUEUED")
        self.assertEqual(task_view["reason"], "idempotent_fenced_retry")

        with store.transaction(write=False) as db:
            row = db.execute("SELECT * FROM dispatch17 WHERE project_id=? AND task_id=?", (pid, tid)).fetchone()
        self.assertIsNone(row["run_token"])
        self.assertIsNone(row["expires"])

    def test_expired_lease_with_fenced_false_fails_closed_on_http_tick(self):
        pid = "ri004-unfenced"
        self._create_project(pid, retry_limit=3)
        tid = self._submit_task(pid, "req-unfenced")

        ckpt = self.tmp / "unfenced.ckpt.json"
        with store.transaction(write=False) as db:
            base_ctx = json.loads(
                db.execute("SELECT context FROM dispatch17 WHERE project_id=? AND task_id=?", (pid, tid)).fetchone()["context"]
            )
        patch_ctx = {
            "checkpoint_path": str(ckpt),
            "recovery": {
                "input_version": "v1",
                "idempotent": False,
                "fenced": False,
                "failure_kind": "disconnect",
            },
        }
        rc.seal_checkpoint(
            ckpt,
            task_id=tid,
            input_version="v1",
            context_obj=dict(base_ctx, **patch_ctx),
            step=2,
            state_obj={"partial": True},
        )

        self._expire_lease(
            pid, tid, state="DISPATCHED", run_token="tok-uf1", attempts=1, retry_limit=3, context_patch=patch_ctx
        )

        self._tick_http()

        task_view = self._workspace_task(pid, tid)
        self.assertEqual(task_view["state"], "FAILED")
        self.assertEqual(task_view["reason"], "dispatch outcome unknown after timeout")
        self.assertTrue(ckpt.exists())
        with store.transaction(write=False) as db:
            ctx = json.loads(
                db.execute("SELECT context FROM dispatch17 WHERE project_id=? AND task_id=?", (pid, tid)).fetchone()["context"]
            )
        self.assertNotIn("resume_from", ctx)

    def test_expired_lease_without_recovery_metadata_fails_closed_on_http_tick(self):
        pid = "ri004-unopted"
        self._create_project(pid, retry_limit=3)
        tid = self._submit_task(pid, "req-unopted")

        self._expire_lease(pid, tid, state="RUNNING", run_token="tok-u1", attempts=1, retry_limit=3)

        self._tick_http()

        task_view = self._workspace_task(pid, tid)
        self.assertEqual(task_view["state"], "FAILED")
        self.assertEqual(task_view["reason"], "dispatch outcome unknown after timeout")

    def test_run_token_fencing_blocks_stale_updates_on_recovered_and_terminal_tasks(self):
        pid = "ri004-fence"
        self._create_project(pid, retry_limit=3)

        # Case A: recovered task (QUEUED with run_token=NULL) rejects stale _finish & recover_task
        tid_rec = self._submit_task(pid, "req-fence-rec")
        stale_rec, _ = self._expire_lease(
            pid,
            tid_rec,
            state="RUNNING",
            run_token="tok-old-rec",
            attempts=1,
            retry_limit=3,
            context_patch={"recovery": {"idempotent": True, "fenced": True, "fence_source": "lease_expiry_verified", "failure_kind": "crash"}},
        )
        self._tick_http()
        self.assertEqual(self._workspace_task(pid, tid_rec)["state"], "QUEUED")

        fin_rec = dispatch17._finish(
            stale_rec, {"finding": "stale overwrite", "next_step": "nope"}, "sess-stale", "", 0
        )
        self.assertEqual(fin_rec["state"], "STALE")
        with store.transaction() as db:
            rec_again = dispatch17.recover_task(db, stale_rec, failure_kind="crash")
        self.assertEqual(rec_again["state"], "STALE")
        view_rec = self._workspace_task(pid, tid_rec)
        self.assertEqual(view_rec["state"], "QUEUED")
        self.assertEqual(view_rec["reason"], "idempotent_fenced_retry")
        self.assertIsNone(view_rec["result"])

        # Case B: terminal task (FAILED) rejects stale _finish & recover_task
        tid_fail = self._submit_task(pid, "req-fence-fail")
        stale_fail, _ = self._expire_lease(
            pid, tid_fail, state="RUNNING", run_token="tok-old-fail", attempts=1, retry_limit=3
        )
        self._tick_http()
        self.assertEqual(self._workspace_task(pid, tid_fail)["state"], "FAILED")

        fin_fail = dispatch17._finish(
            stale_fail, {"finding": "stale overwrite", "next_step": "nope"}, "sess-stale", "", 0
        )
        self.assertEqual(fin_fail["state"], "STALE")
        with store.transaction() as db:
            rec_fail = dispatch17.recover_task(db, stale_fail, failure_kind="crash")
        self.assertEqual(rec_fail["state"], "STALE")
        view_fail = self._workspace_task(pid, tid_fail)
        self.assertEqual(view_fail["state"], "FAILED")
        self.assertEqual(view_fail["reason"], "dispatch outcome unknown after timeout")
        self.assertIsNone(view_fail["result"])

        # Case C: active task with a newer run_token rejects stale snapshot
        tid_live = self._submit_task(pid, "req-fence-live")
        stale_live, _ = self._expire_lease(
            pid, tid_live, state="RUNNING", run_token="tok-stale", attempts=1, retry_limit=3, expires=time.time() + 300
        )
        with store.transaction() as db:
            db.execute(
                "UPDATE dispatch17 SET run_token='tok-current' WHERE project_id=? AND task_id=?",
                (pid, tid_live),
            )
        fin_live = dispatch17._finish(
            stale_live, {"finding": "stale overwrite", "next_step": "nope"}, "sess-stale", "", 0
        )
        self.assertEqual(fin_live["state"], "STALE")
        with store.transaction() as db:
            rec_live = dispatch17.recover_task(db, stale_live, failure_kind="crash")
        self.assertEqual(rec_live["state"], "STALE")
        with store.transaction(write=False) as db:
            live_row = db.execute(
                "SELECT state, run_token, result FROM dispatch17 WHERE project_id=? AND task_id=?",
                (pid, tid_live),
            ).fetchone()
        self.assertEqual(live_row["state"], "RUNNING")
        self.assertEqual(live_row["run_token"], "tok-current")
        self.assertIsNone(live_row["result"])


if __name__ == "__main__":
    unittest.main()
