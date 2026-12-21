"""Phase 4 acceptance tests: paired-CI stats gate, real tmux restart recovery, and quota routing."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

ENGINE = Path(__file__).resolve().parent
sys.path.insert(0, str(ENGINE))

import dual_host15
import duo_research_mcp
import orchestrator16 as orch
import studio


class OrcaPhase4AcceptanceTests(unittest.TestCase):
    def test_paired_ci_scientific_evaluation_blocks_noisy_promotion(self):
        mcp = duo_research_mcp.server()
        eval_fn = mcp._tool_manager._tools["research_evaluate"].fn

        # Small noisy improvement whose CI straddles min_delta must NOT auto-promote!
        noisy_base = [0.050, 0.060, 0.065, 0.070, 0.075]
        noisy_cand = [0.054, 0.056, 0.062, 0.068, 0.076]
        res_noisy = eval_fn(baseline_seeds=noisy_base, candidate_seeds=noisy_cand, op="<=", min_delta=0.002)
        self.assertEqual(res_noisy["verdict"], "INSUFFICIENT_EVIDENCE", res_noisy)

        # Clear regression (like Iter 3 lam=5.0 mean=0.089795) must REJECT.
        reg_cand = [0.078, 0.086, 0.090, 0.095, 0.100]
        res_reg = eval_fn(baseline_seeds=noisy_base, candidate_seeds=reg_cand, op="<=", min_delta=0.005)
        self.assertEqual(res_reg["verdict"], "REJECT", res_reg)

        # Consistent meaningful improvement across all matched seeds must PROMOTE.
        imp_cand = [0.032, 0.041, 0.046, 0.050, 0.056]
        res_imp = eval_fn(baseline_seeds=noisy_base, candidate_seeds=imp_cand, op="<=", min_delta=0.005)
        self.assertEqual(res_imp["verdict"], "PROMOTE", res_imp)

        # Tightly bounded near-zero difference must return NO_MEANINGFUL_CHANGE.
        null_cand = [b - 0.0002 for b in noisy_base]
        res_null = eval_fn(baseline_seeds=noisy_base, candidate_seeds=null_cand, op="<=", min_delta=0.01)
        self.assertEqual(res_null["verdict"], "NO_MEANINGFUL_CHANGE", res_null)

    def test_real_tmux_restart_recovery_and_duplicate_submission_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"
            workdir = Path(tmp) / "work"
            workdir.mkdir()
            old_root = studio.ROOT
            try:
                studio.configure_development(str(state), 18795)
                script = workdir / "slow_cpu.py"
                script.write_text(
                    "import json, os, time\n"
                    "from pathlib import Path\n"
                    "time.sleep(1.2)\n"
                    "(Path(os.environ['DUO_RUN_DIR']) / 'summary.json').write_text(json.dumps({'ok': True}))\n",
                    encoding="utf-8",
                )
                (state / "dual_hosts.json").write_text(json.dumps({
                    "schema_version": 1,
                    "hosts": {
                        "local-cpu": {
                            "transport": "local",
                            "python": sys.executable,
                            "worker": str(ENGINE / "dual_worker15.py"),
                            "workdir": str(workdir),
                            "role_tags": ["cpu"],
                            "max_jobs": 1,
                            "gpu": {"enabled": False, "max_concurrent_jobs": 1},
                        }
                    },
                    "profiles": {
                        "slow-cpu": {
                            "role": "cpu",
                            "gpu": False,
                            "topic": "p4-recovery",
                            "timeout_s": 30,
                            "artifacts": ["summary.json"],
                            "summary": "summary.json",
                            "argv_by_host": {"local-cpu": [sys.executable, str(script)]},
                        }
                    },
                }), encoding="utf-8")

                # 1. Dispatch real detached tmux worker.
                d1 = dual_host15.dispatch("p4-rec-001", "slow-cpu")
                orig_token = d1["snapshot"]["lease_token"]
                self.assertTrue(orig_token)

                # 2. Simulate controller crash/disconnect while worker is alive.
                dual_host15.mark_unknown("p4-rec-001", offline=True)

                # 3. Duplicate submission returns SAME run without relaunching.
                d_dup = dual_host15.dispatch("p4-rec-001", "slow-cpu")
                self.assertEqual(d_dup["id"], "p4-rec-001")

                # 4. Reconcile re-attaches original detached worker.
                rec = dual_host15.reconcile("p4-rec-001")
                self.assertIn(rec["action"], ("reattached", "completed"))
                self.assertEqual(rec["lease_token"], orig_token)

                # 5. Wait for completion and verify artifact SHA-256 + unique terminal event.
                for _ in range(30):
                    dual_host15.watch("p4-recovery")
                    cur = next(r for r in dual_host15.rows() if r["id"] == "p4-rec-001")
                    if cur["state"] == "COMPLETE":
                        break
                    time.sleep(0.25)
                self.assertEqual(cur["state"], "COMPLETE")
                summary_path = workdir / "runs" / "p4-rec-001" / "summary.json"
                expected_sha = cur["snapshot"]["artifacts"]["summary.json"]["sha256"]
                self.assertEqual(hashlib.sha256(summary_path.read_bytes()).hexdigest(), expected_sha)
                with studio.db() as c:
                    evt_count = c.execute("SELECT COUNT(*) FROM dual_events15 WHERE run_id='p4-rec-001'").fetchone()[0]
                self.assertEqual(evt_count, 1)
            finally:
                studio.ROOT = old_root

    def test_controlled_quota_routing_fallback_and_exhaustion(self):
        fake_q = {"available": {"o": False, "g": True, "c": True}, "all_exhausted": False, "recommended": "g"}
        with mock.patch.object(orch, "quota_status", return_value=fake_q), mock.patch.object(orch.studio, "paused", return_value=False):
            decision = orch.adaptive_route("simple", manual_disable={"g"})
            self.assertEqual(decision["primary"], "c")
            self.assertEqual(decision["participants"], ["c"])
        all_out = {"available": {"o": False, "g": False, "c": False}, "all_exhausted": True, "recommended": None}
        with mock.patch.object(orch, "quota_status", return_value=all_out), mock.patch.object(orch.studio, "paused", return_value=False):
            decision_pause = orch.adaptive_route("simple")
            self.assertIsNone(decision_pause["primary"])
            self.assertTrue(decision_pause["quota_all_exhausted"])
            self.assertTrue(decision_pause["allow_local_compute"])
            self.assertEqual(decision_pause["strategy"], "local_only")


if __name__ == "__main__":
    unittest.main()
