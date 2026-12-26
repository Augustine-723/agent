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


if __name__ == "__main__":
    unittest.main()
