"""Unit tests verifying ADR-S01 through ADR-S06 in engine/adaptive_swarm.py."""
import unittest

import adaptive_swarm as sw


class TestAdaptiveSwarm(unittest.TestCase):
    def test_adr_s01_simplest_sufficient_organization(self):
        self.assertEqual(sw.choose_organization(deterministic_capable=True)["mode"], "deterministic")
        self.assertEqual(sw.choose_organization(complexity=1, available_providers=3)["mode"], "single")
        self.assertEqual(sw.choose_organization(risk="medium", available_providers=2)["mode"], "peer_review")
        self.assertEqual(sw.choose_organization(multi_domain=True, available_providers=2)["mode"], "delegation")
        self.assertEqual(sw.choose_organization(disputed=True, available_providers=3)["mode"], "swarm")
        self.assertEqual(sw.choose_organization(disputed=True, available_providers=1)["mode"], "peer_review")

    def test_adr_s02_lifecycle_prevents_recursion_and_enforces_budget(self):
        mgr = sw.AgentLifecycleManager(max_concurrent=2, max_depth=1)
        root = mgr.spawn(role="planner", provider="agy")
        child = mgr.spawn(role="reviewer", provider="codex", parent_id=root.agent_id)
        with self.assertRaises(PermissionError):
            mgr.spawn(role="sub", provider="agy", parent_id=child.agent_id)
        with self.assertRaises(RuntimeError):
            mgr.spawn(role="extra", provider="agy")
        self.assertTrue(mgr.retire(child.agent_id))
        self.assertEqual(mgr.active_count(), 1)
        mgr.retire_all()
        self.assertEqual(mgr.active_count(), 0)

    def test_adr_s02_dynamic_provider_resolution_includes_via_agy(self):
        payload = {
            "providers": {
                "codex": {"installed": True},
                "agy": {"installed": True},
                "claude": {"installed": False, "via_agy": True},
                "offline_p": {"installed": False, "via_agy": False},
            }
        }
        self.assertEqual(sw.resolve_available_providers(payload), ["codex", "agy", "claude"])

    def test_adr_s03_agreement_is_not_verification_and_disagreement_preserved(self):
        agreed = sw.synthesize_collective_findings(
            [{"provider": "codex", "conclusion": "safe"}, {"provider": "agy", "conclusion": "safe"}],
            objective_verified=False,
        )
        self.assertTrue(agreed["models_agreed"])
        self.assertFalse(agreed["verified"])
        self.assertEqual(agreed["epistemic_state"], "reported_claim")

        verified = sw.synthesize_collective_findings(
            [{"provider": "codex", "conclusion": "safe"}],
            objective_verified=True,
            verification_evidence="pytest 25/25 OK",
        )
        self.assertTrue(verified["verified"])
        self.assertEqual(verified["epistemic_state"], "verified_finding")

        split = sw.synthesize_collective_findings([
            {"provider": "codex", "conclusion": "A", "uncertainty": "high"},
            {"provider": "agy", "conclusion": "B", "evidence_ref": "log:42"},
        ])
        self.assertFalse(split["models_agreed"])
        self.assertIsNone(split["consensus_conclusion"])
        self.assertEqual(len(split["disagreements"]), 2)

    def test_adr_s04_memory_provenance_and_isolation(self):
        with self.assertRaises(ValueError):
            sw.tag_memory_record("", layer="L1_episodic", epistemic_state="observation", content="x", source_ref="t1")
        rec = sw.tag_memory_record("proj-1", layer="L3_semantic", epistemic_state="verified_finding", content="fact", source_ref="sha:abc")
        self.assertEqual(rec["layer"], "L3_semantic")

    def test_adr_s06_protects_control_plane(self):
        ok, reason = sw.can_self_modify("engine/execution_policy.py", authorized_by_owner=False)
        self.assertFalse(ok)
        self.assertEqual(reason, "protected_control_plane_requires_owner_approval")
        self.assertTrue(sw.can_self_modify("engine/execution_policy.py", authorized_by_owner=True)[0])
        self.assertTrue(sw.can_self_modify("engine/adaptive_swarm.py", authorized_by_owner=False)[0])


if __name__ == "__main__":
    unittest.main()
