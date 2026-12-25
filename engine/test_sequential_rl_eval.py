"""Unit tests for E007 sequential RL evaluation & hybrid fast-path audit."""
import unittest

import hybrid_fastpath_audit
import sequential_rl_eval as srl


class TestSequentialRLEval(unittest.TestCase):
    def test_hybrid_audit_runs_and_reports_rates(self):
        res = hybrid_fastpath_audit.run_audit()
        self.assertEqual(res["overall"]["n"], len(hybrid_fastpath_audit.BALANCED_CASES))
        self.assertGreaterEqual(res["overall"]["exact_accuracy"], 0.0)
        self.assertLessEqual(res["overall"]["exact_accuracy"], 1.0)
        self.assertIn("false_confident_runtime_rate", res["adversarial"])
        self.assertEqual(res["routine"]["exact_accuracy"], 1.0)

    def test_short_benchmark_deterministic(self):
        r1, _ = srl.run_benchmark(train_episodes=80, eval_episodes=20, seeds=(7, 13))
        r2, _ = srl.run_benchmark(train_episodes=80, eval_episodes=20, seeds=(7, 13))
        self.assertEqual(r1["results"], r2["results"])
        self.assertGreater(
            r1["results"]["heuristic_orchestrator"]["success_rate"]["mean"],
            r1["results"]["random_masked"]["success_rate"]["mean"],
        )

    def test_policies_never_claim_false_success(self):
        h = srl.HeuristicOrchestrator()
        res = srl.evaluate_policy(h, split="held_out", seed=42, episodes=50)
        self.assertEqual(res["false_success_rate"], 0.0)


if __name__ == "__main__":
    unittest.main()
