"""RC3 Unified Autonomous Experience acceptance tests (real contracts, P0-1 through P0-4)."""
import ast
import fcntl
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discord_companion as dc
import discord_live_bot as dlb


class _FakeRuntime:
    def __init__(self, tasks=None, deliverables=None):
        self.tasks = list(tasks or [])
        self.delivs = list(deliverables or [])
        self.controls = []

    def workspace(self, project_id, *, after_seq=None, limit=40):
        rows = [t for t in self.tasks if t.get("project_id", project_id) == project_id]
        if after_seq is not None:
            rows = [t for t in rows if int(t.get("task_seq", 0)) > int(after_seq)]
            rows.sort(key=lambda t: int(t.get("task_seq", 0)))
        else:
            rows.sort(key=lambda t: int(t.get("task_seq", 0)), reverse=True)
        return {"projects": [{"project_id": project_id}], "tasks": rows[:limit]}

    def control(self, project_id, task_id, op):
        self.controls.append((project_id, task_id, op))
        for t in self.tasks:
            if t.get("task_id") == task_id:
                t["state"] = "PAUSED" if op == "pause" else "QUEUED"
        return op.upper()

    def deliverables(self, project_id):
        return list(self.delivs)

    def _safe_deliverable_name(self, name):
        return not str(name).startswith(".")


