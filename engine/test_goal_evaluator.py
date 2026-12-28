"""Unit tests for general-purpose Goal Achievement Evaluation."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import goal_evaluator as ge


def _mock_runner(responses):
    calls = []
    idx = {"i": 0}

    def runner(provider, prompt, root, timeout_s):
        calls.append({"provider": provider, "prompt_preview": prompt[:120]})
        if idx["i"] >= len(responses):
            return 1, "", "no_more_mock_responses"
        resp = responses[idx["i"]]
        idx["i"] += 1
        return resp

    return runner, calls


class TestGoalEvaluator(unittest.TestCase):
    def test_exit_code_zero_plan_only_output_is_not_completed(self):
        obj = {"id": "t-research", "prompt": "Produce a comparative analysis of two algorithms with experimental evidence."}
        plan_output = "I created an analysis plan at /tmp/plan.md outlining next steps. No experiments have been run yet."
        runner, _ = _mock_runner([
            (0, json.dumps({
                "stage": "PLANNING",
                "criteria_results": [
                    {"id": "c1", "met": False, "evidence": "", "gap": "Only a plan was returned; no analysis delivered."},
                    {"id": "c2", "met": False, "evidence": "", "gap": "No experimental evidence present."},
                ],
                "unresolved_requirements": ["Comparative analysis body", "Experimental evidence"],
                "confidence": 0.92,
                "recommended_action": "continue",
                "action_rationale": "Execute the plan and return the actual analysis.",
            }), "")
        ])
        ev = ge.evaluate_goal(
            obj,
            plan_output,
            exit_code=0,
            eval_runner=runner,
            evaluator_provider="codex",
            executor_provider="agy",
        )
        self.assertEqual(ev["stage"], "PLANNING")
        self.assertFalse(ev["goal_met"])
        self.assertFalse(ev["verified"])
        self.assertEqual(ev["recommended_action"], "continue")

    def test_invariant_downgrades_false_verified_claim_with_unmet_criteria(self):
        obj = {"id": "t-data", "prompt": "Compute summary stats and plot correlation."}
        # Model dishonestly says VERIFIED_OUTCOME despite c2 being False and unresolved non-empty.
        runner, _ = _mock_runner([
            (0, json.dumps({
                "stage": "VERIFIED_OUTCOME",
                "criteria_results": [
                    {"id": "c1", "met": True, "evidence": "Mean and median computed.", "gap": ""},
                    {"id": "c2", "met": False, "evidence": "", "gap": "Correlation missing."},
                ],
                "unresolved_requirements": ["Correlation analysis missing"],
                "confidence": 0.95,
                "recommended_action": "accept",
                "action_rationale": "Looks mostly done.",
            }), "")
        ])
        ev = ge.evaluate_goal(
            obj,
            "Mean=3.1, Median=3.0",
            exit_code=0,
            eval_runner=runner,
            evaluator_provider="codex",
            executor_provider="agy",
        )
        self.assertEqual(ev["stage"], "PARTIAL_PROGRESS")
        self.assertFalse(ev["goal_met"])
        self.assertFalse(ev["verified"])
        self.assertIn("downgraded_unmet_or_unresolved_requirements", ev["invariant_notes"])

    def test_same_provider_cannot_self_verify_without_deterministic_check(self):
        obj = {"id": "t-code", "prompt": "Fix parsing bug and prove it with tests."}
        runner, _ = _mock_runner([
            (0, json.dumps({
                "stage": "VERIFIED_OUTCOME",
                "criteria_results": [
                    {"id": "c1", "met": True, "evidence": "Patch applied.", "gap": ""},
                    {"id": "c2", "met": True, "evidence": "Looks right.", "gap": ""},
                ],
                "unresolved_requirements": [],
                "confidence": 0.9,
                "recommended_action": "accept",
                "action_rationale": "Self-checked.",
            }), "")
        ])
        ev = ge.evaluate_goal(
            obj,
            "Updated parser.py.",
            exit_code=0,
            eval_runner=runner,
            evaluator_provider="agy",
            executor_provider="agy",  # same provider!
        )
        self.assertEqual(ev["stage"], "COMPLETED_DELIVERABLE")
        self.assertFalse(ev["verified"])
        self.assertIn("downgraded_lacks_objective_verification", ev["invariant_notes"])

    def test_cross_provider_high_confidence_is_reviewed_not_objectively_verified(self):
        obj = {"id": "t-diag", "prompt": "Diagnose high latency root cause with evidence."}
        runner, _ = _mock_runner([
            (0, json.dumps({
                "stage": "VERIFIED_OUTCOME",
                "criteria_results": [
                    {"id": "c1", "met": True, "evidence": "Identified lock contention in queue.py:42.", "gap": ""},
                    {"id": "c2", "met": True, "evidence": "Confirmed by 3s p99 trace excerpt.", "gap": ""},
                ],
                "unresolved_requirements": [],
                "confidence": 0.88,
                "recommended_action": "accept",
                "action_rationale": "Concrete evidence supports conclusion.",
            }), "")
        ])
        ev = ge.evaluate_goal(
            obj,
            "Root cause: lock contention at queue.py:42 causing p99=3.1s.",
            exit_code=0,
            eval_runner=runner,
            evaluator_provider="codex",
            executor_provider="agy",
        )
        self.assertEqual(ev["stage"], "INDEPENDENTLY_REVIEWED")
        self.assertTrue(ev["goal_met"])
        self.assertTrue(ev["independently_reviewed"])
        self.assertFalse(ev["verified"])
        self.assertTrue(ev["cross_provider_review"])
        self.assertIn("downgraded_reviewed_not_objectively_verified", ev["invariant_notes"])

    def test_deterministic_verification_pass_achieves_verified_outcome(self):
        obj = {"id": "t-code-ok", "prompt": "Fix off-by-one bug and pass unit test."}
        ev = ge.evaluate_goal(
            obj,
            "Fixed <= to < in parser.py.",
            exit_code=0,
            verification_exit_code=0,
            verification_output="OK (4 tests)",
        )
        self.assertEqual(ev["stage"], "VERIFIED_OUTCOME")
        self.assertTrue(ev["goal_met"])
        self.assertTrue(ev["verified"])

    def test_failed_deterministic_verification_overrides_model_claim(self):
        obj = {"id": "t-code-2", "prompt": "Fix off-by-one bug."}
        runner, _ = _mock_runner([
            (0, json.dumps({
                "stage": "VERIFIED_OUTCOME",
                "criteria_results": [
                    {"id": "c1", "met": True, "evidence": "Looks fixed.", "gap": ""},
                    {"id": "c2", "met": True, "evidence": "Clean code.", "gap": ""},
                ],
                "unresolved_requirements": [],
                "confidence": 0.9,
                "recommended_action": "accept",
                "action_rationale": "Accept.",
            }), "")
        ])
        ev = ge.evaluate_goal(
            obj,
            "Changed <= to <",
            exit_code=0,
            verification_exit_code=1,
            verification_output="AssertionError: expected 5 got 4",
            eval_runner=runner,
            evaluator_provider="codex",
            executor_provider="agy",
        )
        self.assertEqual(ev["stage"], "PARTIAL_PROGRESS")
        self.assertFalse(ev["goal_met"])
        self.assertIn("downgraded_due_to_failed_deterministic_verification", ev["invariant_notes"])

    def test_progress_tracker_stops_infinite_retry_on_stagnation(self):
        tracker = ge.ProgressTracker(max_attempts=5, max_budget_s=600, max_no_progress_streak=2)
        stagnant = {
            "stage": "PARTIAL_PROGRESS",
            "criteria_results": [{"id": "c1", "met": True}, {"id": "c2", "met": False}],
            "unresolved_requirements": ["Missing evidence"],
            "recommended_action": "continue",
        }
        tracker.record(stagnant, duration_s=10)
        act1, reason1 = tracker.decide_next_action(stagnant)
        self.assertEqual(act1, "continue")

        tracker.record(stagnant, duration_s=10)
        act2, reason2 = tracker.decide_next_action(stagnant)
        self.assertEqual(act2, "replan")  # single stagnation shifts strategy

        tracker.record(stagnant, duration_s=10)
        act3, reason3 = tracker.decide_next_action(stagnant)
        self.assertEqual(act3, "escalate_blocked")  # streak >= 2 stops infinite looping

    def test_cost_aware_review_skips_low_complexity_deterministic_pass(self):
        want, reason = ge.should_invoke_independent_review(
            {"complexity": 1, "risk": "low"},
            deterministic_verified=True,
            has_artifacts=True,
            uncertainty="low",
        )
        self.assertFalse(want)
        self.assertEqual(reason, "deterministic_verification_sufficient")


if __name__ == "__main__":
    unittest.main()
