import tempfile
from pathlib import Path
import time
import unittest
from unittest.mock import patch

import dispatch17
import orchestrator16
import research17
import runtime19
import studio


class Readiness192(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(studio, "ROOT", Path(self.enterContext(tempfile.TemporaryDirectory()))))
        runtime19.project("pilot", "Pilot", "Verify quota lifecycle", agents=["codex", "agy", "claude"])

    def test_official_window_fixtures_park_and_resume_same_request(self):
        task = runtime19.submit("pilot", "Check", request_id="quota-windows", role="builder")
        reset = int((time.time() + 3600) * 1000)
        snapshot = {"o": {"rows": [{"group": "Codex", "window": "5 hour", "left": 0, "reset": reset}]},
                    "g": {"rows": [{"group": "Gemini", "window": "weekly", "left": 0, "reset": reset},
                                   {"group": "Claude", "window": "weekly", "left": 0, "reset": reset}]}}
        with patch.object(orchestrator16.usage, "snapshot", return_value=snapshot):
            with patch.object(dispatch17, "execute_cli", side_effect=AssertionError("provider work must stop")):
                self.assertTrue(orchestrator16.quota_status()["all_exhausted"])
                self.assertEqual(dispatch17.tick(project="pilot")["state"], "IDLE")
        parked = dispatch17.status("pilot")[0]
        self.assertEqual((parked["task_id"], parked["state"], parked["attempts"], parked["reason"]),
                         (task, "QUEUED", 0, "quota exhausted"))
        snapshot["g"]["rows"][0]["left"] = 40
        with patch.object(orchestrator16.usage, "snapshot", return_value=snapshot),              patch.object(dispatch17.shutil, "which", return_value="/fixture-cli"):
            outcome = dispatch17.tick(project="pilot", execute=lambda row:
                ({"finding": "recovered", "next_step": "done"}, "fixture-1", "", 0))
        self.assertEqual((outcome["task"], outcome["agent"], outcome["state"]), (task, "agy", "COMPLETED"))

    def test_unavailable_executor_falls_back_and_auth_failure_preserves_identity(self):
        task = runtime19.submit("pilot", "Check route", request_id="login", role="builder")
        failed = dispatch17.tick(project="pilot", availability={"codex": True, "agy": True},
                                 execute=lambda row: (None, None, "CLI exited with an error", 1))
        self.assertEqual(failed["state"], "QUEUED")
        with research17.transaction() as db:
            db.execute("UPDATE dispatch17 SET retry_at=0 WHERE task_id=?", (task,))
        picked = []
        def execute(row):
            picked.append(row["agent_id"])
            return {"finding": "available", "next_step": "done"}, "fixture-2", "", 0
        result = dispatch17.tick(project="pilot", availability={"codex": False, "agy": True}, execute=execute)
        self.assertEqual((result["task"], result["state"], picked), (task, "COMPLETED", ["agy"]))

    def test_priority_and_expired_deadline_in_existing_claim(self):
        low = runtime19.submit("pilot", "Maintenance", request_id="low", priority=10)
        high = runtime19.submit("pilot", "User work", request_id="high", priority=90)
        result = dispatch17.tick(project="pilot", availability={"codex": True},
                                 execute=lambda row: ({"finding": "done", "next_step": "done"}, "fixture", "", 0))
        self.assertEqual(result["task"], high)
        with research17.transaction() as db:
            db.execute("UPDATE dispatch17 SET context=json_set(context,'$.deadline',0) WHERE task_id=?", (low,))
        self.assertIsNone(dispatch17._take({"codex": True}, "pilot"))
        rows = {row["task_id"]: row for row in dispatch17.status("pilot")}
        self.assertEqual(rows[low]["reason"], "dispatch budget expired")
        self.assertEqual(rows[low]["attempts"], 0)


if __name__ == "__main__":
    unittest.main()
