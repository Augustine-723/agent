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

    def test_immutable_task_bound_same_filename_artifacts(self):
        pid = self.rt_mod.project("cf-art", "Artifact Identity", "Same filename isolation")
        src_a = self.tmp / "a" / "report.md"
        src_b = self.tmp / "b" / "report.md"
        src_a.parent.mkdir(parents=True, exist_ok=True)
        src_b.parent.mkdir(parents=True, exist_ok=True)
        src_a.write_text("CONTENT-A", encoding="utf-8")
        src_b.write_text("CONTENT-B", encoding="utf-8")

        reg_a = self.rt_mod.register_deliverable(pid, str(src_a), task_id="task-A")
        self.assertEqual(reg_a["task_id"], "task-A")
        self.assertEqual(reg_a["version"], 1)

        reg_b = self.rt_mod.register_deliverable(pid, str(src_b), task_id="task-B")
        self.assertEqual(reg_b["task_id"], "task-B")
        self.assertEqual(reg_b["version"], 1)

        # Request Task A again AFTER Task B registered report.md -> MUST still be CONTENT-A!
        got_a = self.rt_mod.deliverable(pid, "report.md", task_id="task-A", expected_sha256=reg_a["sha256"])
        got_b = self.rt_mod.deliverable(pid, "report.md", task_id="task-B", expected_sha256=reg_b["sha256"])
        self.assertEqual(got_a["content"], "CONTENT-A")
        self.assertEqual(got_b["content"], "CONTENT-B")

        list_a = self.rt_mod.deliverables(pid, task_id="task-A")
        self.assertEqual(len(list_a), 1)
        self.assertEqual(list_a[0]["task_id"], "task-A")
        self.assertEqual(list_a[0]["sha256"], reg_a["sha256"])

    def test_init_outage_and_partial_failure_no_historical_replay(self):
        watcher = dc.SQLiteWatchedTasks(self.db)

        class _FlakyRT:
            def __init__(self):
                self.down = True
                self.fail_b = True

            def workspace(self, pid, *, after_seq=None, limit=40):
                if self.down:
                    raise RuntimeError("runtime unreachable")
                if pid == "proj-b" and self.fail_b:
                    raise RuntimeError("proj-b temporarily unavailable")
                total = 48 if pid == "proj-a" else 46
                rows = [{"task_id": f"{pid}-t-{i}", "task_seq": i} for i in range(1, total + 1)]
                if after_seq is not None:
                    rows = [r for r in rows if r["task_seq"] > after_seq]
                return {"projects": [{"project_id": "proj-a"}, {"project_id": "proj-b"}], "tasks": rows[:limit]}

        rt = _FlakyRT()
        # 1. Full outage during initial sync -> 0 registered, NOT marked initialized
        self.assertEqual(dlb.sync_web_tasks_to_watcher(watcher, rt, "chan-1", project_ids=("proj-a",)), 0)
        self.assertIsNone(watcher.get_meta("web_sync_initialized:chan-1"))

        # 2. Recovery with partial outage (proj-a OK, proj-b fails) -> 0 historical tasks registered!
        rt.down = False
        self.assertEqual(dlb.sync_web_tasks_to_watcher(watcher, rt, "chan-1", project_ids=("proj-a",)), 0)
        self.assertIsNone(watcher.get_meta("web_sync_initialized:chan-1"))

        # 3. proj-b recovers -> snapshots high-water mark (0 historical replay of 46 tasks!)
        rt.fail_b = False
        self.assertEqual(dlb.sync_web_tasks_to_watcher(watcher, rt, "chan-1", project_ids=("proj-a",)), 0)
        self.assertEqual(watcher.get_meta("web_sync_initialized:chan-1"), "1")

    def test_contextual_get_task_beyond_40_and_completed_pause_truthful(self):
        cfg = dc.DiscordAuthConfig(
            owner_user_ids=frozenset({"owner-1"}),
            allowed_channel_ids=frozenset({"chan-1"}),
            approval_secret="test-secret-key",
            allow_dm=False,
            default_project_id="system-inspection",
        )
        watcher = dc.SQLiteWatchedTasks(self.db)
        watcher.watch("old-task-1", "proj-x", "chan-1", reply_message_id="m-old", now_ts=100)
        watcher.record_message_task("bot-old", "old-task-1", "proj-x", now_ts=101)

        class _AgedRT:
            def workspace(self, pid, **kw):
                # Recent 40-row window does NOT contain old-task-1
                return {"tasks": [{"task_id": f"newer-{i}", "state": "QUEUED"} for i in range(40)]}

            def get_task(self, pid, tid):
                if tid == "old-task-1":
                    return {"task_id": "old-task-1", "state": "COMPLETED", "result": {"summary": "All checks passed"}}
                return None

            def control(self, pid, tid, op):
                raise RuntimeError("cannot pause completed task")

            def _safe_deliverable_name(self, name):
                return True

        comp = dc.DiscordCompanion(cfg, runtime_mod=_AgedRT(), watched_tasks=watcher)
        r_exp = comp.handle_message(
            user_id="owner-1", channel_id="chan-1", text="這個結果為什麼會這樣", reply_to_message_id="bot-old"
        )
        self.assertTrue(r_exp["ok"])
        self.assertNotIn("Unknown", r_exp["reply"])
        self.assertIn("All checks passed", r_exp["reply"])

        r_pause = comp.handle_message(
            user_id="owner-1", channel_id="chan-1", text="那個先停", reply_to_message_id="bot-old"
        )
        self.assertFalse(r_pause["ok"])
        self.assertEqual(r_pause["error"], "task_already_completed")
        self.assertNotIn("取消", r_pause["reply"])
        self.assertNotIn("cancel", r_pause["reply"].lower())

    def test_p0_2_concurrent_manifest_registration_no_lost_updates(self):
        pid = self.rt_mod.project("cf-conc", "Concurrent Manifest", "Flock protection")
        n = 6
        bar = threading.Barrier(n)
        results = []
        errors = []

        def worker(i):
            try:
                p = self.tmp / f"w-{i}" / "report.md"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(f"CONTENT-{i}", encoding="utf-8")
                tid = "same-task" if i < 2 else f"task-{i}"
                bar.wait()
                reg = self.rt_mod.register_deliverable(pid, str(p), task_id=tid)
                results.append(reg)
            except Exception as exc:
                errors.append(exc)

        ts = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()

        self.assertEqual(errors, [], f"concurrent registration errors: {errors}")
        self.assertEqual(len(results), n)
        listed = self.rt_mod.deliverables(pid)
        task_bound = [d for d in listed if d.get("task_id") is not None]
        self.assertEqual(len(task_bound), n, f"lost manifest updates: expected {n}, got {len(task_bound)}")
        same_vers = sorted(d["version"] for d in task_bound if d["task_id"] == "same-task")
        self.assertEqual(same_vers, [1, 2], f"same-task version allocation race: {same_vers}")

    def test_p0_1_real_duo_py_staging_http_artifact_identity_with_legacy_collision(self):
        import socket, subprocess, time, urllib.request
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        stage_dir = self.tmp / "duo_stage"
        stage_dir.mkdir(parents=True, exist_ok=True)
        duo_py = Path(__file__).resolve().parent / "Duo.py"
        proc = subprocess.Popen(
            [sys.executable, str(duo_py), "--dev-state", str(stage_dir), "--port", str(port)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            base = f"http://127.0.0.1:{port}"
            client = dlb.HttpRuntimeClient(base_url=base, timeout_s=5.0)
            # Bounded readiness poll against actual Duo.py HTTP server
            ready = False
            deadline = time.time() + 15.0
            while time.time() < deadline:
                if proc.poll() is not None:
                    break
                try:
                    with urllib.request.urlopen(f"{base}/", timeout=2.0) as resp:
                        if resp.status == 200:
                            ready = True
                            break
                except Exception:
                    time.sleep(0.2)
            self.assertTrue(ready, f"isolated Duo.py failed to start on port {port}")

            # Configure isolated project via real HTTP POST /runtime19
            pid = client._call({"action": "project", "project_id": "stage-art", "title": "Stage Art", "goal": "E2E artifact check"})
            # Register Task A, Task B, and a legacy project-level report.md inside staging state
            import studio
            prev_root = studio.ROOT
            studio.ROOT = stage_dir
            try:
                sa = self.tmp / "sa" / "report.md"
                sb = self.tmp / "sb" / "report.md"
                sl = self.tmp / "sl" / "report.md"
                for p, txt in ((sa, "CONTENT-A"), (sb, "CONTENT-B"), (sl, "LEGACY-DATA")):
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(txt, encoding="utf-8")
                reg_a = self.rt_mod.register_deliverable(pid, str(sa), task_id="task-A")
                reg_b = self.rt_mod.register_deliverable(pid, str(sb), task_id="task-B")
                self.rt_mod.register_deliverable(pid, str(sl))  # legacy flat report.md
            finally:
                studio.ROOT = prev_root

            # 1. Generated HTTP download URLs return EXACT task-specific bytes (NOT 404, NOT LEGACY!)
            with urllib.request.urlopen(f"{base}{reg_a['download_url']}", timeout=5.0) as ra:
                self.assertEqual(ra.status, 200)
                self.assertEqual(ra.read(), b"CONTENT-A")
                self.assertEqual(ra.headers.get("X-Artifact-SHA256"), reg_a["sha256"])
            with urllib.request.urlopen(f"{base}{reg_b['download_url']}", timeout=5.0) as rb:
                self.assertEqual(rb.status, 200)
                self.assertEqual(rb.read(), b"CONTENT-B")
                self.assertEqual(rb.headers.get("X-Artifact-SHA256"), reg_b["sha256"])

            # 2. HttpRuntimeClient.fetch_artifact_bytes preserves identity and verifies SHA-256
            got_a = client.fetch_artifact_bytes(
                pid, "report.md", task_id="task-A", version=reg_a["version"], expected_sha256=reg_a["sha256"]
            )
            got_b = client.fetch_artifact_bytes(
                pid, "report.md", task_id="task-B", version=reg_b["version"], expected_sha256=reg_b["sha256"]
            )
            self.assertEqual(got_a, b"CONTENT-A")
            self.assertEqual(got_b, b"CONTENT-B")
            # 3. Mismatched SHA-256 fails closed
            bad = client.fetch_artifact_bytes(
                pid, "report.md", task_id="task-A", version=reg_a["version"], expected_sha256="0" * 64
            )
            self.assertIsNone(bad)

            # 4. Automatic Discord delivery _resolve_artifacts() preserves task_id, version, sha256!
            import asyncio
            files_a, man_a, blk_a = asyncio.run(
                dlb._resolve_artifacts(
                    client, pid,
                    [{"name": "report.md", "task_id": "task-A", "version": reg_a["version"], "sha256": reg_a["sha256"]}],
                    lambda blob, name: (name, blob),
                )
            )
            self.assertIsNone(blk_a, f"unexpected block: {blk_a} / {man_a}")
            self.assertEqual(files_a, [("report.md", b"CONTENT-A")])

            # 5. Filename-only entry with task_id="task-A" MUST still fetch Task A, NOT LEGACY-DATA!
            files_fn, man_fn, blk_fn = asyncio.run(
                dlb._resolve_artifacts(client, pid, ["report.md"], lambda blob, name: (name, blob), task_id="task-A")
            )
            self.assertIsNone(blk_fn, f"unexpected block: {blk_fn} / {man_fn}")
            self.assertEqual(files_fn, [("report.md", b"CONTENT-A")])
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
                proc.wait(timeout=5)
            if proc.stdout:
                proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()

    def test_p0_2_multi_version_artifact_delivers_latest_once_and_allows_historical(self):
        cfg = dc.DiscordAuthConfig(
            owner_user_ids=frozenset({"owner-1"}),
            allowed_channel_ids=frozenset({"chan-1"}),
            approval_secret="test-secret-key",
            allow_dm=False,
            default_project_id="system-inspection",
        )
        comp = dc.DiscordCompanion(cfg)
        task_a = {"task_id": "task-A", "expected_artifacts": '["report.md"]', "result": {}}
        delivs = [
            {"name": "report.md", "task_id": "task-A", "version": 1, "sha256": "aaa"},
            {"name": "report.md", "task_id": "task-A", "version": 2, "sha256": "bbb"},
        ]
        # Default: returns SINGLE latest version (v2) once — NEVER duplicate [v2, v2]!
        latest = comp._select_task_artifacts(task_a, delivs)
        self.assertEqual(len(latest), 1)
        self.assertEqual(latest[0]["version"], 2)
        self.assertEqual(latest[0]["sha256"], "bbb")
        # Explicit historical retrieval: version=1
        hist = comp._select_task_artifacts(task_a, delivs, version=1)
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]["version"], 1)
        self.assertEqual(hist[0]["sha256"], "aaa")


if __name__ == "__main__":
    unittest.main()
