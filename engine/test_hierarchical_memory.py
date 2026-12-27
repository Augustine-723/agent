"""Unit tests for M5 research prototype: engine/hierarchical_memory.py."""
import json
import sqlite3
import time
import unittest

import experience_memory_bridge as emb
import hierarchical_memory as hm


class TestHierarchicalMemory(unittest.TestCase):
    def setUp(self):
        self.now = int(time.time())
        self.db = sqlite3.connect(":memory:")
        emb.init_schema(self.db)

    def tearDown(self):
        self.db.close()

    def _insert(self, proj, tid, state, reward, text, prov, created_at=None, sup=0):
        self.db.execute(
            """INSERT INTO episodic_lessons
               (project_id, source_task_id, agent_id, execution_policy, outcome_state, reward,
                lesson_text, provenance_json, superseded, created_at)
               VALUES (?, ?, 'agy', 'RESEARCH', ?, ?, ?, ?, ?, ?)""",
            (proj, tid, state, reward, text, json.dumps(prov), sup, int(created_at or self.now)),
        )

    def test_spoofed_self_reported_verification_rejected(self):
        self._insert(
            "p1", "spoof-1", "COMPLETED", 1.25, "I claim tests passed",
            {"verifier_id": "pytest", "test_exit_code": 0, "self_reported": True},
        )
        self._insert(
            "p1", "spoof-2", "COMPLETED", 1.25, "Untrusted verifier",
            {"verifier_id": "agent_self_report", "test_exit_code": 0},
        )
        ctx, meta = hm.build_hierarchical_planning_context(self.db, "p1", now_ts=self.now)
        self.assertEqual(ctx, "")
        self.assertEqual(meta["injected_verified"], 0)
        self.assertTrue(meta["cold_start_verified_zero"])

    def test_trusted_verified_and_owner_confirmed_admitted_while_failure_is_warning_only(self):
        self._insert(
            "p1", "v-owner", "OWNER_CONFIRMED_USER_VISIBLE_RECOVERY", 1.0,
            "RDP/SSH recovered after portal restart (owner confirmed).",
            {"source": "owner", "confirmed_at": "2026-12-26", "evidence": "login ok"},
        )
        self._insert(
            "p1", "v-sha", "COMPLETED", 1.25,
            "Artifact manifest hash bound before delivery.",
            {"verifier_id": "artifact_sha256_gate", "artifact_sha256": "a" * 64},
        )
        self._insert(
            "p1", "stub-1", "COMPLETED", 0.0,
            "[single] obj-1 ended COMPLETED (agent=agy, dur=0.1s).",
            {"objective_id": "obj-1", "failover": None, "org": {"mode": "single"}},
        )
        self._insert(
            "p1", "fail-1", "BLOCKED_TOOL_ACCESS", -0.5,
            "[single] obj-blk ended BLOCKED_TOOL_ACCESS (agent=codex, dur=0.1s, failover=codex->agy).",
            {"objective_id": "obj-blk", "failover": "codex->agy", "org": {"mode": "single"}},
        )
        self._insert(
            "p2", "other-proj", "COMPLETED", 1.25, "BETA SECRET",
            {"verifier_id": "unittest", "test_exit_code": 0},
        )
        ctx, meta = hm.build_hierarchical_planning_context(self.db, "p1", now_ts=self.now)
        self.assertIn("Objectively verified lessons", ctx)
        self.assertIn("RDP/SSH recovered", ctx)
        self.assertIn("Artifact manifest hash bound", ctx)
        self.assertIn("Known pitfalls / failure warnings", ctx)
        self.assertIn("BLOCKED_TOOL_ACCESS", ctx)
        self.assertNotIn("obj-1 ended COMPLETED", ctx)
        self.assertNotIn("BETA SECRET", ctx)
        self.assertEqual(meta["injected_verified"], 2)
        self.assertEqual(meta["injected_warnings"], 1)
        self.assertEqual(meta["quarantined_stubs_or_uncertain"], 1)

    def test_stale_verified_excluded_without_deleting_row(self):
        self._insert(
            "p1", "old-1", "COMPLETED", 1.0, "Old verified pattern",
            {"verifier_id": "unittest", "test_exit_code": 0},
            created_at=self.now - 30 * 86400,
        )
        ctx, meta = hm.build_hierarchical_planning_context(self.db, "p1", now_ts=self.now)
        self.assertEqual(ctx, "")
        self.assertEqual(meta["counts_by_tier"].get("superseded"), 1)
        # Row preserved in DB
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM episodic_lessons").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
