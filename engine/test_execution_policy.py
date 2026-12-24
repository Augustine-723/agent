"""Security and outcome-semantics tests for execution_policy."""
import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch

import execution_policy


class ExecutionPolicyTests(unittest.TestCase):
    def test_conversation_routing_uses_least_privilege(self):
        self.assertEqual(execution_policy.route_instruction("Explain this result"), {
            "route": "conversation", "execution_policy": "RESEARCH", "allow_readonly_tools": False,
        })
        inspection = execution_policy.route_instruction("Check service health")
        self.assertEqual(inspection["execution_policy"], "RESEARCH")
        self.assertTrue(inspection["allow_readonly_tools"])
        zh_inspection = execution_policy.route_instruction("檢查目前 Ubuntu 主機的系統狀態，並提供可下載的報告。")
        self.assertEqual(zh_inspection["route"], "runtime")
        self.assertEqual(zh_inspection["execution_policy"], "RESEARCH")
        self.assertTrue(zh_inspection["allow_readonly_tools"])
        zh_env = execution_policy.route_instruction("請全面檢查我的研究工作環境，並產出研究進度報告。")
        self.assertEqual(zh_env["route"], "runtime")
        self.assertEqual(zh_env["execution_policy"], "RESEARCH")
        self.assertTrue(zh_env["allow_readonly_tools"])
        self.assertEqual(execution_policy.route_instruction("檢查這個測試")["route"], "conversation")
        self.assertEqual(execution_policy.route_instruction("不要檢查系統狀態")["route"], "conversation")
        self.assertEqual(execution_policy.route_instruction("don't check system health")["route"], "conversation")
        # Full production prompt conv-a6b49e9e: safety constraint "不要修改系統設定" must NOT disable read-only inspection
        full_prod = (
            "請實際檢查我的研究工作環境，並產出研究進度報告。\n\n"
            "自行使用工具取得雙主機運算資源、研究專案、實驗紀錄及目前任務狀態。\n\n"
            "安排另一個可用的 Agent 獨立審查結果，整合雙方意見，提供最值得優先處理的三項研究工作，並交付可下載的 RESEARCH_STATUS.md。\n\n"
            "執行期間持續提供簡短的工作進度提示，不要將階段性結果視為任務完成。\n\n"
            "不要修改系統設定、現有專案或干擾正在進行的實驗。除非遇到真正的阻礙，否則自主完成所有工作。"
        )
        res_full = execution_policy.route_instruction(full_prod, ("RESEARCH", "EXECUTION"))
        self.assertEqual(res_full, {"route": "runtime", "execution_policy": "RESEARCH", "allow_readonly_tools": True})
        # Also verify English equivalent
        self.assertEqual(
            execution_policy.route_instruction("Inspect system health and do not modify config", ("RESEARCH", "EXECUTION")),
            {"route": "runtime", "execution_policy": "RESEARCH", "allow_readonly_tools": True},
        )
        engineering = execution_policy.route_instruction("Fix the parser", ("RESEARCH", "EXECUTION"))
        self.assertEqual(engineering["execution_policy"], "EXECUTION")
        denied = execution_policy.route_instruction("Fix the parser", ("RESEARCH",))
        self.assertEqual(denied["execution_policy"], "RESEARCH")

    def test_evolution_requires_explicit_project_authorization(self):
        self.assertEqual(execution_policy.route_instruction("evolution: improve runtime", ("RESEARCH", "EVOLUTION"))["execution_policy"], "EVOLUTION")
        self.assertEqual(execution_policy.route_instruction("evolution: improve runtime", ("RESEARCH",))["execution_policy"], "RESEARCH")

    def test_system_inspection_scope_is_readonly_and_rejects_escalation(self):
        scope = execution_policy.system_inspection_scope("RESEARCH", True)
        self.assertEqual(scope, {
            "scope": "system-inspection", "execution_policy": "RESEARCH",
            "allow_readonly_tools": True, "authorized_policies": ["RESEARCH"],
        })
        for policy in ("EXECUTION", "EVOLUTION"):
            with self.assertRaises(PermissionError):
                execution_policy.system_inspection_scope(policy, True)
        with self.assertRaises(PermissionError):
            execution_policy.system_inspection_scope("RESEARCH", False)

    def test_research_cannot_escalate_without_authorization(self):
        with self.assertRaises(PermissionError):
            execution_policy.validate_policy("EXECUTION", ("RESEARCH",))
        with self.assertRaises(PermissionError):
            execution_policy.validate_policy("EVOLUTION", ("RESEARCH", "EXECUTION"))
        self.assertEqual(
            execution_policy.validate_policy("EXECUTION", ("RESEARCH", "EXECUTION")),
            "EXECUTION",
        )

    def test_workspace_rejects_escape_symlink_and_protected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "allowed"
            ws = root / "proj"
            ws.mkdir(parents=True)
            self.assertEqual(execution_policy.resolve_workspace(str(ws), str(root)), ws.resolve())
            outside = pathlib.Path(tmp) / "outside"
            outside.mkdir()
            with self.assertRaises(PermissionError):
                execution_policy.resolve_workspace(str(outside), str(root))
            link = root / "link"
            link.symlink_to(outside)
            with self.assertRaises(PermissionError):
                execution_policy.resolve_workspace(str(link), str(root))
            with self.assertRaises(PermissionError):
                execution_policy.resolve_workspace("/home/augustine/.duo-research", "/")

    def test_workspace_allows_sibling_of_protected_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            protected = root / "protected"
            sibling = root / "protected-sandbox"
            protected.mkdir()
            sibling.mkdir()
            with patch.object(
                execution_policy, "PROTECTED_PREFIXES", (str(protected),)
            ):
                with self.assertRaises(PermissionError):
                    execution_policy.resolve_workspace(str(protected), str(root))
                self.assertEqual(
                    execution_policy.resolve_workspace(str(sibling), str(root)),
                    sibling.resolve(),
                )

    def test_classify_outcome_does_not_trust_exit_zero(self):
        blocked = {"finding": json.dumps({"status": "blocked_by_instruction_conflict"})}
        self.assertEqual(execution_policy.classify_outcome(0, blocked), "BLOCKED")
        self.assertEqual(execution_policy.classify_outcome(0, {"finding": "ok"}, acceptance_passed=False), "FAILED")
        self.assertEqual(execution_policy.classify_outcome(0, {"finding": "ok"}, acceptance_passed=True), "SUCCEEDED")
        self.assertEqual(execution_policy.classify_outcome(0, {"finding": "HTTP 429 rate limit"}), "WAITING_FOR_QUOTA")
        self.assertEqual(execution_policy.classify_outcome(None, {}), "CANCELED")
        self.assertEqual(execution_policy.classify_outcome(1, {"finding": "error"}), "FAILED")

    def test_research_prompt_remains_read_only(self):
        p = execution_policy.prompt_for_policy("RESEARCH", "analyze", {"a": 1})
        self.assertIn("Use no tools and make no changes", p)
        ro = execution_policy.prompt_for_policy("RESEARCH", "inspect health", {"a": 1}, allow_readonly_tools=True)
        self.assertIn("read-only", ro)
        self.assertIn("Do not modify source repositories", ro)
        context_ro = execution_policy.prompt_for_policy(
            "RESEARCH", "inspect health", {"allow_readonly_tools": True}
        )
        self.assertIn("approved read-only tools", context_ro)


if __name__ == "__main__":
    unittest.main()
