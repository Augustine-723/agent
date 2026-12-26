"""Workstream A regression tests (written FIRST to fail on cfa10da before fixing)."""
import asyncio
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discord_companion as dc
import discord_live_bot as dlb


class TestRC3SwarmRound(unittest.TestCase):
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

    def test_a1_resolve_artifacts_rejects_conflicting_entry_task_id(self):
        class _RT:
            def _safe_deliverable_name(self, name):
                return True

            def fetch_artifact_bytes(self, proj, name, **kw):
                return b"SECRET-FROM-TASK-B"

        files, manifest, blocked = asyncio.run(
            dlb._resolve_artifacts(
                _RT(),
                "proj-a",
                [{"name": "report.md", "task_id": "task-B", "version": 1}],
                lambda b, n: (n, b),
                task_id="task-A",
            )
        )
        self.assertEqual(files, [], "must NOT fetch/deliver artifact belonging to another task")
        self.assertIsNotNone(blocked)
        self.assertIn("task_id_mismatch", blocked)

    def test_a2_auto_delivery_deduplicates_multi_version_to_latest_once(self):
        seen = []

        class _RT:
            def _safe_deliverable_name(self, name):
                return True

            def fetch_artifact_bytes(self, proj, name, *, task_id=None, version=None, expected_sha256=None):
                seen.append((task_id, version, name))
                return f"CONTENT-V{version}".encode("utf-8")

        raw_arts = [
            {"name": "report.md", "task_id": "task-A", "version": 1},
            {"name": "report.md", "task_id": "task-A", "version": 2},
            "report.md",
        ]
        files, manifest, blocked = asyncio.run(
            dlb._resolve_artifacts(_RT(), "proj-a", raw_arts, lambda b, n: (n, b), task_id="task-A")
        )
        self.assertIsNone(blocked)
        self.assertEqual(len(files), 1, f"expected single latest version delivered once, got {files}")
        self.assertEqual(files[0], ("report.md", b"CONTENT-V2"))
        self.assertEqual(seen, [("task-A", 2, "report.md")])

    def test_a3_handle_message_explicit_historical_version_and_missing_v99_fails_closed(self):
        watcher = dc.SQLiteWatchedTasks(self.db)
        watcher.watch("task-A", "proj-a", "chan-1", reply_message_id="m-1", now_ts=100)
        watcher.record_message_task("bot-A", "task-A", "proj-a", now_ts=101)

        class _RT:
            def get_task(self, pid, tid):
                return {"task_id": "task-A", "state": "COMPLETED", "expected_artifacts": '["report.md"]'}

            def deliverables(self, pid, *, task_id=None):
                return [
                    {"name": "report.md", "task_id": "task-A", "version": 1, "sha256": "v1sha"},
                    {"name": "report.md", "task_id": "task-A", "version": 2, "sha256": "v2sha"},
                ]

            def _safe_deliverable_name(self, name):
                return True

        comp = dc.DiscordCompanion(self.cfg, runtime_mod=_RT(), watched_tasks=watcher)

        r_zh_v1 = comp.handle_message(
            user_id="owner-1", channel_id="chan-1", text="把第 1 版完整報告給我", reply_to_message_id="bot-A"
        )
        self.assertTrue(r_zh_v1["ok"], r_zh_v1)
        self.assertEqual(len(r_zh_v1.get("artifact_meta", [])), 1)
        self.assertEqual(r_zh_v1["artifact_meta"][0]["version"], 1)

        r_en_v1 = comp.handle_message(
            user_id="owner-1", channel_id="chan-1", text="full report v1", reply_to_message_id="bot-A"
        )
        self.assertTrue(r_en_v1["ok"], r_en_v1)
        self.assertEqual(r_en_v1["artifact_meta"][0]["version"], 1)

        # Missing version v99 MUST fail closed — NEVER silently fall back to v2!
        r_v99 = comp.handle_message(
            user_id="owner-1", channel_id="chan-1", text="full report v99", reply_to_message_id="bot-A"
        )
        self.assertFalse(r_v99["ok"], f"v99 must fail closed, got {r_v99}")
        self.assertEqual(r_v99.get("error"), "artifact_version_not_found")
        self.assertEqual(r_v99.get("artifact_meta", []), [])

    def test_a4_process_pending_deliveries_discovers_registered_deliverables_when_result_empty(self):
        watcher = dc.SQLiteWatchedTasks(self.db)
        watcher.watch("task-A", "proj-a", "chan-1", reply_message_id="m-1", now_ts=100)
        sent = []

        class _RT:
            def workspace(self, pid):
                return {"tasks": [{"task_id": "task-A", "state": "COMPLETED", "result": {"summary": "done"}}]}

            def deliverables(self, pid, *, task_id=None):
                return [
                    {"name": "report.md", "task_id": "task-A", "version": 1, "sha256": None},
                    {"name": "other.md", "task_id": "task-B", "version": 1, "sha256": None},
                ]

            def fetch_artifact_bytes(self, proj, name, *, task_id=None, version=None, expected_sha256=None):
                if task_id == "task-A" and name == "report.md":
                    return b"REAL-TASK-A-BYTES"
                return None

            def _safe_deliverable_name(self, name):
                return True

        comp = dc.DiscordCompanion(self.cfg, runtime_mod=_RT(), watched_tasks=watcher)

        async def _send(ch, note, files):
            sent.append((ch, note, files))
            return "msg-999"

        stats = asyncio.run(
            dlb.process_pending_deliveries(
                watcher=watcher,
                rt=_RT(),
                comp=comp,
                send_fn=_send,
                file_factory=lambda b, n: (n, b),
            )
        )
        self.assertEqual(stats["delivered"], 1)
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][2], [("report.md", b"REAL-TASK-A-BYTES")])


if __name__ == "__main__":
    unittest.main()
