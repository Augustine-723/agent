"""Isolated unit tests for RI-004 dispatch17.recover_task() wiring."""
import json
import pathlib
import sqlite3
import tempfile
import unittest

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
            row_exhausted = _insert_row(db, task_id="task-exhausted", context=ctx, attempts=3, retry_limit=3)
            out_exhausted = dispatch17.recover_task(db, row_exhausted, failure_kind="crash", checkpoint_path=ckpt)
            self.assertEqual(out_exhausted["strategy"], "explicit_block")
            self.assertEqual(out_exhausted["reason"], "retry_limit_exhausted")
            self.assertEqual(out_exhausted["state"], "FAILED")
            self.assertFalse(out_exhausted["requeued"])
            self.assertEqual(db.execute("SELECT state FROM dispatch17 WHERE task_id='task-exhausted'").fetchone()["state"], "FAILED")

            # retry_limit=0 with attempts=0 must NOT coerce 0 to 1
            row_zero = _insert_row(db, task_id="task-zero-limit", context=ctx, attempts=0, retry_limit=0)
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


if __name__ == "__main__":
    unittest.main()
