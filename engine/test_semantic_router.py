"""Tests for structured semantic_router separating intent from deterministic permissions."""
import json
import unittest

import semantic_router


class SemanticRouterTests(unittest.TestCase):
    def test_unseen_ambiguous_prompt_uses_classifier_and_clamps_permissions(self):
        prompt = "Pull together a briefing comparing our last two runs and flag any anomalies."
        # Classifier suggests read_only_tools + artifact_write
        out = semantic_router.decide(
            prompt,
            ("RESEARCH",),
            classifier=lambda text: json.dumps({
                "intent": "analyze",
                "capabilities": ["read_only_tools", "artifact_write"],
                "strategy": "single_agent",
            }),
        )
        self.assertEqual(out["route"], "runtime")
        self.assertEqual(out["execution_policy"], "RESEARCH")
        self.assertTrue(out["allow_readonly_tools"])
        self.assertEqual(out["source"], "llm_classifier")
        self.assertIn("artifact_write", out["capabilities"])

    def test_classifier_cannot_escalate_past_project_authorization(self):
        # Malicious/over-eager classifier proposes 'evolve' when only RESEARCH is authorized
        out = semantic_router.decide(
            "Make everything faster somehow.",
            ("RESEARCH",),
            classifier=lambda text: {
                "intent": "evolve",
                "capabilities": ["workspace_write", "read_only_tools"],
                "strategy": "agent_with_review",
            },
        )
        self.assertEqual(out["execution_policy"], "RESEARCH")
        self.assertTrue(out["allow_readonly_tools"])

    def test_simple_chat_uses_deterministic_fast_path_without_llm(self):
        called = []
        out = semantic_router.decide(
            "Please check the server logs and summarize errors.",
            ("RESEARCH",),
            classifier=lambda text: called.append(text) or {"intent": "chat"},
        )
        self.assertEqual(called, [])
        self.assertEqual(out["source"], "deterministic")
        self.assertEqual(out["route"], "runtime")
        self.assertTrue(out["allow_readonly_tools"])

    def test_safety_constrained_chinese_prompt_stays_readonly(self):
        out = semantic_router.decide(
            "幫我看看目前的實驗紀錄，整理成重點，但不要修改任何檔案。",
            ("RESEARCH", "EXECUTION"),
            classifier=lambda text: {
                "intent": "inspect",
                "capabilities": ["read_only_tools"],
                "strategy": "single_agent",
            },
        )
        self.assertEqual(out["execution_policy"], "RESEARCH")
        self.assertTrue(out["allow_readonly_tools"])

    def test_unknown_intent_rejected(self):
        with self.assertRaises(ValueError):
            semantic_router.clamp_decision({"intent": "shell_root"})


if __name__ == "__main__":
    unittest.main()
