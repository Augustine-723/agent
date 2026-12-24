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


if __name__ == "__main__":
    unittest.main()
