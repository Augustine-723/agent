"""Final RC1 integration gates: deliverable safety, cancellation, and duplicate-claim prevention."""
import pathlib
import tempfile
import unittest

import dispatch17
import runtime19
import studio
import research17 as store


class Rc1FinalGatesTests(unittest.TestCase):
    def test_safe_deliverable_name_rejects_traversal_and_secrets(self):
        self.assertTrue(runtime19._safe_deliverable_name("ubuntu_system_inspection_report.md"))
        self.assertFalse(runtime19._safe_deliverable_name("../secret.md"))
        self.assertFalse(runtime19._safe_deliverable_name(".env"))
        self.assertFalse(runtime19._safe_deliverable_name("api_key.txt"))
        self.assertFalse(runtime19._safe_deliverable_name("credentials.json"))
        self.assertFalse(runtime19._safe_deliverable_name("_internal.log"))

    def test_system_inspection_duplicate_claim_and_cancel(self):
        with tempfile.TemporaryDirectory() as tmp:
            studio.ROOT = pathlib.Path(tmp)
            studio.init()
            tid = runtime19.submit(
                None,
                "Check system health",
                request_id="rc1-gate-dup-1",
                system_inspection=True,
                allow_readonly_tools=True,
            )
            # Duplicate idempotent submission returns same task_id
            tid2 = runtime19.submit(
                None,
                "Check system health",
                request_id="rc1-gate-dup-1",
                system_inspection=True,
                allow_readonly_tools=True,
            )
            self.assertEqual(tid, tid2)
            with store.transaction() as db:
                dispatch17.init(db)
                count = db.execute("SELECT COUNT(*) FROM dispatch17 WHERE project_id='system-inspection'").fetchone()[0]
                self.assertEqual(count, 1)
            # Cancel queued task via runtime19.control()
            res = runtime19.control("system-inspection", tid, "cancel")
            self.assertEqual(res if isinstance(res, str) else res.get("state"), "CANCELLED")

    def test_in_thread_delivery_is_idempotent_and_observable(self):
        with tempfile.TemporaryDirectory() as tmp:
            studio.ROOT = pathlib.Path(tmp)
            studio.init()
            import sync114, chat114
            chat114.init()
            conv_id = "conv-delivery-1"
            with studio.db() as c:
                c.execute("CREATE TABLE IF NOT EXISTS topics114(id TEXT PRIMARY KEY, revision INTEGER, body TEXT, recovered INTEGER DEFAULT 0)")
                sync114.put(c, conv_id, 1, {"title": "Delivery Test", "rows": []})
            tid = runtime19.submit(
                None, "Check system health", request_id="rc1-deliver-1",
                system_inspection=True, allow_readonly_tools=True, conversation_id=conv_id,
            )
            with store.transaction() as db:
                row = dict(db.execute("SELECT * FROM dispatch17 WHERE task_id=?", (tid,)).fetchone())
            dispatch17.tick(
                project="system-inspection",
                availability={"codex": False, "agy": True},
                execute=lambda r: ({"finding": "Healthy: 6 cores, 9.7Gi free", "next_step": "done"}, "sess-1", "", 0),
            )
            with studio.db() as c:
                body = sync114.read(c, conv_id)["body"]
            rows = [r for r in body["rows"] if tid[:8] in str(r[0])]
            self.assertEqual(len(rows), 1)
            self.assertIn("Healthy: 6 cores", rows[0][1])
            # Replaying when already delivered is a strict no-op (idempotent)
            self.assertEqual(dispatch17.replay_pending_deliveries(), 0)
            # Simulate a dropped delivery row and confirm replay restores it once
            with studio.db() as c:
                sync114.put(c, conv_id, 3, {"title": "Delivery Test", "rows": []})
            self.assertEqual(dispatch17.replay_pending_deliveries(), 1)
            self.assertEqual(dispatch17.replay_pending_deliveries(), 0)
            with studio.db() as c:
                body = sync114.read(c, conv_id)["body"]
            self.assertEqual(len([r for r in body["rows"] if tid[:8] in str(r[0])]), 1)
            # Follow-up turn in same conversation receives prior finding in context
            import json
            tid2 = runtime19.submit(
                None, "Check memory usage again", request_id="rc1-deliver-2",
                system_inspection=True, allow_readonly_tools=True, conversation_id=conv_id,
            )
            with store.transaction(write=False) as db:
                ctx2 = json.loads(db.execute("SELECT context FROM dispatch17 WHERE task_id=?", (tid2,)).fetchone()["context"])
            self.assertEqual(len(ctx2["conversation_history"]), 1)
            self.assertIn("Healthy: 6 cores", ctx2["conversation_history"][0]["finding"])

    def test_register_deliverable_validates_and_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            studio.ROOT = pathlib.Path(tmp)
            studio.init()
            src = pathlib.Path(tmp) / "duoai_health_report.md"
            src.write_text("# Health Report\nOK\n", encoding="utf-8")
            manifest = runtime19.register_deliverable("system-inspection", src)
            self.assertEqual(manifest["name"], "duoai_health_report.md")
            self.assertEqual(len(manifest["sha256"]), 64)
            bad = pathlib.Path(tmp) / "credentials.json"
            bad.write_text("{}", encoding="utf-8")
            with self.assertRaises(ValueError):
                runtime19.register_deliverable("system-inspection", bad)


if __name__ == "__main__":
    unittest.main()
