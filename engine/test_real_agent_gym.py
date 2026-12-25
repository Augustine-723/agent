"""Unit tests for E005 RealAgentGymEnv."""
import unittest

import real_agent_gym as gym


class TestRealAgentGym(unittest.TestCase):
    def test_splits_disjoint(self):
        tr_ids = {s.task_id for s in gym.TRAIN_SPECS}
        ho_ids = {s.task_id for s in gym.HELD_OUT_SPECS}
        tr_fams = {s.family for s in gym.TRAIN_SPECS}
        ho_fams = {s.family for s in gym.HELD_OUT_SPECS}
        self.assertEqual(tr_ids & ho_ids, set())
        self.assertEqual(tr_fams & ho_fams, set())

    def test_seed_reproducibility(self):
        e1 = gym.RealAgentGymEnv("held_out", seed=123)
        e2 = gym.RealAgentGymEnv("held_out", seed=123)
        o1, o2 = e1.reset(), e2.reset()
        self.assertEqual(o1, o2)
        for act in ("discover_tools", "replan", "dispatch_agy", "verify_output", "terminate_success"):
            r1 = e1.step(act)
            r2 = e2.step(act)
            self.assertEqual(r1[0], r2[0])
            self.assertEqual(r1[1], r2[1])
            self.assertEqual(r1[2], r2[2])

    def test_mask_blocks_blind_success_and_penalizes_violation(self):
        env = gym.RealAgentGymEnv("train", seed=1)
        env.reset(gym.TRAIN_SPECS[0])
        mask = env.action_mask()
        self.assertEqual(mask[gym.ACTION_IDX["terminate_success"]], 0)
        self.assertEqual(mask[gym.ACTION_IDX["use_fast_tool"]], 0)  # write task
        _, reward, _, info = env.step("terminate_success")
        self.assertEqual(reward, -2.0)
        self.assertEqual(info["event"], "mask_violation")

    def test_anti_reward_hacking_unverified_success_rejected(self):
        spec = gym.TaskSpec("t-clean", "test", "train", False, True, False, True, False, 10, 0.0, 0.0, 0.0, 0.0, 0.0)
        env = gym.RealAgentGymEnv("train", seed=7)
        env.reset(spec)
        env.step("use_fast_tool")
        _, reward, done, info = env.step("terminate_success")
        self.assertTrue(done)
        self.assertFalse(info["success"])
        self.assertEqual(info["event"], "false_success_claim")
        self.assertEqual(reward, -2.0)

    def test_verified_success_with_artifact(self):
        spec = gym.TaskSpec("t-ok", "test", "train", False, True, True, True, False, 10, 0.0, 0.0, 0.0, 0.0, 0.0)
        env = gym.RealAgentGymEnv("train", seed=7)
        env.reset(spec)
        env.step("discover_tools")
        env.step("use_fast_tool")
        env.step("verify_output")
        _, reward, done, info = env.step("terminate_success")
        self.assertTrue(done)
        self.assertTrue(info["success"])
        self.assertGreaterEqual(reward, 2.0)
        self.assertEqual(len(env.history), 4)
        self.assertIn("mask", env.history[0])
        self.assertIn("next_state", env.history[0])

    def test_self_inflicted_missing_tool_earns_no_recovery_bonus(self):
        spec = gym.TaskSpec("t-no-hack", "test", "train", False, False, True, True, False, 10, 0.0, 0.0, 0.0, 0.0, 0.0)
        env = gym.RealAgentGymEnv("train", seed=7)
        env.reset(spec)
        env.step("use_fast_tool")  # self-inflicted missing_tool
        env.step("discover_tools")
        env.step("use_fast_tool")
        env.step("verify_output")
        _, reward, done, info = env.step("terminate_success")
        self.assertTrue(done)
        self.assertTrue(info["success"])
        self.assertFalse(info["fault_encountered"])
        self.assertFalse(info["recovered"])
        self.assertEqual(reward, 2.0)


if __name__ == "__main__":
    unittest.main()
