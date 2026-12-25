"""Unit tests for AgentGymV2 splits, POMDP mode, and E008-E015 components."""
import unittest

import real_agent_gym_v2 as g2


class TestAgentGymV2(unittest.TestCase):
    def _sig(self, s):
        return (s.needs_write, s.needs_artifact, s.needs_discovery, s.fast_tool_capable, s.requires_host_b)

    def test_splits_structurally_disjoint(self):
        tr = {self._sig(s) for s in g2.TRAIN_SPECS_V2}
        va = {self._sig(s) for s in g2.VAL_SPECS_V2}
        ft = {self._sig(s) for s in g2.FINAL_TEST_SPECS_V2}
        self.assertEqual(tr & va, set())
        self.assertEqual(tr & ft, set())
        self.assertEqual(va & ft, set())

    def test_partial_obs_masks_live_availability(self):
        env = g2.AgentGymV2("train", seed=7, partial_obs=True)
        obs = env.reset()
        self.assertEqual(obs["agy_quota_ok"], -1)
        self.assertEqual(obs["codex_ok"], -1)
        self.assertEqual(obs["consecutive_failures"], 0)
        self.assertIn("last_failed", obs)

    def test_domain_randomization_deterministic_per_seed(self):
        e1 = g2.AgentGymV2("final_test", seed=99, domain_randomize=True)
        e2 = g2.AgentGymV2("final_test", seed=99, domain_randomize=True)
        self.assertEqual(e1.reset(), e2.reset())
        self.assertEqual(e1._ep_probs, e2._ep_probs)


if __name__ == "__main__":
    unittest.main()
