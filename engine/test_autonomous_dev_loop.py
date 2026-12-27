"""Unit tests for engine/autonomous_dev_loop.py (lock, dormancy, cross-session handoff, pause/cancel)."""
import fcntl
import json
import pathlib
import sqlite3
import tempfile
import unittest

import autonomous_dev_loop as adl
import experience_memory_bridge as emb


class TestAutonomousDevLoop(unittest.TestCase):
    def test_dormant_when_empty_or_paused_zero_llm_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            calls = []
            def fake_run(agent, prompt, root, timeout_s):
                calls.append(agent); return 0, "done", ""

            r1 = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", memory_db_path=p/"mem.sqlite", agent_runner=fake_run, notify_fn=lambda *a: {"ok": True}, check_git=False, enable_replan=False, available_providers=["agy", "codex"])
            self.assertEqual(r1["status"], "dormant_no_pending_work")
            self.assertFalse(r1["llm_invoked"])
            self.assertEqual(calls, [])

            adl.set_paused(True, p/"s.json")
            (p/"b.json").write_text(json.dumps({"objectives": [{"id": "o1", "status": "pending", "agent": "agy", "prompt": "hi"}]}))
            r2 = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", memory_db_path=p/"mem.sqlite", agent_runner=fake_run, notify_fn=lambda *a: {"ok": True}, check_git=False, available_providers=["agy", "codex"])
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
            r1 = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", agent_runner=fake_run, notify_fn=lambda *a: {"ok": True}, check_git=False, enable_replan=False, available_providers=["agy", "codex"])
            self.assertEqual(r1["status"], "completed")
            self.assertEqual(r1["receipt"]["objective_id"], "obj-1")

            r2 = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", agent_runner=fake_run, notify_fn=lambda *a: {"ok": True}, check_git=False, enable_replan=False, available_providers=["agy", "codex"])
            self.assertEqual(r2["status"], "completed")
            self.assertEqual(r2["receipt"]["objective_id"], "obj-2")
            self.assertIn("output-from-codex", seen_prompts[1])  # cross-session continuity verified!

            r3 = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", agent_runner=fake_run, check_git=False, enable_replan=False, available_providers=["agy", "codex"])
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

            r1 = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", agent_runner=fake_run, notify_fn=lambda *a: {"ok": True}, check_git=False, available_providers=["agy", "codex"])
            self.assertEqual(r1["status"], "completed")
            self.assertEqual(r1["replanned_objective"], "auto-verify-routing")
            self.assertEqual(len(calls), 2)  # 1 replan + 1 execution

            # Next tick: replanner says no_work -> caches fingerprint
            r2 = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", memory_db_path=p/"mem.sqlite", agent_runner=fake_run, notify_fn=lambda *a: {"ok": True}, check_git=False, available_providers=["agy", "codex"])
            self.assertEqual(r2["status"], "dormant_no_meaningful_work")
            self.assertEqual(len(calls), 3)

            # Subsequent tick with unchanged state: ZERO LLM calls!
            r3 = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", agent_runner=fake_run, check_git=False, available_providers=["agy", "codex"])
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
                r = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=lp, receipts_dir=p/"r", check_git=False, available_providers=["agy", "codex"])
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
            r = adl.tick(repo_root=p, state_path=p/"s.json", backlog_path=p/"b.json", lock_path=p/"l.lock", receipts_dir=p/"r", agent_runner=blocked_run, notify_fn=lambda *a: {"ok": True}, check_git=False, available_providers=["agy", "codex"])
            self.assertEqual(r["receipt"]["outcome"], "BLOCKED_TOOL_ACCESS")
            bl = json.loads((p/"b.json").read_text())
            self.assertEqual(bl["objectives"][0]["status"], "blocked")

    def _make_memory_db(self):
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
        con.execute(
            "INSERT INTO dispatch17 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "t-alpha-1",
                "proj-alpha",
                "COMPLETED",
                "agy",
                0,
                1,
                "",
                json.dumps({"execution_policy": "RESEARCH"}),
                json.dumps({}),
            ),
        )
        con.execute(
            "INSERT INTO dispatch17 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "t-beta-1",
                "proj-beta",
                "FAILED",
                "codex",
                1,
                2,
                "timeout waiting for host",
                json.dumps({"execution_policy": "EXECUTION"}),
                json.dumps({}),
            ),
        )
        emb.ingest_from_dispatch(con, now=100)
        return con

    def test_replan_prompt_omitted_memory_preserves_behavior(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            baseline = adl._build_replan_prompt(p, {"objectives": []}, p / "r")
            with_none_db = adl._build_replan_prompt(p, {"objectives": []}, p / "r", memory_db=None, project_id="proj-alpha")
            with_none_proj = adl._build_replan_prompt(p, {"objectives": []}, p / "r", memory_db=self._make_memory_db(), project_id=None)
            self.assertEqual(baseline, with_none_db)
            self.assertEqual(baseline, with_none_proj)
            self.assertNotIn("Prior verified lessons", baseline)

    def test_replan_prompt_injects_matching_project_lessons_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            db = self._make_memory_db()
            seen_prompts = []

            def fake_run(agent, prompt, root, timeout_s):
                seen_prompts.append(prompt)
                return 0, json.dumps({"has_work": False, "rationale": "done"}), ""

            res = adl.tick(
                repo_root=p,
                state_path=p / "s.json",
                backlog_path=p / "b.json",
                lock_path=p / "l.lock",
                receipts_dir=p / "r",
                agent_runner=fake_run,
                check_git=False,
                memory_db=db,
                project_id="proj-alpha",
            available_providers=["agy", "codex"],)
            self.assertEqual(res["status"], "dormant_no_meaningful_work")
            self.assertEqual(len(seen_prompts), 1)
            self.assertIn("Prior verified lessons (project-scoped):", seen_prompts[0])
            self.assertIn("agent=agy succeeded", seen_prompts[0])
            self.assertNotIn("agent=codex", seen_prompts[0])
            self.assertNotIn("timeout waiting for host", seen_prompts[0])

    def test_replan_prompt_non_matching_project_injects_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            db = self._make_memory_db()
            baseline = adl._build_replan_prompt(p, {"objectives": []}, p / "r")
            other = adl._build_replan_prompt(p, {"objectives": []}, p / "r", memory_db=db, project_id="proj-unknown")
            self.assertEqual(baseline, other)
            self.assertNotIn("Prior verified lessons", other)

            # Error path also defaults cleanly to empty string / unchanged prompt
            broken = adl._build_replan_prompt(p, {"objectives": []}, p / "r", memory_db=object(), project_id="proj-alpha")
            self.assertEqual(baseline, broken)

    def test_org_drives_peer_review_failover_and_persistent_memory_reuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            mem_db = p / "mem.sqlite"
            calls = []

            def fake_run(agent, prompt, root, timeout_s):
                calls.append((agent, prompt))
                if "Independently critique" in prompt:
                    return 0, json.dumps({"agrees": False, "disagreement": "Missing edge case", "summary": "Add boundary check."}), ""
                if agent == "codex":
                    return 0, "I couldn't read the files: the sandbox blocked the repository command.", ""
                return 0, "Real analysis output.", ""

            (p / "b.json").write_text(json.dumps({"objectives": [
                {"id": "obj-pr", "status": "pending", "agent": "agy", "risk": "medium", "prompt": "Analyze security boundary."},
                {"id": "obj-fo", "status": "pending", "agent": "codex", "risk": "low", "prompt": "Inspect docs safely."},
            ]}))
            r1 = adl.tick(
                repo_root=p, state_path=p / "s.json", backlog_path=p / "b.json", lock_path=p / "l.lock",
                receipts_dir=p / "r", memory_db_path=mem_db, agent_runner=fake_run,
                notify_fn=lambda *a: {"ok": True}, check_git=False, available_providers=["agy", "codex"],
            )
            self.assertEqual(r1["status"], "disputed")
            self.assertEqual(r1["receipt"]["organization"]["mode"], "peer_review")
            self.assertEqual(len(r1["receipt"]["leases"]), 2)
            self.assertEqual(r1["receipt"]["peer_review"]["verdict"]["agrees"], False)
            self.assertFalse(r1["receipt"]["memory_recalled"])
            bl1 = json.loads((p / "b.json").read_text())
            self.assertEqual(bl1["objectives"][0]["status"], "needs_review")

            r2 = adl.tick(
                repo_root=p, state_path=p / "s.json", backlog_path=p / "b.json", lock_path=p / "l.lock",
                receipts_dir=p / "r", memory_db_path=mem_db, agent_runner=fake_run,
                notify_fn=lambda *a: {"ok": True}, check_git=False, available_providers=["agy", "codex"],
            )
            self.assertEqual(r2["status"], "completed")
            self.assertTrue(r2["receipt"]["memory_recalled"])
            self.assertEqual(r2["receipt"]["failover"]["to"], "agy")
            self.assertIn("Prior verified lessons", calls[-1][1])

    def test_deterministic_zero_llm_and_reviewer_unavailable_is_unreviewed(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            mem_db = p / "mem.sqlite"
            def never_called(*a):
                raise AssertionError("LLM must not be called in deterministic mode")
            # Arbitrary python -c MUST be blocked by allowlist
            (p / "b.json").write_text(json.dumps({"objectives": [
                {"id": "obj-det-bad", "status": "pending", "deterministic_capable": True, "command": ["python3", "-c", "print('x')"], "risk": "low", "prompt": "check"},
            ]}))
            r_bad = adl.tick(
                repo_root=p, state_path=p / "s.json", backlog_path=p / "b.json", lock_path=p / "l.lock",
                receipts_dir=p / "r", memory_db_path=mem_db, agent_runner=never_called, notify_fn=lambda *a: {"ok": True}, check_git=False, available_providers=["agy"],
            )
            self.assertEqual(r_bad["status"], "blocked_unauthorized_command")

            # Read-only git rev-parse / unittest IS allowed
            (p / "b.json").write_text(json.dumps({"objectives": [
                {"id": "obj-det-ok", "status": "pending", "deterministic_capable": True, "command": ["python3", "-m", "py_compile", str(pathlib.Path(__file__))], "risk": "low", "prompt": "check"},
            ]}))
            r_det = adl.tick(
                repo_root=p, state_path=p / "s.json", backlog_path=p / "b.json", lock_path=p / "l.lock",
                receipts_dir=p / "r", memory_db_path=mem_db, agent_runner=never_called, notify_fn=lambda *a: {"ok": True}, check_git=False, available_providers=["agy"],
            )
            self.assertEqual(r_det["status"], "completed")
            self.assertFalse(r_det["llm_invoked"])

            def rev_fails(agent, prompt, root, timeout_s):
                if "Independently critique" in prompt:
                    return 1, "", "quota exhausted"
                return 0, "Primary output.", ""
            (p / "b.json").write_text(json.dumps({"objectives": [
                {"id": "obj-unrev", "status": "pending", "agent": "agy", "risk": "medium", "prompt": "review me"},
            ]}))
            r_un = adl.tick(
                repo_root=p, state_path=p / "s.json", backlog_path=p / "b.json", lock_path=p / "l.lock",
                receipts_dir=p / "r", memory_db_path=mem_db, agent_runner=rev_fails, notify_fn=lambda *a: {"ok": True}, check_git=False, available_providers=["agy", "codex"],
            )
            self.assertEqual(r_un["status"], "completed_unreviewed")

    def test_strict_review_parsing_failover_independence_and_swarm_reverify(self):
        # String "false" MUST NOT coerce to True
        self.assertFalse(adl._parse_semantic_review('{"agrees": "false", "summary": "bad"}')["valid"])
        self.assertFalse(adl._parse_semantic_review('{"agrees": false, "summary": "bad"}')["valid"])  # missing disagreement
        self.assertTrue(adl._parse_semantic_review('{"agrees": false, "disagreement": "race", "summary": "bad"}')["valid"])

        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            mem_db = p / "mem.sqlite"
            # After codex fails over to agy, agy MUST NOT review itself -> COMPLETED_UNREVIEWED
            def fo_run(agent, prompt, root, timeout_s):
                if agent == "codex":
                    return 0, "sandbox blocked repository command", ""
                return 0, "agy fallback output", ""
            (p / "b.json").write_text(json.dumps({"objectives": [
                {"id": "obj-fo-indep", "status": "pending", "agent": "codex", "risk": "medium", "prompt": "check"},
            ]}))
            rf = adl.tick(
                repo_root=p, state_path=p / "s.json", backlog_path=p / "b.json", lock_path=p / "l.lock",
                receipts_dir=p / "r", memory_db_path=mem_db, agent_runner=fo_run, notify_fn=lambda *a: {"ok": True}, check_git=False, available_providers=["agy", "codex"],
            )
            self.assertEqual(rf["status"], "completed_unreviewed")
            self.assertEqual(rf["receipt"]["peer_review"]["error"], "no_independent_reviewer_after_failover")

            # Swarm revision re-verification -> COMPLETED_PEER_AGREED (reward 0.25, NOT 1.0!)
            rev_calls = {"n": 0}
            def swarm_run(agent, prompt, root, timeout_s):
                if "Independently critique" in prompt:
                    rev_calls["n"] += 1
                    if rev_calls["n"] == 1:
                        return 0, json.dumps({"agrees": False, "disagreement": "missing lock", "summary": "fix race"}), ""
                    return 0, json.dumps({"agrees": True, "summary": "revision addresses lock"}), ""
                return 0, "revised answer with lock", ""
            (p / "b.json").write_text(json.dumps({"objectives": [
                {"id": "obj-sw", "status": "pending", "agent": "agy", "disputed": True, "prompt": "design lock"},
            ]}))
            rs = adl.tick(
                repo_root=p, state_path=p / "s.json", backlog_path=p / "b.json", lock_path=p / "l.lock",
                receipts_dir=p / "r", memory_db_path=mem_db, agent_runner=swarm_run, notify_fn=lambda *a: {"ok": True}, check_git=False, available_providers=["agy", "codex", "claude"],
            )
            self.assertEqual(rs["status"], "completed_peer_agreed")
            self.assertEqual(rev_calls["n"], 2)
            import sqlite3
            con = sqlite3.connect(str(mem_db))
            rew = con.execute("SELECT reward FROM episodic_lessons WHERE source_task_id=?", (rs["receipt"]["session_id"],)).fetchone()[0]
            con.close()
            self.assertEqual(rew, 0.25)

    def test_set_paused_responsive_while_tick_lock_held(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            lp = p / "l.lock"
            with open(lp, "a+") as held:
                fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                res = adl.set_paused(True, state_path=p / "s.json", lock_path=lp)
                self.assertTrue(res["paused"])

    def test_notify_discord_suppressed_under_unittest(self):
        out = adl._notify_discord("blocker", "should-not-send", "test message")
        self.assertEqual(out, {"ok": False, "suppressed": "test_env"})

    def test_concurrent_pause_during_tick_preserved(self):
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            state_p, backlog_p, lock_p = p / "s.json", p / "b.json", p / "l.lock"
            backlog_p.write_text(json.dumps({"objectives": [
                {"id": "obj-pause-race", "status": "pending", "agent": "agy", "prompt": "do work"},
            ]}))
            pause_err = []

            def fake_run(agent, prompt, root, timeout_s):
                def pause_from_other_thread():
                    try:
                        res = adl.set_paused(True, state_path=state_p, lock_path=lock_p)
                        self.assertTrue(res["paused"])
                    except Exception as exc:
                        pause_err.append(exc)
                t = threading.Thread(target=pause_from_other_thread)
                t.start()
                t.join(timeout=5)
                return 0, "work done", ""

            r = adl.tick(
                repo_root=p, state_path=state_p, backlog_path=backlog_p, lock_path=lock_p,
                receipts_dir=p / "r", memory_db_path=p / "mem.sqlite",
                agent_runner=fake_run, notify_fn=lambda *a: {"ok": True},
                check_git=False, enable_replan=False, available_providers=["agy"],
            )
            self.assertEqual(pause_err, [])
            self.assertEqual(r["status"], "completed")
            final_state = json.loads(state_p.read_text())
            self.assertTrue(final_state["paused"])
            self.assertEqual(len(final_state["sessions"]), 1)

    def test_concurrent_pause_during_replan_preserved_and_stops_execution(self):
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            state_p, backlog_p, lock_p = p / "s.json", p / "b.json", p / "l.lock"
            calls = []

            def fake_run(agent, prompt, root, timeout_s):
                calls.append(prompt)
                if "goal-driven replanner" in prompt:
                    t = threading.Thread(target=lambda: adl.set_paused(True, state_path=state_p, lock_path=lock_p))
                    t.start()
                    t.join(timeout=5)
                    return 0, json.dumps({
                        "has_work": True,
                        "id": "auto-paused-next",
                        "agent": "agy",
                        "rationale": "valid next step",
                        "prompt": "Perform a safe read-only audit of unit test coverage.",
                        "notify_on_complete": False,
                    }), ""
                raise AssertionError("replanned objective must NOT execute after concurrent pause")

            r = adl.tick(
                repo_root=p, state_path=state_p, backlog_path=backlog_p, lock_path=lock_p,
                receipts_dir=p / "r", memory_db_path=p / "mem.sqlite",
                agent_runner=fake_run, notify_fn=lambda *a: {"ok": True},
                check_git=False, enable_replan=True, available_providers=["agy"],
            )
            self.assertEqual(r["status"], "dormant_paused")
            self.assertEqual(r["replanned_objective"], "auto-paused-next")
            self.assertEqual(len(calls), 1)
            self.assertTrue(json.loads(state_p.read_text())["paused"])
            bl = json.loads(backlog_p.read_text())
            self.assertEqual([o["id"] for o in bl["objectives"]], ["auto-paused-next"])

    def test_concurrent_cancel_during_tick_preserved(self):
        import threading
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            state_p, backlog_p, lock_p = p / "s.json", p / "b.json", p / "l.lock"
            backlog_p.write_text(json.dumps({"objectives": [
                {"id": "obj-1", "status": "pending", "agent": "agy", "prompt": "first"},
                {"id": "obj-2", "status": "pending", "agent": "agy", "prompt": "second"},
            ]}))
            cancel_results = {}

            def fake_run(agent, prompt, root, timeout_s):
                def cancel_both():
                    cancel_results["obj-2"] = adl.cancel_objective("obj-2", backlog_path=backlog_p, lock_path=lock_p)
                    cancel_results["obj-1"] = adl.cancel_objective("obj-1", backlog_path=backlog_p, lock_path=lock_p)
                    # Also simulate an external objective added mid-tick
                    with adl._ctl_lock(lock_p):
                        bl = adl._read_json(backlog_p, {"objectives": []})
                        bl["objectives"].append({"id": "obj-3", "status": "pending", "agent": "agy", "prompt": "added externally"})
                        adl._write_json(backlog_p, bl)
                t = threading.Thread(target=cancel_both)
                t.start()
                t.join(timeout=5)
                return 0, "done", ""

            adl.tick(
                repo_root=p, state_path=state_p, backlog_path=backlog_p, lock_path=lock_p,
                receipts_dir=p / "r", memory_db_path=p / "mem.sqlite",
                agent_runner=fake_run, notify_fn=lambda *a: {"ok": True},
                check_git=False, enable_replan=False, available_providers=["agy"],
            )
            self.assertTrue(cancel_results["obj-2"]["ok"])
            self.assertTrue(cancel_results["obj-1"]["ok"])
            final_bl = json.loads(backlog_p.read_text())
            by_id = {o["id"]: o for o in final_bl["objectives"]}
            self.assertEqual(by_id["obj-1"]["status"], "canceled")
            self.assertEqual(by_id["obj-2"]["status"], "canceled")
            self.assertEqual(by_id["obj-3"]["status"], "pending")

    def test_atomic_write_json_unique_temp_files_and_concurrent_writes(self):
        import threading
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            p = pathlib.Path(tmp)
            target = p / "state.json"
            created_tmps = []
            tmp_lock = threading.Lock()
            orig_mkstemp = tempfile.mkstemp

            def tracking_mkstemp(*args, **kwargs):
                fd, name = orig_mkstemp(*args, **kwargs)
                with tmp_lock:
                    created_tmps.append(name)
                return fd, name

            errors = []
            barrier = threading.Barrier(8)

            def writer(i):
                try:
                    barrier.wait()
                    for j in range(10):
                        adl._write_json(target, {"worker": i, "iter": j})
                except Exception as exc:
                    errors.append(exc)

            with mock.patch("autonomous_dev_loop.tempfile.mkstemp", side_effect=tracking_mkstemp):
                threads = [threading.Thread(target=writer, args=(i,)) for i in range(8)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()

            self.assertEqual(errors, [])
            self.assertEqual(len(created_tmps), 80)
            self.assertEqual(len(set(created_tmps)), 80)  # every write used a unique temp path
            # Target file is valid JSON and no leftover .tmp files exist
            final_data = json.loads(target.read_text(encoding="utf-8"))
            self.assertIn("worker", final_data)
            self.assertEqual(list(p.glob("*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
