import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import agent_protocol19 as protocol
import dispatch17
import research17 as store
import runtime19
import studio


class ModelControlTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(studio, "ROOT", Path(self.enterContext(tempfile.TemporaryDirectory()))))
        runtime19.project("pilot", "Pilot", "Verify unified model control", agents=["codex", "agy", "claude"])

    def test_project_defaults_override_and_provider_disable(self):
        saved = runtime19.configure_models(
            "pilot", agents=["agy", "claude"], default_agent="agy",
            default_model="gemini-4-hydrogen-low", default_effort="low", execution_mode="adaptive",
        )
        self.assertEqual(saved["agents"], ["agy", "claude"])
        # Task inherits project defaults
        t1 = runtime19.submit("pilot", "Check default", request_id="def-1")
        row1 = dispatch17.status("pilot")[0]
        m1 = json.loads(row1["context"])["runtime19"]
        self.assertEqual((m1["requested_agent"], m1["requested_model"], m1["requested_effort"]),
                         ("agy", "gemini-4-hydrogen-low", "low"))
        # Task overrides model and effort
        t2 = runtime19.submit("pilot", "Check override", request_id="ovr-1",
                              agent="claude", model="claude-sonnet-5-5-medium", effort="medium", execution_mode="single")
        row2 = {r["task_id"]: r for r in dispatch17.status("pilot")}[t2]
        m2 = json.loads(row2["context"])["runtime19"]
        self.assertEqual((m2["requested_agent"], m2["requested_model"], m2["requested_effort"], m2["execution_mode"]),
                         ("claude", "claude-sonnet-5-5-medium", "medium", "single"))
        # Disabled provider is rejected server-side
        with self.assertRaises(ValueError):
            runtime19.submit("pilot", "Try disabled codex", request_id="bad-1", agent="codex")
        self.assertNotEqual(t1, t2)

    def test_cli_argument_propagation(self):
        codex_meta = protocol.metadata("structured-analysis", "builder", goal="g",
                                       requested_agent="codex", requested_model="gpt-6.2-sol", requested_effort="high")
        self.assertEqual(protocol.cli_model_args("codex", codex_meta),
                         ["--model", "gpt-6.2-sol", "-c", 'model_reasoning_effort="high"'])
        agy_meta = protocol.metadata("structured-analysis", "investigator", goal="g",
                                     requested_agent="agy", requested_model="gemini-4-neon-medium", requested_effort="medium")
        self.assertEqual(protocol.cli_model_args("agy", agy_meta),
                         ["--model", "gemini-4-neon-medium", "--effort", "medium"])
        self.assertEqual(protocol.cli_model_args("agy", {}, peer_default=True), ["--model", "gemini-4-hydrogen-low"])
        self.assertEqual(protocol.cli_model_args("claude", {}), ["--model", "claude-sonnet-5-5-low"])

    def test_single_mode_strict_vs_adaptive_fallback(self):
        single = protocol.metadata("structured-analysis", "builder", goal="g",
                                   requested_agent="agy", execution_mode="single")
        self.assertEqual(protocol.candidates(["codex", "agy"], single), ["agy"])
        adaptive = protocol.metadata("structured-analysis", "builder", goal="g",
                                     requested_agent="agy", execution_mode="adaptive")
        self.assertEqual(protocol.candidates(["codex", "agy"], adaptive), ["agy", "codex"])

    def test_verified_model_never_fabricated(self):
        stdout_without_model = json.dumps({"event": "result", "result": {
            "status": "SUCCESS", "conversation_id": "s1",
            "structured_output": {"finding": "ok", "next_step": "done"}}})
        res, sess, reason, code = dispatch17.parse_result("agy", stdout_without_model, "", 0)
        self.assertEqual((sess, reason, code), ("s1", "", 0))
        self.assertNotIn("_verified_model", res)

        stdout_with_model = json.dumps({"event": "result", "result": {
            "status": "SUCCESS", "conversation_id": "s2", "model": "gemini-4-helium-medium",
            "structured_output": {"finding": "ok", "next_step": "done"}}})
        res2, _, _, _ = dispatch17.parse_result("agy", stdout_with_model, "", 0)
        self.assertEqual(res2["_verified_model"], "gemini-4-helium-medium")

    def test_workspace_exposes_model_control_payload(self):
        ws = runtime19.workspace("pilot")
        mc = ws["model_control"]
        self.assertIn("catalogue", mc)
        self.assertIn("quota", mc)
        self.assertEqual(mc["execution_modes"], ["adaptive", "single", "multi-review"])
        self.assertEqual(ws["project"]["enabled_agents"], ["codex", "agy", "claude"])

    def test_quota_exhaustion_parks_and_fallback_respects_enabled_agents(self):
        task = runtime19.submit("pilot", "Check quota", request_id="q-1", agent="codex", execution_mode="adaptive")
        with patch.object(runtime19.orch, "quota_status", return_value={"all_exhausted": True, "available": {"o": False, "g": False, "c": False}}):
            self.assertEqual(runtime19.step("pilot")["dispatch"]["pilot"]["state"], "IDLE")
        row = dispatch17.status("pilot")[0]
        self.assertEqual((row["task_id"], row["state"], row["reason"]), (task, "QUEUED", "quota exhausted"))
        outcome = dispatch17.tick(project="pilot", availability={"codex": False, "agy": True, "claude": False},
                                  execute=lambda r: ({"finding": "fallback", "next_step": "done"}, "s-fb", "", 0))
        self.assertEqual((outcome["task"], outcome["agent"], outcome["state"]), (task, "agy", "COMPLETED"))

    def test_discover_models_claude_standalone_missing_vs_present(self):
        agy_stdout = "gemini-4-helium-medium\tGemini Helium\nclaude-sonnet-5-5-medium\tClaude Sonnet\n"
        mock_proc = MagicMock(returncode=0, stdout=agy_stdout)
        with patch.dict(runtime19._MODEL_CACHE, {"at": 0.0, "data": None}):
            # Standalone claude missing, agy present with claude-* model
            with patch.object(runtime19.shutil, "which", side_effect=lambda name: "/usr/bin/agy" if name == "agy" else None), \
                 patch.object(runtime19.subprocess, "run", return_value=mock_proc) as run_mock:
                data = runtime19.discover_models(refresh=True)
            run_mock.assert_called_once()
            self.assertTrue(data["providers"]["agy"]["installed"])
            self.assertFalse(data["providers"]["claude"]["installed"])
            self.assertTrue(data["providers"]["claude"]["via_agy"])
            self.assertEqual([m["id"] for m in data["providers"]["claude"]["models"]], ["claude-sonnet-5-5-medium"])
            self.assertIn("agy", data["providers"]["claude"]["discovery_note"])

            # Standalone claude present, agy present with claude-* model
            which_map = {"agy": "/usr/bin/agy", "claude": "/usr/bin/claude", "codex": "/usr/bin/codex"}
            with patch.object(runtime19.shutil, "which", side_effect=which_map.get), \
                 patch.object(runtime19.subprocess, "run", return_value=mock_proc) as run_mock:
                data = runtime19.discover_models(refresh=True)
            run_mock.assert_called_once()
            self.assertTrue(data["providers"]["claude"]["installed"])
            self.assertTrue(data["providers"]["claude"]["via_agy"])
            self.assertEqual([m["id"] for m in data["providers"]["claude"]["models"]], ["claude-sonnet-5-5-medium"])
            self.assertNotIn("discovery_note", data["providers"]["claude"])

            # Both standalone claude and agy missing
            with patch.object(runtime19.shutil, "which", return_value=None), \
                 patch.object(runtime19.subprocess, "run") as run_mock:
                data = runtime19.discover_models(refresh=True)
            run_mock.assert_not_called()
            self.assertFalse(data["providers"]["agy"]["installed"])
            self.assertFalse(data["providers"]["claude"]["installed"])
            self.assertFalse(data["providers"]["claude"]["via_agy"])
            self.assertEqual(data["providers"]["claude"]["models"], [])
            self.assertIn("not found", data["providers"]["claude"]["discovery_note"])


if __name__ == "__main__":
    unittest.main()
