"""Tests for P3 experience_ledger and P4/P5 agent_gym_eval."""
import pathlib
import tempfile
import unittest

import agent_gym_eval
import experience_ledger
import research17 as store
import runtime19
import studio


class ExperienceAndGymTests(unittest.TestCase):
    def test_extract_transitions_from_real_dispatch17(self):
        with tempfile.TemporaryDirectory() as tmp:
            studio.ROOT = pathlib.Path(tmp)
            studio.init()
            tid = runtime19.submit(
                None, "Check system health", request_id="exp-1",
                system_inspection=True, allow_readonly_tools=True, conversation_id="conv-exp-1",
            )
            with store.transaction() as db:
                db.execute(
                    "UPDATE dispatch17 SET state='COMPLETED', agent_id='agy', exit_code=0, attempts=1, result=? WHERE task_id=?",
                    ('{"finding": "ok", "artifacts": [{"path": "report.md"}]}', tid),
                )
                txs = experience_ledger.extract_transitions(db)
            self.assertEqual(len(txs), 1)
            self.assertEqual(txs[0]["task_id"], tid)
            self.assertEqual(txs[0]["reward"], 1.25)
            self.assertTrue(txs[0]["state"]["allow_readonly_tools"])

    def test_reward_penalties(self):
        self.assertEqual(experience_ledger.compute_reward("FAILED", 1, 2), -1.0)
        self.assertEqual(experience_ledger.compute_reward("CANCELLED", None, 1), 0.0)
        self.assertEqual(experience_ledger.compute_reward("COMPLETED", 0, 1, policy_violation=True), -2.0)

    def test_agent_gym_benchmark_reproducible(self):
        r1 = agent_gym_eval.run_benchmark(seed=42)
        r2 = agent_gym_eval.run_benchmark(seed=42)
        self.assertEqual(r1, r2)
        self.assertGreaterEqual(r1["semantic_router_acc"], r1["baseline_regex_acc"])
        print("AGENT_GYM_BENCH:", r1)


if __name__ == "__main__":
    unittest.main()
