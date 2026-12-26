"""Workstream A round-2 regression tests (written FIRST to fail on 464bbee)."""
import asyncio
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discord_companion as dc
import discord_live_bot as dlb


class TestRC3WorkstreamARound2(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.db = self.tmp / "companion.sqlite"
        self.cfg = dc.DiscordAuthConfig(
            owner_user_ids=frozenset({"owner-1"}),
            allowed_channel_ids=frozenset({"chan-1"}),
            approval_secret="test-secret-key",
            allow_dm=False,
            default_project_id="proj-a",
        )

    def tearDown(self):
        self._tmp.cleanup()

    def test_a1_deliverables_http_503_does_not_mark_delivered_and_recovers(self):
        watcher = dc.SQLiteWatchedTasks(self.db)
        watcher.watch("task-A", "proj-a", "chan-1", reply_message_id="m-1", now_ts=100)
        sent = []

        class _FlakyDelivRT:
            def __init__(self):
                self.deliv_down = True

            def workspace(self, pid):
                return {"tasks": [{"task_id": "task-A", "state": "COMPLETED", "result": {"summary": "done"}}]}

            def deliverables(self, pid, *, task_id=None):
                if self.deliv_down:
                    raise RuntimeError("runtime HTTP 503: Service Unavailable")
                return [{"name": "report.md", "task_id": "task-A", "version": 1, "sha256": None}]

            def fetch_artifact_bytes(self, proj, name, **kw):
                return b"ATTACH-BYTES"

            def _safe_deliverable_name(self, name):
                return True

        rt = _FlakyDelivRT()
        comp = dc.DiscordCompanion(self.cfg, runtime_mod=rt, watched_tasks=watcher)

        async def _send(ch, note, files):
            sent.append((ch, note, files))
            return "msg-1"

        # 1. While deliverables() raises HTTP 503 -> MUST NOT deliver or mark DELIVERED!
        s1 = asyncio.run(dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=comp, send_fn=_send, file_factory=lambda b, n: (n, b)))
        self.assertEqual(s1["delivered"], 0, f"HTTP 503 must NOT deliver empty task; stats={s1}")
        row1 = watcher.get_task("task-A")
        self.assertNotEqual(row1["delivery_state"], dc.DELIVERY_DELIVERED)

        # 2. When deliverables() recovers -> automatically delivers attachment ONCE!
        rt.deliv_down = False
        s2 = asyncio.run(dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=comp, send_fn=_send, file_factory=lambda b, n: (n, b)))
        self.assertEqual(s2["delivered"], 1)
        self.assertEqual(sent[0][2], [("report.md", b"ATTACH-BYTES")])

        # 3. Subsequent tick does NOT duplicate
        s3 = asyncio.run(dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=comp, send_fn=_send, file_factory=lambda b, n: (n, b)))
        self.assertEqual(s3["delivered"], 0)
        self.assertEqual(len(sent), 1)

    def test_a2_partial_result_artifacts_still_blocks_when_registered_file_missing(self):
        watcher = dc.SQLiteWatchedTasks(self.db)
        watcher.watch("task-A", "proj-a", "chan-1", reply_message_id="m-1", now_ts=100)
        sent = []

        class _PartialRT:
            def workspace(self, pid):
                return {"tasks": [{"task_id": "task-A", "state": "COMPLETED", "result": {"artifacts": ["a.md"]}}]}

            def deliverables(self, pid, *, task_id=None):
                return [
                    {"name": "a.md", "task_id": "task-A", "version": 1, "sha256": None},
                    {"name": "b.md", "task_id": "task-A", "version": 1, "sha256": None},
                ]

            def fetch_artifact_bytes(self, proj, name, **kw):
                return b"DATA-A" if name == "a.md" else None  # b.md disappeared from disk!

            def _safe_deliverable_name(self, name):
                return True

        comp = dc.DiscordCompanion(self.cfg, runtime_mod=_PartialRT(), watched_tasks=watcher)

        async def _send(ch, note, files):
            sent.append((ch, note, files))
            return "msg-p"

        st = asyncio.run(dlb.process_pending_deliveries(watcher=watcher, rt=_PartialRT(), comp=comp, send_fn=_send, file_factory=lambda b, n: (n, b)))
        self.assertEqual(st["delivered"], 0)
        self.assertEqual(watcher.get_task("task-A")["delivery_state"], dc.DELIVERY_BLOCKED_ARTIFACT)
        self.assertEqual(sent, [])

    def test_a3_mixed_cjk_english_version_parsing(self):
        comp = dc.DiscordCompanion(self.cfg)
        self.assertEqual(comp._extract_requested_version("把完整報告v1給我"), 1)
        self.assertEqual(comp._extract_requested_version("我要看report v2謝謝"), 2)
        self.assertEqual(comp._extract_requested_version("把第 3 版完整報告給我"), 3)
        self.assertEqual(comp._extract_requested_version("full report version 12"), 12)
        self.assertIsNone(comp._extract_requested_version("把完整報告給我"))

    def test_a4_conflicting_sha256_same_version_rejected_order_independently(self):
        class _RT:
            def _safe_deliverable_name(self, name):
                return True

            def fetch_artifact_bytes(self, proj, name, **kw):
                return b"ANY"

        e1 = {"name": "report.md", "task_id": "task-A", "version": 1, "sha256": "a" * 64}
        e2 = {"name": "report.md", "task_id": "task-A", "version": 1, "sha256": "b" * 64}
        f1, m1, b1 = asyncio.run(dlb._resolve_artifacts(_RT(), "proj-a", [e1, e2], lambda b, n: (n, b), task_id="task-A"))
        f2, m2, b2 = asyncio.run(dlb._resolve_artifacts(_RT(), "proj-a", [e2, e1], lambda b, n: (n, b), task_id="task-A"))
        self.assertEqual(f1, [])
        self.assertEqual(f2, [])
        self.assertEqual(b1, b2)
        self.assertIn("digest_conflict", b1)

    def test_a1_real_http_client_deliverables_503_propagates_and_recovers(self):
        """Real HttpRuntimeClient against loopback HTTP 503 (NO FakeRT!)."""
        from http.server import BaseHTTPRequestHandler, HTTPServer
        import json, threading

        mode = {"down": True}

        class _H(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                if mode["down"]:
                    self.send_response(503)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"error":"Service Unavailable"}')
                    return
                body = json.dumps({"answer": [{"name": "ok.md", "task_id": "t1", "version": 1}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)

        srv = HTTPServer(("127.0.0.1", 0), _H)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            client = dlb.HttpRuntimeClient(base_url=f"http://127.0.0.1:{port}")
            with self.assertRaises(RuntimeError):
                client.deliverables("proj-a", task_id="t1")
            mode["down"] = False
            got = client.deliverables("proj-a", task_id="t1")
            self.assertEqual(len(got), 1)
            self.assertEqual(got[0]["name"], "ok.md")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_a2_real_manifest_vanished_v2_blocks_instead_of_falling_back_to_v1(self):
        """Real runtime19.register_deliverable() + real disk unlink of v2 (NO FakeRT!)."""
        import studio
        prev = studio.ROOT
        state_dir = self.tmp / "real_disk_state"
        state_dir.mkdir(parents=True, exist_ok=True)
        studio.ROOT = state_dir
        try:
            import runtime19
            pid = runtime19.project("vanish-p", "Vanish", "Real manifest file loss")
            f1 = self.tmp / "v1" / "report.md"
            f2 = self.tmp / "v2" / "report.md"
            f1.parent.mkdir(parents=True, exist_ok=True)
            f2.parent.mkdir(parents=True, exist_ok=True)
            f1.write_text("CONTENT-V1", encoding="utf-8")
            f2.write_text("CONTENT-V2", encoding="utf-8")
            r1 = runtime19.register_deliverable(pid, str(f1), task_id="task-v")
            r2 = runtime19.register_deliverable(pid, str(f2), task_id="task-v")
            self.assertEqual((r1["version"], r2["version"]), (1, 2))
            # Unlink v2 from real disk!
            v2_path = state_dir / "workspaces" / pid / "artifacts" / r2["relpath"]
            v2_path.unlink()
            self.assertFalse(v2_path.exists())
            # runtime19.deliverables() MUST STILL expose v2 (marked missing=True) so callers do NOT silently serve v1!
            listed = runtime19.deliverables(pid, task_id="task-v")
            vers = sorted((d["version"], bool(d.get("missing"))) for d in listed)
            self.assertEqual(vers, [(1, False), (2, True)])
            # And _select_task_artifacts picks v2 (missing=True), never silently falling back to v1!
            comp = dc.DiscordCompanion(self.cfg, runtime_mod=runtime19)
            sel = comp._select_task_artifacts({"task_id": "task-v"}, listed)
            self.assertEqual(len(sel), 1)
            self.assertEqual(sel[0]["version"], 2)
            self.assertTrue(sel[0].get("missing"))
        finally:
            studio.ROOT = prev

    def test_a3_corrupt_manifest_json_raises_instead_of_empty_list(self):
        """Corrupt _manifest.json must fail loudly — NEVER masquerade as empty deliverable list."""
        import studio
        prev = studio.ROOT
        state_dir = self.tmp / "corrupt_man_state"
        state_dir.mkdir(parents=True, exist_ok=True)
        studio.ROOT = state_dir
        try:
            import runtime19
            pid = runtime19.project("corrupt-p", "Corrupt", "Manifest corruption")
            art_dir = state_dir / "workspaces" / pid / "artifacts"
            art_dir.mkdir(parents=True, exist_ok=True)
            (art_dir / "_manifest.json").write_text("{broken json!!!", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                runtime19.deliverables(pid)
            # Recovery after fixing manifest works cleanly
            (art_dir / "_manifest.json").write_text("[]", encoding="utf-8")
            self.assertEqual(runtime19.deliverables(pid), [])
        finally:
            studio.ROOT = prev


if __name__ == "__main__":
    unittest.main()
