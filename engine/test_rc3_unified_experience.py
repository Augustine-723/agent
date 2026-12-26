"""RC3 Unified Autonomous Experience acceptance tests (P0-1 through P0-4)."""
import ast
import json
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

    def workspace(self, project_id):
        return {
            "projects": [{"project_id": project_id}],
            "tasks": [t for t in self.tasks if t.get("project_id", project_id) == project_id],
        }

    def control(self, project_id, task_id, op):
        self.controls.append((project_id, task_id, op))
        return op.upper()

    def deliverables(self, project_id):
        return list(self.delivs)

    def submit(self, project_id, instruction, **kwargs):
        tid = f"t-{len(self.tasks) + 1}"
        self.tasks.append({"task_id": tid, "project_id": project_id or "system-inspection", "state": "QUEUED"})
        return tid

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

    def test_p0_1_web_to_discord_sync_watermark_and_dedup(self):
        watcher = dc.SQLiteWatchedTasks(self.db)
        rt = _FakeRuntime(tasks=[{"task_id": "old-web-1", "project_id": "system-inspection", "created_at": 100}])
        # First sync sets watermark=200 and ignores historical task old-web-1
        added0 = dlb.sync_web_tasks_to_watcher(watcher, rt, "chan-1", now_ts=200)
        self.assertEqual(added0, 0)
        self.assertIsNone(watcher.get_task("old-web-1"))
        # New Web-originated task after watermark is automatically watched
        rt.tasks.append({"task_id": "new-web-2", "project_id": "system-inspection", "created_at": 250})
        added1 = dlb.sync_web_tasks_to_watcher(watcher, rt, "chan-1", now_ts=260)
        self.assertEqual(added1, 1)
        self.assertIsNotNone(watcher.get_task("new-web-2"))
        # Re-sync does not duplicate
        added2 = dlb.sync_web_tasks_to_watcher(watcher, rt, "chan-1", now_ts=270)
        self.assertEqual(added2, 0)
        # Same-second tie & late-visible task within overlap window IS captured idempotently (Codex fix)
        rt.tasks.append({"task_id": "new-web-3-tie", "project_id": "system-inspection", "created_at": 250})
        rt.tasks.append({"task_id": "new-web-4-late", "project_id": "system-inspection", "created_at": 220})
        added3 = dlb.sync_web_tasks_to_watcher(watcher, rt, "chan-1", now_ts=280)
        self.assertEqual(added3, 2)
        self.assertIsNotNone(watcher.get_task("new-web-3-tie"))
        self.assertIsNotNone(watcher.get_task("new-web-4-late"))

    def test_p0_2_run_listener_passes_classifier_and_on_message_forwards_reference(self):
        src = (Path(__file__).resolve().parent / "discord_live_bot.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        run_fn = next(n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "run_listener")
        found_classifier_kw = False
        found_watched_kw = False
        found_ref_kw = False
        for node in ast.walk(run_fn):
            if isinstance(node, ast.Call):
                for kw in node.keywords:
                    if kw.arg == "classifier":
                        found_classifier_kw = True
                    if kw.arg == "watched_tasks":
                        found_watched_kw = True
                    if kw.arg == "reply_to_message_id":
                        found_ref_kw = True
        self.assertTrue(found_classifier_kw, "run_listener must pass classifier= to DiscordCompanion")
        self.assertTrue(found_watched_kw, "run_listener must pass watched_tasks= to DiscordCompanion")
        self.assertTrue(found_ref_kw, "on_message must forward reply_to_message_id= to handle_message")

    def test_p0_3_contextual_control_and_restart_safe_reply_resolution(self):
        watcher = dc.SQLiteWatchedTasks(self.db)
        watcher.watch("task-a", "proj-1", "chan-1", reply_message_id="msg-100", now_ts=100)
        watcher.record_message_task("bot-msg-200", "task-a", "proj-1", now_ts=101)
        # Reopen fresh watcher instance to verify restart safety
        watcher2 = dc.SQLiteWatchedTasks(self.db)
        rt = _FakeRuntime(
            tasks=[{"task_id": "task-a", "project_id": "proj-1", "state": "COMPLETED", "summary": "GPU temp normal"}],
            deliverables=[{"name": "health_report.md"}],
        )
        comp = dc.DiscordCompanion(self.cfg, runtime_mod=rt, watched_tasks=watcher2)

        # Pause must NEVER convert to cancel
        r_pause = comp.handle_message(
            user_id="owner-1", channel_id="chan-1", text="那個先停", reply_to_message_id="bot-msg-200"
        )
        self.assertTrue(r_pause["ok"])
        self.assertEqual(r_pause["action"], "pause")
        self.assertEqual(rt.controls[-1], ("proj-1", "task-a", "pause"))

        # Resume
        r_res = comp.handle_message(
            user_id="owner-1", channel_id="chan-1", text="繼續剛剛的", reply_to_message_id="bot-msg-200"
        )
        self.assertTrue(r_res["ok"])
        self.assertEqual(r_res["action"], "resume")
        self.assertEqual(rt.controls[-1], ("proj-1", "task-a", "resume"))

        # Explain result
        r_exp = comp.handle_message(
            user_id="owner-1", channel_id="chan-1", text="這個結果為什麼會這樣", reply_to_message_id="bot-msg-200"
        )
        self.assertTrue(r_exp["ok"])
        self.assertEqual(r_exp["action"], "explain_result")
        self.assertIn("GPU temp normal", r_exp["reply"])

        # Full report
        r_rep = comp.handle_message(
            user_id="owner-1", channel_id="chan-1", text="把完整報告給我", reply_to_message_id="bot-msg-200"
        )
        self.assertTrue(r_rep["ok"])
        self.assertEqual(r_rep["action"], "full_report")
        self.assertEqual(r_rep["artifacts"], ["health_report.md"])

        # Ambiguous multiple active tasks without reply_to_message_id -> fails closed
        watcher2.watch("task-b", "proj-1", "chan-1", reply_message_id="msg-300", now_ts=150)
        r_amb = comp.handle_message(user_id="owner-1", channel_id="chan-1", text="那個先停")
        self.assertFalse(r_amb["ok"])
        self.assertIn("ambiguous_multiple_active", r_amb["error"])

    def test_p0_4_autodev_control_without_autonomous_dev_loop_module(self):
        # Verify RC3 intentionally does not require autonomous_dev_loop.py
        self.assertFalse((Path(__file__).resolve().parent / "autonomous_dev_loop.py").exists())
        comp = dc.DiscordCompanion(self.cfg, runtime_mod=_FakeRuntime())
        ad_dir = self.tmp / "autodev"
        r1 = comp._autodev_control("status", state_dir=ad_dir)
        self.assertTrue(r1["ok"])
        self.assertIn("待命中", r1["reply"])
        r2 = comp._autodev_control("pause", state_dir=ad_dir)
        self.assertTrue(r2["ok"])
        self.assertTrue(json.loads((ad_dir / "autodev_state.json").read_text())["paused"])
        r3 = comp._autodev_control("resume", state_dir=ad_dir)
        self.assertTrue(r3["ok"])
        self.assertFalse(json.loads((ad_dir / "autodev_state.json").read_text())["paused"])


if __name__ == "__main__":
    unittest.main()
