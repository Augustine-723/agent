"""Unit tests for engine/autonomous_dev_loop.py (lock, dormancy, cross-session handoff, pause/cancel)."""
import fcntl
import json
import pathlib
import tempfile
import unittest

import autonomous_dev_loop as adl


class TestAutonomousDevLoop(unittest.TestCase):
    def test_dormant_when_empty_or_paused_zero_llm_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            calls = []
            def fake_run(agent, prompt, root, timeout_s):
                calls.append(agent); return 0, "done", ""

            r1 = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", agent_runner=fake_run, check_git=False, enable_replan=False)
            self.assertEqual(r1["status"], "dormant_no_pending_work")
            self.assertFalse(r1["llm_invoked"])
            self.assertEqual(calls, [])

            adl.set_paused(True, p/"s.json")
            (p/"b.json").write_text(json.dumps({"objectives": [{"id": "o1", "status": "pending", "agent": "agy", "prompt": "hi"}]}))
            r2 = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", agent_runner=fake_run, check_git=False)
            self.assertEqual(r2["status"], "dormant_paused")
            self.assertEqual(calls, [])

    def test_two_separate_sessions_handoff_and_third_dormant(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            seen_prompts = []
            def fake_run(agent, prompt, root, timeout_s):
                seen_prompts.append(prompt)
                return 0, f"output-from-{agent}", ""

            (p/"b.json").write_text(json.dumps({"objectives": [
                {"id": "obj-1", "status": "pending", "agent": "codex", "prompt": "First step"},
                {"id": "obj-2", "status": "pending", "agent": "agy", "depends_on": "obj-1", "prompt": "Second step"},
            ]}))
            r1 = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", agent_runner=fake_run, notify_fn=lambda *a: {"ok": True}, check_git=False, enable_replan=False)
            self.assertEqual(r1["status"], "completed")
            self.assertEqual(r1["receipt"]["objective_id"], "obj-1")

            r2 = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", agent_runner=fake_run, notify_fn=lambda *a: {"ok": True}, check_git=False, enable_replan=False)
            self.assertEqual(r2["status"], "completed")
            self.assertEqual(r2["receipt"]["objective_id"], "obj-2")
            self.assertIn("output-from-codex", seen_prompts[1])  # cross-session continuity verified!

            r3 = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", agent_runner=fake_run, check_git=False, enable_replan=False)
            self.assertEqual(r3["status"], "dormant_no_pending_work")
            self.assertEqual(len(seen_prompts), 2)

    def test_goal_driven_replanner_generates_executes_and_respects_no_work_dormancy(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            calls = []
            def fake_run(agent, prompt, root, timeout_s):
                calls.append(prompt)
                if "goal-driven replanner" in prompt and len(calls) == 1:
                    return 0, json.dumps({
                        "has_work": True,
                        "id": "auto-verify-routing",
                        "agent": "agy",
                        "rationale": "Adversarial routing gap remains open",
                        "prompt": "Audit execution_policy.py adversarial cases and propose a safe fix without touching production.",
                        "notify_on_complete": False,
                    }), ""
                if "goal-driven replanner" in prompt:
                    return 0, json.dumps({"has_work": False, "rationale": "No new signal"}), ""
                return 0, "Audit complete: 11 adversarial failures categorized.", ""

            r1 = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", agent_runner=fake_run, notify_fn=lambda *a: {"ok": True}, check_git=False)
            self.assertEqual(r1["status"], "completed")
            self.assertEqual(r1["replanned_objective"], "auto-verify-routing")
            self.assertEqual(len(calls), 2)  # 1 replan + 1 execution

            # Next tick: replanner says no_work -> caches fingerprint
            r2 = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", agent_runner=fake_run, check_git=False)
            self.assertEqual(r2["status"], "dormant_no_meaningful_work")
            self.assertEqual(len(calls), 3)

            # Subsequent tick with unchanged state: ZERO LLM calls!
            r3 = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", agent_runner=fake_run, check_git=False)
            self.assertEqual(r3["status"], "dormant_no_new_signal")
            self.assertFalse(r3["llm_invoked"])
            self.assertEqual(len(calls), 3)

    def test_replanner_rejects_unsafe_and_duplicate_objectives(self):
        ok, reason = adl._is_safe_generated_objective(
            {"id": "auto-deploy", "prompt": "Deploy to production and restart duo-engine immediately."},
            set(),
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "unsafe_objective_blocked")
        ok2, reason2 = adl._is_safe_generated_objective(
            {"id": "obj-dup", "prompt": "A valid read-only audit prompt with sufficient length."},
            {"obj-dup"},
        )
        self.assertFalse(ok2)
        self.assertEqual(reason2, "duplicate_id")

    def test_lock_prevents_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            lp = p / "l.lock"
            with open(lp, "a+") as held:
                fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                r = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=lp, receipts_dir=p/"r", check_git=False)
                self.assertEqual(r["status"], "skipped_locked")
                self.assertFalse(r["llm_invoked"])

    def test_exit_zero_with_sandbox_block_is_not_completed(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            def blocked_run(agent, prompt, root, timeout_s):
                return 0, "I couldn't read the files: the sandbox blocked the repository command.", ""

            (p/"b.json").write_text(json.dumps({"objectives": [
                {"id": "obj-blk", "status": "pending", "agent": "codex", "max_attempts": 1, "prompt": "read repo"},
            ]}))
            r = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", agent_runner=blocked_run, notify_fn=lambda *a: {"ok": True}, check_git=False)
            self.assertEqual(r["receipt"]["outcome"], "BLOCKED_TOOL_ACCESS")
            bl = json.loads((p/"b.json").read_text())
            self.assertEqual(bl["objectives"][0]["status"], "blocked")


if __name__ == "__main__":
    unittest.main()
