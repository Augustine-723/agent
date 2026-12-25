"""Unit & real-SQLite integration tests verifying all 7 review fixes in engine/adaptive_swarm.py."""
import hashlib
import pathlib
import sqlite3
import tempfile
import unittest

import adaptive_swarm as sw
import experience_memory_bridge as emb


class TestAdaptiveSwarmHardened(unittest.TestCase):
    def test_adr_s01_never_exceeds_available_providers_and_handles_exhaustion(self):
        # Single provider MUST NOT return 2 agents even when disputed
        r1 = sw.choose_organization(disputed=True, available_providers=1)
        self.assertEqual(r1["mode"], "single")
        self.assertEqual(r1["target_agents"], 1)
        # Provider exhaustion MUST NOT falsely claim deterministic sufficiency
        r0 = sw.choose_organization(deterministic_capable=False, available_providers=0)
        self.assertEqual(r0["mode"], "waiting_for_providers")
        self.assertEqual(r0["target_agents"], 0)
        # Deterministic task still uses 0 agents even if providers=0
        rd = sw.choose_organization(deterministic_capable=True, risk="low", available_providers=0)
        self.assertEqual(rd["mode"], "deterministic")

    def test_adr_s02_sqlite_leases_survive_restart_and_recover_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = pathlib.Path(tmp) / "leases.sqlite"
            m1 = sw.SQLiteAgentLeaseStore(db, max_concurrent=2, max_depth=1, stale_after_s=30.0)
            a1 = m1.spawn(role="planner", provider="agy", now=100.0)
            a2 = m1.spawn(role="reviewer", provider="codex", parent_id=a1.agent_id, now=100.0)
            with self.assertRaises(PermissionError):
                m1.spawn(role="nested", provider="agy", parent_id=a2.agent_id, now=100.0)
            with self.assertRaises(RuntimeError):
                m1.spawn(role="overflow", provider="agy", now=100.0)
            # Simulate process restart with new store instance
            m2 = sw.SQLiteAgentLeaseStore(db, max_concurrent=2, max_depth=1, stale_after_s=30.0)
            self.assertEqual(m2.active_count(), 2)
            self.assertEqual(m2.recover_stale(now=200.0), 2)
            self.assertEqual(m2.active_count(), 0)

    def test_adr_s03_requires_real_receipt_not_bare_boolean(self):
        # Model agreement without receipt -> NOT verified
        r_no = sw.synthesize_collective_findings([
            {"provider": "codex", "conclusion": "ok"},
            {"provider": "agy", "conclusion": "ok"},
        ])
        self.assertTrue(r_no["models_agreed"])
        self.assertFalse(r_no["verified"])

        # Sandbox block hidden behind exit_code=0 -> NOT verified
        r_blk = sw.synthesize_collective_findings(
            [{"provider": "codex", "conclusion": "ok"}],
            verification_receipt={"exit_code": 0, "stdout": "sandbox blocked repository command"},
        )
        self.assertFalse(r_blk["verified"])

        # Real file SHA-256 verification -> VERIFIED
        with tempfile.TemporaryDirectory() as tmp:
            fp = pathlib.Path(tmp) / "out.md"
            data = b"verified report"
            fp.write_bytes(data)
            sha = hashlib.sha256(data).hexdigest()
            r_ok = sw.synthesize_collective_findings(
                [{"provider": "agy", "conclusion": "ok"}],
                verification_receipt={"exit_code": 0, "artifact_path": str(fp), "expected_sha256": sha, "kind": "sha256"},
            )
            self.assertTrue(r_ok["verified"])
            self.assertEqual(r_ok["epistemic_state"], "verified_finding")

    def test_adr_s04_promote_verified_lesson_integrates_with_memory_bridge(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        ok_bad, reason = sw.promote_verified_lesson(
            db, project_id="p1", source_task_id="t1", agent_id="agy", execution_policy="RESEARCH",
            summary="unverified claim", verification_receipt={"exit_code": 1},
        )
        self.assertFalse(ok_bad)
        self.assertEqual(reason, "verification_required_before_promotion")
        ok_good, _ = sw.promote_verified_lesson(
            db, project_id="p1", source_task_id="t2", agent_id="agy", execution_policy="RESEARCH",
            summary="Use agy when codex sandbox blocks reads.", verification_receipt={"exit_code": 0, "stdout": "OK"},
        )
        self.assertTrue(ok_good)
        self.assertIn("Use agy", emb.build_planning_context(db, "p1"))
        self.assertEqual(emb.build_planning_context(db, "p2"), "")  # strict isolation

    def test_adr_s05_plan_execution_integrates_host_and_discovery(self):
        hosts = {"host_a": {"transport": "local", "python": "/usr/bin/python3", "worker": "/w.py", "gpu": {"enabled": True}}}
        disc = {"providers": {"agy": {"installed": True}, "codex": {"installed": True}}}
        plan = sw.plan_execution(
            hosts=hosts, discovery_payload=disc, needs_gpu=True, risk="medium",
            probe_fn=lambda h: {"reachable": True, "worker_ready": True, "gpu": {"gpu_util_pct": 5.0, "mem_used_mb": 500.0, "mem_total_mb": 8192.0}},
        )
        self.assertEqual(plan["selected_host"], "host_a")
        self.assertEqual(plan["organization"]["mode"], "peer_review")

    def test_adr_s06_canonical_path_blocks_traversal_and_protected_roots(self):
        self.assertFalse(sw.can_self_modify("/home/augustine/DuoAI-semantic-core/engine/../engine/execution_policy.py")[0])
        self.assertFalse(sw.can_self_modify("/home/augustine/.duo-research/studio.sqlite")[0])
        self.assertFalse(sw.can_self_modify("/home/augustine/DuoAI-maturity-bench/engine/Duo.py")[0])
        self.assertFalse(sw.can_self_modify("/home/augustine/other/file.py", allowed_root="/home/augustine/DuoAI-semantic-core")[0])
        self.assertTrue(sw.can_self_modify("/home/augustine/DuoAI-semantic-core/engine/adaptive_swarm.py", allowed_root="/home/augustine/DuoAI-semantic-core")[0])


if __name__ == "__main__":
    unittest.main()
