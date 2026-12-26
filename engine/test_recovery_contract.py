"""Unit tests for RI-004 general-purpose identity-bound recovery contract."""
import pathlib
import tempfile
import unittest

import recovery_contract as rc


class TestRecoveryContract(unittest.TestCase):
    def test_identity_bound_checkpoint_rejects_cross_task_stale_input_and_context_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            art = p / "part.txt"
            art.write_text("partial-output", encoding="utf-8")
            ckpt = p / "ckpt.json"
            ctx = {"policy": "EXECUTION", "model": "agy"}
            rc.seal_checkpoint(ckpt, task_id="t-1", input_version="v1", context_obj=ctx, step=4, state_obj={"k": 1}, artifact_path=art)

            ok, reason, payload = rc.verify_checkpoint(ckpt, expected_task_id="t-1", expected_input_version="v1", expected_context_obj=ctx)
            self.assertTrue(ok)
            self.assertEqual(reason, "verified")
            self.assertEqual(payload["last_step"], 4)

            # Valid SHA-256 seal alone MUST NOT pass cross-task / stale-input / context-drift checks
            self.assertEqual(rc.verify_checkpoint(ckpt, expected_task_id="t-OTHER", expected_input_version="v1", expected_context_obj=ctx)[:2], (False, "task_id_mismatch"))
            self.assertEqual(rc.verify_checkpoint(ckpt, expected_task_id="t-1", expected_input_version="v2", expected_context_obj=ctx)[:2], (False, "input_version_mismatch"))
            self.assertEqual(rc.verify_checkpoint(ckpt, expected_task_id="t-1", expected_input_version="v1", expected_context_obj={"policy": "RESEARCH"})[:2], (False, "context_fp_mismatch"))

            # Tampered partial artifact MUST reject and quarantine
            art.write_text("TAMPERED", encoding="utf-8")
            ok_t, reason_t, _ = rc.verify_checkpoint(ckpt, expected_task_id="t-1", expected_input_version="v1", expected_context_obj=ctx, quarantine=True)
            self.assertFalse(ok_t)
            self.assertEqual(reason_t, "artifact_hash_mismatch")
            self.assertFalse(ckpt.exists())
            self.assertTrue((p / "ckpt.json.quarantined").exists())

    def test_capability_aware_recovery_strategies(self):
        self.assertEqual(rc.choose_recovery_strategy(failure_kind="crash", attempts=1, retry_limit=3, checkpoint_verified=True)["strategy"], "resume_checkpoint")
        self.assertEqual(rc.choose_recovery_strategy(failure_kind="crash", attempts=1, retry_limit=3, checkpoint_verified=False, idempotent=True)["strategy"], "safe_retry")
        self.assertEqual(rc.choose_recovery_strategy(failure_kind="tool_blocked", attempts=1, retry_limit=3)["strategy"], "replan")
        self.assertEqual(rc.choose_recovery_strategy(failure_kind="disconnect", attempts=1, retry_limit=3, host_available=False, alt_host_ready=True, fenced=True)["strategy"], "reassign_host")
        # Unfenced non-idempotent disconnect MUST block (no duplicate external side effects!)
        self.assertEqual(rc.choose_recovery_strategy(failure_kind="disconnect", attempts=1, retry_limit=3, idempotent=False, fenced=False)["strategy"], "explicit_block")
        self.assertEqual(rc.choose_recovery_strategy(failure_kind="crash", attempts=4, retry_limit=3, checkpoint_verified=True)["strategy"], "explicit_block")


if __name__ == "__main__":
    unittest.main()
