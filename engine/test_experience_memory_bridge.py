"""Integration tests for engine/experience_memory_bridge.py against a real temporary SQLite DB."""
import json
import sqlite3
import unittest

import experience_memory_bridge as emb


class TestExperienceMemoryBridge(unittest.TestCase):
    def _make_db(self):
        con = sqlite3.connect(":memory:")
        con.row_factory = sqlite3.Row
        con.execute(
            """CREATE TABLE dispatch17 (
                task_id TEXT PRIMARY KEY,
                project_id TEXT,
                state TEXT,
                agent_id TEXT,
                exit_code INTEGER,
                attempts INTEGER,
                reason TEXT,
                context TEXT,
                result TEXT
            )"""
        )
        return con

    def test_idempotent_ingest_isolation_redaction_and_correction(self):
        db = self._make_db()
        db.execute(
            "INSERT INTO dispatch17 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("t-a1", "proj-a", "COMPLETED", "agy", 0, 1, "", json.dumps({"execution_policy": "RESEARCH", "allow_readonly_tools": True}), json.dumps({})),
        )
        db.execute(
            "INSERT INTO dispatch17 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("t-b1", "proj-b", "FAILED", "codex", 1, 2, "auth failed token=supersecret123", json.dumps({"execution_policy": "EXECUTION"}), json.dumps({})),
        )

        self.assertEqual(emb.ingest_from_dispatch(db, now=100), 2)
        self.assertEqual(emb.ingest_from_dispatch(db, now=101), 0)  # idempotent

        # Strict project isolation
        la = emb.recall_lessons(db, "proj-a")
        lb = emb.recall_lessons(db, "proj-b")
        self.assertEqual(len(la), 1)
        self.assertEqual(la[0]["source_task_id"], "t-a1")
        self.assertEqual(len(lb), 1)
        self.assertNotIn("supersecret123", lb[0]["lesson_text"])
        self.assertIn("[REDACTED]", lb[0]["lesson_text"])

        # Correction / supersession hides lesson from default recall while preserving provenance
        self.assertTrue(emb.mark_superseded(db, "proj-b", "t-b1", "transient outage resolved"))
        self.assertEqual(emb.recall_lessons(db, "proj-b"), [])
        self.assertEqual(len(emb.recall_lessons(db, "proj-b", include_superseded=True)), 1)
        self.assertEqual(emb.build_planning_context(db, "proj-b"), "")
        ctx_a = emb.build_planning_context(db, "proj-a")
        self.assertIn("Prior verified lessons", ctx_a)
        self.assertIn("agent=agy succeeded", ctx_a)

        with self.assertRaises(ValueError):
            emb.recall_lessons(db, "")


if __name__ == "__main__":
    unittest.main()
