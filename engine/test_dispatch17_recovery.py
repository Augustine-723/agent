"""Isolated unit tests for RI-004 dispatch17.recover_task() wiring."""
import contextlib
import json
import pathlib
import sqlite3
import tempfile
import unittest
from unittest import mock

import dispatch17
import recovery_contract as rc


def _make_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute(dispatch17.TABLE)
    return db


def _insert_row(db, *, project_id="proj-ri004", task_id="task-1", state="RUNNING",
                context=None, attempts=1, retry_limit=3, run_token="tok-1", expires=100.0):
    ctx = context if context is not None else {"goal": "verify recovery", "model": "agy"}
    db.execute(
        """INSERT INTO dispatch17(
               project_id, task_id, agent_id, prompt, priority, owner, resource_budget,
               approval_state, expected_artifacts, timeout, retry_limit, idempotency_key,
               state, round, context, attempts, run_token, expires, retry_at, reason
           ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            project_id, task_id, "agy", "run step", 50, "duo", "{}", "SCOPED",
            '["structured_result"]', 60, retry_limit, f"idem-{task_id}", state, 1,
            json.dumps(ctx), attempts, run_token, expires, 0, "",
        ),
    )
    return db.execute(
        "SELECT * FROM dispatch17 WHERE project_id=? AND task_id=?",
        (project_id, task_id),
    ).fetchone()


class TestDispatch17Recovery(unittest.TestCase):
    def test_valid_identity_bound_checkpoint_resumes_and_injects_resume_from(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            art = p / "partial.out"
            art.write_text("step-3-state", encoding="utf-8")
            ckpt = p / "ckpt.json"
            ctx = {"goal": "verify recovery", "model": "agy"}
            rc.seal_checkpoint(
                ckpt,
                task_id="task-resume",
                input_version="v2",
                context_obj=ctx,
                step=3,
                state_obj={"cursor": 42},
                artifact_path=art,
            )

            db = _make_db()
            row = _insert_row(db, task_id="task-resume", context=ctx, attempts=1, retry_limit=3, run_token="tok-old")
            outcome = dispatch17.recover_task(
                db, row, failure_kind="crash", checkpoint_path=ckpt, input_version="v2", now=1000.0
            )

            self.assertTrue(outcome["requeued"])
            self.assertEqual(outcome["strategy"], "resume_checkpoint")
            self.assertEqual(outcome["state"], "QUEUED")
            self.assertEqual(outcome["checkpoint_reason"], "verified")
            self.assertIsNotNone(outcome["resume_from"])
            self.assertEqual(outcome["resume_from"]["last_step"], 3)
            self.assertEqual(outcome["resume_from"]["state"], {"cursor": 42})
            self.assertEqual(outcome["resume_from"]["task_id"], "task-resume")
            self.assertEqual(outcome["resume_from"]["input_version"], "v2")

            stored = db.execute("SELECT * FROM dispatch17 WHERE task_id='task-resume'").fetchone()
            self.assertEqual(stored["state"], "QUEUED")
            self.assertIsNone(stored["run_token"])
            self.assertIsNone(stored["expires"])
            self.assertEqual(stored["retry_at"], 1030.0)
            stored_ctx = json.loads(stored["context"])
            self.assertIn("resume_from", stored_ctx)
            self.assertEqual(stored_ctx["resume_from"]["last_step"], 3)

            # Subsequent recovery check with resume_from already injected stays identity-valid.
            second = dispatch17.choose_recovery(stored, checkpoint_path=ckpt, input_version="v2")
            self.assertEqual(second["strategy"], "resume_checkpoint")
            self.assertEqual(second["checkpoint_reason"], "verified")

    def test_corrupted_or_mismatched_checkpoint_is_quarantined_and_not_resumed(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            ctx = {"goal": "verify recovery", "model": "codex"}

            # Case 1: corrupted JSON checkpoint
            corrupt_ckpt = p / "corrupt.json"
            corrupt_ckpt.write_text("{not-valid-json", encoding="utf-8")
            db = _make_db()
            row_a = _insert_row(db, task_id="task-corrupt", context=ctx, attempts=1, retry_limit=3)
            out_a = dispatch17.recover_task(
                db, row_a, failure_kind="crash", checkpoint_path=corrupt_ckpt, idempotent=True, fenced=True, now=500.0
            )
            self.assertFalse(corrupt_ckpt.exists())
            self.assertTrue((p / "corrupt.json.quarantined").exists())
            self.assertEqual(out_a["checkpoint_reason"], "malformed_checkpoint")
            self.assertNotEqual(out_a["strategy"], "resume_checkpoint")
            self.assertEqual(out_a["strategy"], "safe_retry")
            self.assertTrue(out_a["requeued"])
            self.assertIsNone(out_a["resume_from"])
            stored_a_ctx = json.loads(db.execute("SELECT context FROM dispatch17 WHERE task_id='task-corrupt'").fetchone()["context"])
            self.assertNotIn("resume_from", stored_a_ctx)

            # Case 2: validly sealed checkpoint bound to a different task_id
            wrong_ckpt = p / "wrong-task.json"
            rc.seal_checkpoint(wrong_ckpt, task_id="other-task", input_version="v1", context_obj=ctx, step=2, state_obj={"x": 1})
            row_b = _insert_row(db, task_id="task-mismatch", context=ctx, attempts=1, retry_limit=3)
            out_b = dispatch17.recover_task(
                db, row_b, failure_kind="disconnect", checkpoint_path=wrong_ckpt, idempotent=False, fenced=True, now=500.0
            )
            self.assertFalse(wrong_ckpt.exists())
            self.assertTrue((p / "wrong-task.json.quarantined").exists())
            self.assertEqual(out_b["checkpoint_reason"], "task_id_mismatch")
            self.assertEqual(out_b["strategy"], "explicit_block")
            self.assertEqual(out_b["state"], "FAILED")
            self.assertFalse(out_b["requeued"])
            self.assertIsNone(out_b["resume_from"])

    def test_retry_exhausted_and_unfenced_non_idempotent_escalate_without_requeue(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            ctx = {"goal": "verify recovery", "model": "agy"}
            ckpt = p / "valid.json"
            rc.seal_checkpoint(ckpt, task_id="task-exhausted", input_version="v1", context_obj=ctx, step=5, state_obj={"ok": True})

            db = _make_db()
            # Retry exhausted even with a valid checkpoint -> explicit_block / FAILED
            row_exhausted = _insert_row(db, task_id="task-exhausted", context=ctx, attempts=4, retry_limit=3)
            out_exhausted = dispatch17.recover_task(db, row_exhausted, failure_kind="crash", checkpoint_path=ckpt)
            self.assertEqual(out_exhausted["strategy"], "explicit_block")
            self.assertEqual(out_exhausted["reason"], "retry_limit_exhausted")
            self.assertEqual(out_exhausted["state"], "FAILED")
            self.assertFalse(out_exhausted["requeued"])
            self.assertEqual(db.execute("SELECT state FROM dispatch17 WHERE task_id='task-exhausted'").fetchone()["state"], "FAILED")

            # retry_limit=0 with attempts=1 (initial run done, 0 retries allowed) must NOT coerce 0 to 1
            row_zero = _insert_row(db, task_id="task-zero-limit", context=ctx, attempts=1, retry_limit=0)
            out_zero = dispatch17.recover_task(db, row_zero, failure_kind="crash")
            self.assertEqual(out_zero["strategy"], "explicit_block")
            self.assertEqual(out_zero["reason"], "retry_limit_exhausted")
            self.assertFalse(out_zero["requeued"])

            # Unfenced non-idempotent disconnect -> explicit_block / FAILED (no blind retry)
            row_unfenced = _insert_row(db, task_id="task-unfenced", context=ctx, attempts=1, retry_limit=3)
            out_unfenced = dispatch17.recover_task(
                db, row_unfenced, failure_kind="disconnect", idempotent=False, fenced=False
            )
            self.assertEqual(out_unfenced["strategy"], "explicit_block")
            self.assertEqual(out_unfenced["reason"], "duplicate_side_effect_risk_unfenced")
            self.assertEqual(out_unfenced["state"], "FAILED")
            self.assertFalse(out_unfenced["requeued"])
            self.assertEqual(db.execute("SELECT state FROM dispatch17 WHERE task_id='task-unfenced'").fetchone()["state"], "FAILED")

            # replan does not blindly requeue
            row_replan = _insert_row(db, task_id="task-replan", context=ctx, attempts=0, retry_limit=3)
            out_replan = dispatch17.recover_task(db, row_replan, failure_kind="tool_blocked")
            self.assertEqual(out_replan["strategy"], "replan")
            self.assertEqual(out_replan["state"], "FAILED")
            self.assertFalse(out_replan["requeued"])

            # Fenced stale run_token guard prevents overwriting a newer lease
            row_stale = _insert_row(db, task_id="task-stale", context=ctx, attempts=0, retry_limit=3, run_token="tok-new")
            stale_snapshot = dict(row_stale) | {"run_token": "tok-old"}
            out_stale = dispatch17.recover_task(db, stale_snapshot, failure_kind="crash")
            self.assertEqual(out_stale["state"], "STALE")
            self.assertFalse(out_stale["requeued"])
            self.assertEqual(db.execute("SELECT run_token FROM dispatch17 WHERE task_id='task-stale'").fetchone()["run_token"], "tok-new")


class TestDispatch17TakeReaper(unittest.TestCase):
    def _run_take(self, db):
        @contextlib.contextmanager
        def _fake_tx(write=True):
            yield db

        with mock.patch.object(dispatch17.store, "transaction", _fake_tx), \
             mock.patch.object(dispatch17, "init", lambda conn: None):
            return dispatch17._take(
                {"agy": True, "codex": True},
                fence_verifier=lambda s, n: bool((json.loads(s["context"] or "{}").get("recovery") or {}).get("fenced") is True),
            )

    def test_take_reaps_expired_valid_checkpoint_requeues_with_resume_from(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            art = p / "part.bin"
            art.write_text("checkpoint-payload", encoding="utf-8")
            ckpt = p / "ckpt.json"
            ctx = {
                "goal": "ri-004 take resume",
                "model": "agy",
                "checkpoint_path": str(ckpt),
                "recovery": {"input_version": "v3", "idempotent": True, "fenced": True, "fence_source": "lease_expiry_verified", "failure_kind": "crash"},
            }
            rc.seal_checkpoint(
                ckpt,
                task_id="take-resume",
                input_version="v3",
                context_obj=ctx,
                step=4,
                state_obj={"offset": 12},
                artifact_path=art,
            )

            db = _make_db()
            _insert_row(db, task_id="take-resume", state="RUNNING", context=ctx, attempts=1, retry_limit=3, run_token="tok-r1", expires=1.0)
            self._run_take(db)

            stored = db.execute("SELECT * FROM dispatch17 WHERE task_id='take-resume'").fetchone()
            self.assertEqual(stored["state"], "QUEUED")
            self.assertIsNone(stored["run_token"])
            self.assertIsNone(stored["expires"])
            self.assertGreater(stored["retry_at"], 0)
            stored_ctx = json.loads(stored["context"])
            self.assertIn("resume_from", stored_ctx)
            self.assertEqual(stored_ctx["resume_from"]["task_id"], "take-resume")
            self.assertEqual(stored_ctx["resume_from"]["input_version"], "v3")
            self.assertEqual(stored_ctx["resume_from"]["last_step"], 4)
            self.assertEqual(stored_ctx["resume_from"]["state"], {"offset": 12})

    def test_take_reaps_expired_corrupt_or_mismatched_checkpoint_quarantined_not_resumed(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            db = _make_db()

            # Corrupt checkpoint
            corrupt_ckpt = p / "corrupt.json"
            corrupt_ckpt.write_text("{bad-json", encoding="utf-8")
            ctx_corrupt = {
                "goal": "ri-004 take corrupt",
                "checkpoint_path": str(corrupt_ckpt),
                "recovery": {"input_version": "v1", "idempotent": True, "fenced": True, "fence_source": "lease_expiry_verified", "failure_kind": "crash"},
            }
            _insert_row(db, task_id="take-corrupt", state="RUNNING", context=ctx_corrupt, attempts=1, retry_limit=3, run_token="tok-c1", expires=1.0)

            # Mismatched task_id checkpoint with non-idempotent task -> FAILED without resume
            wrong_ckpt = p / "wrong.json"
            ctx_mismatch = {
                "goal": "ri-004 take mismatch",
                "checkpoint_path": str(wrong_ckpt),
                "recovery": {"input_version": "v1", "idempotent": False, "fenced": True, "fence_source": "lease_expiry_verified", "failure_kind": "disconnect"},
            }
            rc.seal_checkpoint(wrong_ckpt, task_id="someone-else", input_version="v1", context_obj=ctx_mismatch, step=2, state_obj={"k": "v"})
            _insert_row(db, task_id="take-mismatch", state="DISPATCHED", context=ctx_mismatch, attempts=1, retry_limit=3, run_token="tok-m1", expires=1.0)

            self._run_take(db)

            self.assertFalse(corrupt_ckpt.exists())
            self.assertTrue((p / "corrupt.json.quarantined").exists())
            corrupt_row = db.execute("SELECT * FROM dispatch17 WHERE task_id='take-corrupt'").fetchone()
            self.assertEqual(corrupt_row["state"], "QUEUED")
            self.assertNotIn("resume_from", json.loads(corrupt_row["context"]))

            self.assertFalse(wrong_ckpt.exists())
            self.assertTrue((p / "wrong.json.quarantined").exists())
            mismatch_row = db.execute("SELECT * FROM dispatch17 WHERE task_id='take-mismatch'").fetchone()
            self.assertEqual(mismatch_row["state"], "FAILED")
            self.assertNotIn("resume_from", json.loads(mismatch_row["context"]))

    def test_take_reaps_expired_unopted_and_unfenced_rows_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            db = _make_db()

            # Unopted row (no checkpoint_path, no recovery dict)
            _insert_row(
                db, task_id="take-unopted", state="RUNNING",
                context={"goal": "plain task"}, attempts=1, retry_limit=3, run_token="tok-u1", expires=1.0,
            )

            # Opted-in with checkpoint_path, but explicitly unfenced -> fail closed, checkpoint untouched
            ckpt = p / "unfenced.json"
            ctx_unfenced = {
                "goal": "unfenced task",
                "checkpoint_path": str(ckpt),
                "recovery": {"input_version": "v1", "idempotent": False, "fenced": False, "failure_kind": "disconnect"},
            }
            rc.seal_checkpoint(ckpt, task_id="take-unfenced", input_version="v1", context_obj=ctx_unfenced, step=1, state_obj={"s": 1})
            _insert_row(
                db, task_id="take-unfenced", state="DISPATCHED",
                context=ctx_unfenced, attempts=1, retry_limit=3, run_token="tok-uf1", expires=1.0,
            )

            self._run_take(db)

            for tid in ("take-unopted", "take-unfenced"):
                row = db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone()
                self.assertEqual(row["state"], "FAILED")
                self.assertEqual(row["reason"], "dispatch outcome unknown after timeout")
                self.assertNotIn("resume_from", json.loads(row["context"]))
            self.assertTrue(ckpt.exists())

    def test_take_reaps_expired_opted_in_at_retry_limit_fails_without_requeue(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            db = _make_db()

            ckpt = p / "limit.json"
            ctx_limit = {
                "goal": "at retry limit",
                "checkpoint_path": str(ckpt),
                "recovery": {"input_version": "v1", "idempotent": True, "fenced": True, "fence_source": "lease_expiry_verified", "failure_kind": "crash"},
            }
            rc.seal_checkpoint(ckpt, task_id="take-limit", input_version="v1", context_obj=ctx_limit, step=5, state_obj={"done": False})
            _insert_row(
                db, task_id="take-limit", state="RUNNING",
                context=ctx_limit, attempts=4, retry_limit=3, run_token="tok-l1", expires=1.0,
            )

            # Also verify retry_limit=0 with attempts=1 (0 retries left) fails without requeue
            ctx_zero = {
                "goal": "zero retry limit",
                "recovery": {"input_version": "v1", "idempotent": True, "fenced": True, "fence_source": "lease_expiry_verified", "failure_kind": "crash"},
            }
            _insert_row(
                db, task_id="take-zero", state="RUNNING",
                context=ctx_zero, attempts=1, retry_limit=0, run_token="tok-z1", expires=1.0,
            )

            self._run_take(db)

            limit_row = db.execute("SELECT * FROM dispatch17 WHERE task_id='take-limit'").fetchone()
            self.assertEqual(limit_row["state"], "FAILED")
            self.assertEqual(limit_row["reason"], "retry_limit_exhausted")
            self.assertNotIn("resume_from", json.loads(limit_row["context"]))

            zero_row = db.execute("SELECT * FROM dispatch17 WHERE task_id='take-zero'").fetchone()
            self.assertEqual(zero_row["state"], "FAILED")
            self.assertEqual(zero_row["reason"], "retry_limit_exhausted")


if __name__ == "__main__":
    unittest.main()
