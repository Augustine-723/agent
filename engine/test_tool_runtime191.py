import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import dispatch17
import research17
import runtime19
import studio
import tool_runtime191


class ToolRuntime191Tests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(studio, "ROOT", Path(self.enterContext(tempfile.TemporaryDirectory()))))
        runtime19.project("test", "Sandbox", "Validate scoped adapters")

    def submit(self, key="native.json-summary", arguments=None, name="sample"):
        runtime19.grant_tool("test", key)
        return runtime19.submit_tool("test", key, {"value": [1, 2, 3]} if arguments is None else arguments,
                                     request_id=name)

    def test_scoped_discovery_and_idempotent_submit(self):
        with self.assertRaises(ValueError):
            runtime19.submit_tool("test", "cli.git-version", {}, request_id="unauthorized")
        self.assertIn("mcp.memory-status", tool_runtime191.catalogue())
        self.assertEqual(self.submit(), self.submit())
        with self.assertRaises(ValueError):
            self.submit(arguments={"value": [4]})
        with self.assertRaises(ValueError):
            runtime19.api({"action": "grant-tool", "project_id": "test", "tool_id": "mcp.memory-status"})

    def test_native_tool_works_with_model_quota_unavailable_and_keeps_artifacts(self):
        task = self.submit()
        runtime19.control("test", task, "pause")
        self.assertEqual(runtime19.step("test")["dispatch"], {})
        runtime19.control("test", task, "resume")
        with patch.object(runtime19.orch, "quota_status", side_effect=AssertionError("quota should not be consulted")):
            completed = runtime19.step("test")["dispatch"]["test"]
        self.assertEqual(completed["state"], "COMPLETED")
        self.assertEqual(completed["agent"], "tool")
        evidence = runtime19.artifact("test", task, "out/summary.json")
        self.assertEqual(json.loads(evidence["content"]), {"count": 3, "kind": "list"})
        with self.assertRaises(ValueError):
            runtime19.artifact("test", task, "../../studio.sqlite")

    def test_cancel_running_tool_preserves_fence(self):
        task = self.submit()
        row = dispatch17._take({"tool": True}, "test")
        with research17.transaction() as db:
            db.execute("UPDATE dispatch17 SET state='RUNNING' WHERE task_id=?", (task,))
        runtime19.control("test", task, "cancel")
        self.assertIsNone(dispatch17._take({"tool": True}, "test"))
        result = dispatch17._finish(row, {"finding": "late output"}, None, "", 0)
        self.assertEqual(result["state"], "CANCELLED")
        self.assertIsNone(dispatch17.status("test")[0]["result"])

    def test_revoked_grant_is_checked_during_claim(self):
        self.submit()
        with research17.transaction() as db:
            db.execute("""UPDATE orch_projects SET config=json_set(config,'$.runtime19.tools191',json('[]'))
                          WHERE id='test'""")
        self.assertIsNone(dispatch17._take({"tool": True}, "test"))
        self.assertEqual(dispatch17.status("test")[0]["reason"], "tool authority changed")

    def test_adoption_preserves_settled_receipt_and_rejects_active_task(self):
        task = dispatch17.observe("test", "experiment_completed", {"score": 17})
        with self.assertRaises(ValueError):
            runtime19.adopt_completed("test", task)
        dispatch17.tick(project="test", availability={"codex": True}, execute=lambda row:
                        ({"finding": "legacy", "next_step": "review"}, "legacy-session", "", 0))
        before = dispatch17.status("test")[0]
        self.assertEqual(runtime19.adopt_completed("test", task), task)
        after = dispatch17.status("test")[0]
        self.assertEqual({key: value for key, value in before.items() if key != "context"},
                         {key: value for key, value in after.items() if key != "context"})
        self.assertTrue(json.loads(after["context"])["runtime19"]["adopted191"])


if __name__ == "__main__":
    unittest.main()