class TestRC3UnifiedExperience(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.db = self.tmp / "companion.sqlite"
        self.cfg = dc.DiscordAuthConfig(
            owner_user_ids=frozenset({"owner-1"}),
            allowed_channel_ids=frozenset({"chan-1"}),
            approval_secret="test-secret-key",
            allow_dm=False,
            default_project_id="system-inspection",
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_p0_1_real_runtime19_sql_projection_and_pagination_over_40(self):
        # Use REAL studio/runtime19 SQLite — NO fake created_at/updated_at!
        state_dir = self.tmp / "rt_state"
        state_dir.mkdir()
        import studio
        orig_root = studio.ROOT
        studio.ROOT = state_dir
        try:
            import runtime19
            pid = runtime19.project("rc3-sync", "RC3 Sync", "Verify real task_seq discovery")
            # Insert 2 historical tasks BEFORE initial companion activation
            h1 = runtime19.submit(pid, "historical 1", request_id="hist-1")
            h2 = runtime19.submit(pid, "historical 2", request_id="hist-2")

            watcher = dc.SQLiteWatchedTasks(self.db)
            # Initial activation registers ZERO pre-existing tasks (no overlap replay!)
            added0 = dlb.sync_web_tasks_to_watcher(watcher, runtime19, "chan-1", project_ids=(pid,), page_size=20)
            self.assertEqual(added0, 0)
            self.assertIsNone(watcher.get_task(h1))
            self.assertIsNone(watcher.get_task(h2))

            # Verify real workspace() rows have task_seq and NO created_at/updated_at
            ws_check = runtime19.workspace(pid)
            self.assertIn("task_seq", ws_check["tasks"][0])
            self.assertNotIn("created_at", ws_check["tasks"][0])

            # Insert 45 NEW tasks (>40 LIMIT)
            new_ids = [runtime19.submit(pid, f"new task {i}", request_id=f"new-{i}") for i in range(45)]
            added1 = dlb.sync_web_tasks_to_watcher(watcher, runtime19, "chan-1", project_ids=(pid,), page_size=20)
            self.assertEqual(added1, 45)
            for nid in new_ids:
                self.assertIsNotNone(watcher.get_task(nid))

            # Restart watcher & re-sync -> 0 duplicates
            watcher2 = dc.SQLiteWatchedTasks(self.db)
            added2 = dlb.sync_web_tasks_to_watcher(watcher2, runtime19, "chan-1", project_ids=(pid,), page_size=20)
            self.assertEqual(added2, 0)
        finally:
            studio.ROOT = orig_root

    def test_p0_2_semantic_control_safety_and_state_verification(self):
        watcher = dc.SQLiteWatchedTasks(self.db)
        watcher.watch("task-a", "proj-1", "chan-1", reply_message_id="msg-100", now_ts=100)
        watcher.record_message_task("bot-msg-200", "task-a", "proj-1", now_ts=101)
        rt = _FakeRuntime(tasks=[{"task_id": "task-a", "project_id": "proj-1", "state": "RUNNING", "task_seq": 1}])
        comp = dc.DiscordCompanion(self.cfg, runtime_mod=rt, watched_tasks=watcher)

        # Exact review repro 1: "Don't pause it" must NOT pause
        r_en_neg = comp.handle_message(
            user_id="owner-1", channel_id="chan-1", text="Don't pause it", reply_to_message_id="bot-msg-200"
        )
        self.assertEqual(r_en_neg["action"], "no_op_negated")
        self.assertEqual(rt.controls, [])

        # Exact review repro 2: "不要先停，讓它繼續跑" must NOT pause
        r_zh_neg = comp.handle_message(
            user_id="owner-1", channel_id="chan-1", text="不要先停，讓它繼續跑", reply_to_message_id="bot-msg-200"
        )
        self.assertNotEqual(r_zh_neg.get("action"), "pause")
        self.assertNotIn(("proj-1", "task-a", "pause"), rt.controls)

        # Affirmative pause verifies actual persisted PAUSED state
        r_pause = comp.handle_message(
            user_id="owner-1", channel_id="chan-1", text="那個先停", reply_to_message_id="bot-msg-200"
        )
        self.assertTrue(r_pause["ok"])
        self.assertEqual(r_pause["action"], "pause")
        self.assertEqual(r_pause["actual_state"], "PAUSED")

        # Affirmative resume verifies actual resumed state
        r_res = comp.handle_message(
            user_id="owner-1", channel_id="chan-1", text="繼續剛剛的", reply_to_message_id="bot-msg-200"
        )
        self.assertTrue(r_res["ok"])
        self.assertEqual(r_res["action"], "resume")
        self.assertEqual(r_res["actual_state"], "QUEUED")

    def test_p0_3_task_scoped_artifacts_and_redacted_explanations(self):
        watcher = dc.SQLiteWatchedTasks(self.db)
        watcher.watch("task-a", "proj-1", "chan-1", reply_message_id="msg-100", now_ts=100)
        watcher.record_message_task("bot-msg-200", "task-a", "proj-1", now_ts=101)
        rt = _FakeRuntime(
            tasks=[
                {
                    "task_id": "task-a",
                    "project_id": "proj-1",
                    "state": "COMPLETED",
                    "task_seq": 1,
                    "expected_artifacts": '["report_task_a.md"]',
                    "summary": "Done with token=sk-1234567890abcdef1234567890 ok",
                }
            ],
            deliverables=[
                {"name": "report_task_a.md"},
                {"name": "other_task_b.md"},
            ],
        )
        comp = dc.DiscordCompanion(self.cfg, runtime_mod=rt, watched_tasks=watcher)

        # Redaction on contextual explanation
        r_exp = comp.handle_message(
            user_id="owner-1", channel_id="chan-1", text="這個結果為什麼會這樣", reply_to_message_id="bot-msg-200"
        )
        self.assertTrue(r_exp["ok"])
        self.assertNotIn("sk-1234567890abcdef1234567890", r_exp["reply"])
        self.assertIn("[REDACTED]", r_exp["reply"])

        # Task-scoped artifacts (must NOT include other_task_b.md!)
        r_rep = comp.handle_message(
            user_id="owner-1", channel_id="chan-1", text="把完整報告給我", reply_to_message_id="bot-msg-200"
        )
        self.assertTrue(r_rep["ok"])
        self.assertEqual(r_rep["artifacts"], ["report_task_a.md"])
        self.assertTrue(r_rep["deliver_attachments"])

    def test_p0_4_autodev_uses_ctl_lock_while_execution_lock_held_and_handles_bad_json(self):
        comp = dc.DiscordCompanion(self.cfg, runtime_mod=_FakeRuntime())
        ad_dir = self.tmp / "autodev"
        ad_dir.mkdir()
        # Simulate malformed JSON
        (ad_dir / "autodev_state.json").write_text("{corrupt json", encoding="utf-8")
        (ad_dir / "autodev_backlog.json").write_text("[]", encoding="utf-8")
        # Hold autodev.lock EXCLUSIVELY (simulating an active long-running autodev tick!)
        with open(ad_dir / "autodev.lock", "a+") as exec_lf:
            fcntl.flock(exec_lf.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                # Must stay responsive using autodev_ctl.lock!
                r_st = comp._autodev_control("status", state_dir=ad_dir)
                self.assertTrue(r_st["ok"])
                r_p = comp._autodev_control("pause", state_dir=ad_dir)
                self.assertTrue(r_p["ok"])
                self.assertTrue(json.loads((ad_dir / "autodev_state.json").read_text())["paused"])
                r_r = comp._autodev_control("resume", state_dir=ad_dir)
                self.assertTrue(r_r["ok"])
                self.assertFalse(json.loads((ad_dir / "autodev_state.json").read_text())["paused"])
            finally:
                fcntl.flock(exec_lf.fileno(), fcntl.LOCK_UN)

    def test_run_listener_ast_wires_classifier_and_reference(self):
        src = (Path(__file__).resolve().parent / "discord_live_bot.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        run_fn = next(n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "run_listener")
        kws = {kw.arg for node in ast.walk(run_fn) if isinstance(node, ast.Call) for kw in node.keywords}
        self.assertIn("classifier", kws)
        self.assertIn("watched_tasks", kws)
        self.assertIn("reply_to_message_id", kws)


if __name__ == "__main__":
    unittest.main()
