"""P1 Contract-fidelity regression tests exposing real-vs-double mismatches in RC3 6889622.

These tests exercise:
  1. Real runtime19.api() / loopback HTTP contract via HttpRuntimeClient (no fake workspace kwargs!)
  2. get_task lookup for a task aged out past the 40-row recent window
  3. New project discovered AFTER initial activation (must NOT skip its first tasks!)
  4. Conflicting task_id artifact ownership rejection + no filename substring matching
  5. Exact review negation/conflict repro: "先不要讓它繼續跑，也不要停其他任務" on PAUSED task
"""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discord_companion as dc
import discord_live_bot as dlb


class TestRC3ContractFidelity(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.db = self.tmp / "companion.sqlite"
        self.state_dir = self.tmp / "rt_state"
        self.state_dir.mkdir()
        import studio
        self._orig_root = studio.ROOT
        studio.ROOT = self.state_dir
        import runtime19
        self.rt_mod = runtime19
        self.srv = None

    def tearDown(self):
        if self.srv is not None:
            self.srv.shutdown()
            self.srv.server_close()
        import studio
        studio.ROOT = self._orig_root
        self._tmp.cleanup()

    def _start_loopback_api(self):
        rt_mod = self.rt_mod

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                try:
                    ans = rt_mod.api(payload)
                    body = json.dumps({"answer": ans}).encode("utf-8")
                    code = 200
                except Exception as exc:
                    body = json.dumps({"error": str(exc)}).encode("utf-8")
                    code = 400
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

        self.srv = HTTPServer(("127.0.0.1", 0), Handler)
        port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        return dlb.HttpRuntimeClient(base_url=f"http://127.0.0.1:{port}")

    def test_http_client_paginates_over_40_and_get_task_outside_window(self):
        client = self._start_loopback_api()
        pid = self.rt_mod.project("cf-http", "Contract Fidelity HTTP", "Verify HttpRuntimeClient")
        watcher = dc.SQLiteWatchedTasks(self.db)
        # Initial activation registers 0 existing tasks
        self.assertEqual(dlb.sync_web_tasks_to_watcher(watcher, client, "chan-1", project_ids=(pid,)), 0)
        # Submit 45 new tasks (>40 LIMIT)
        ids = [self.rt_mod.submit(pid, f"task {i}", request_id=f"cf-{i}") for i in range(45)]
        added = dlb.sync_web_tasks_to_watcher(watcher, client, "chan-1", project_ids=(pid,))
        self.assertEqual(added, 45, f"expected 45 via HttpRuntimeClient, got {added}")
        # Oldest task (aged out past 40-row recent window) must still resolve via client.get_task()
        old_row = client.get_task(pid, ids[0])
        self.assertIsNotNone(old_row, "client.get_task() must resolve tasks outside recent 40-row window")
        self.assertEqual(old_row.get("task_id"), ids[0])

    def test_new_project_created_after_initial_activation_keeps_first_tasks(self):
        client = self._start_loopback_api()
        p0 = self.rt_mod.project("system-inspection", "System Inspection", "Base project")
        watcher = dc.SQLiteWatchedTasks(self.db)
        self.assertEqual(dlb.sync_web_tasks_to_watcher(watcher, client, "chan-1", project_ids=(p0,)), 0)
        # Brand-new project created AFTER initial activation
        p_new = self.rt_mod.project("cf-new-proj", "New Project", "Created post-activation")
        t_first = self.rt_mod.submit(p_new, "very first task", request_id="first-1")
        added = dlb.sync_web_tasks_to_watcher(watcher, client, "chan-1", project_ids=(p0,))
        self.assertGreaterEqual(added, 1)
        self.assertIsNotNone(watcher.get_task(t_first), "first task in post-activation new project must NOT be dropped")

    def test_conflicting_task_id_artifact_rejected_and_no_substring_match(self):
        cfg = dc.DiscordAuthConfig(
            owner_user_ids=frozenset({"owner-1"}),
            allowed_channel_ids=frozenset({"chan-1"}),
            approval_secret="test-secret-key",
            allow_dm=False,
            default_project_id="system-inspection",
        )
        comp = dc.DiscordCompanion(cfg)
        task_a = {"task_id": "t-1", "expected_artifacts": '["report.md"]', "result": {}}
        delivs = [
            # Same filename "report.md", but OWNED by conflicting task_id "t-2"!
            {"name": "report.md", "task_id": "t-2"},
            # Filename substring collision: "t-1" is inside "t-10_summary.md"!
            {"name": "t-10_summary.md"},
        ]
        scoped = comp._task_scoped_artifacts(task_a, delivs)
        self.assertEqual(scoped, [], f"must reject conflicting task_id and substring collisions, got {scoped}")

    def test_conflicting_negated_chinese_clause_must_not_resume_paused_task(self):
        cfg = dc.DiscordAuthConfig(
            owner_user_ids=frozenset({"owner-1"}),
            allowed_channel_ids=frozenset({"chan-1"}),
            approval_secret="test-secret-key",
            allow_dm=False,
            default_project_id="system-inspection",
        )
        watcher = dc.SQLiteWatchedTasks(self.db)
        watcher.watch("task-p", "proj-1", "chan-1", reply_message_id="m-1", now_ts=100)
        watcher.record_message_task("bot-p", "task-p", "proj-1", now_ts=101)
        calls = []

        class _PausedRT:
            def workspace(self, pid, **kw):
                return {"tasks": [{"task_id": "task-p", "state": "PAUSED", "task_seq": 1}]}

            def control(self, pid, tid, op):
                calls.append((pid, tid, op))
                return "QUEUED"

            def _safe_deliverable_name(self, name):
                return True

        comp = dc.DiscordCompanion(cfg, runtime_mod=_PausedRT(), watched_tasks=watcher)
        res = comp.handle_message(
            user_id="owner-1",
            channel_id="chan-1",
            text="先不要讓它繼續跑，也不要停其他任務",
            reply_to_message_id="bot-p",
        )
        self.assertEqual(calls, [], f"must NOT change state on conflicting negated instruction; got {calls} / {res}")


if __name__ == "__main__":
    unittest.main()
