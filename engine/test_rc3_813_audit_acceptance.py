"""Independent behavioral acceptance tests for all 3 813b55e audit findings (WS1, WS2, WS3)."""
import asyncio
import base64
import datetime as dt
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import activity_report as ar
import discord_companion as dc
import discord_live_bot as dlb
import runtime19
import studio


class _RealRTAdapter:
    """Thin adapter exposing real runtime19 functions with HttpRuntimeClient-like signature."""

    def __init__(self, project_id: str, task_rows: dict):
        self.project_id = project_id
        self.task_rows = task_rows

    def workspace(self, project_id, after_seq=None, limit=None):
        return {"project": {"id": project_id}, "tasks": list(self.task_rows.values()), "items": list(self.task_rows.values())}

    def get_task(self, project_id, task_id):
        return self.task_rows.get(str(task_id))

    def deliverables(self, project_id, task_id=None):
        return runtime19.deliverables(project_id, task_id=task_id)

    @staticmethod
    def _safe_deliverable_name(name):
        return runtime19._safe_deliverable_name(name)

    def deliverable(self, project_id, name, *, task_id=None, version=None):
        return runtime19.deliverable(project_id, name, task_id=task_id, version=version)

    def register_deliverable_bytes(self, project_id, task_id, name, blob):
        b64 = base64.b64encode(bytes(blob)).decode("ascii")
        return runtime19.register_deliverable_bytes(project_id, task_id, name, b64)

    def fetch_artifact_bytes(self, project_id, name, *, task_id=None, version=None, expected_sha256=None, max_bytes=8 * 1024 * 1024):
        candidate, size, sha, ctype = runtime19.open_deliverable(
            project_id, name, task_id=task_id, version=version, expected_sha256=expected_sha256
        )
        return Path(candidate).read_bytes()


class _FakeMsg:
    def __init__(self, msg_id, content, created_ts, *, bot=True, author_id="my-bot"):
        self.id = str(msg_id)
        self.content = content
        self.created_at = dt.datetime.fromtimestamp(created_ts, tz=dt.timezone.utc)
        self.author = mock.Mock(bot=bot, id=author_id)


class _FakeChannel:
    def __init__(self, messages):
        self._messages = list(messages)

    async def history(self, limit=100, after=None, oldest_first=True):
        out = []
        for m in self._messages:
            if after is not None and m.created_at <= after:
                continue
            out.append(m)
        if oldest_first:
            out.sort(key=lambda m: m.created_at)
        for m in out[:limit]:
            yield m


class TestRC3_813AuditAcceptance(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self._orig_root = studio.ROOT
        studio.ROOT = self.tmp / "state"
        studio.ROOT.mkdir(parents=True, exist_ok=True)
        self.cfg = dc.DiscordAuthConfig(
            owner_user_ids=frozenset({"owner-1"}),
            allowed_channel_ids=frozenset({"chan-1"}),
            approval_secret="test-secret-key",
            allow_dm=False,
            default_project_id="ws1-proj",
        )

    def tearDown(self):
        studio.ROOT = self._orig_root
        self._tmp.cleanup()

    def _make_companion(self, rt, watcher, db_path):
        return dc.DiscordCompanion(
            self.cfg,
            runtime_mod=rt,
            approval_store=dc.SQLiteApprovalStore(db_path),
            watched_tasks=watcher,
        )

    def test_ws1_long_finding_persists_report_and_survives_restart(self):
        pid = runtime19.project("ws1-long", "WS1 Long Finding", "Persistence test")
        db_path = self.tmp / "companion.sqlite"
        tid = "task-long-001"
        long_finding = "DETAILED ANALYSIS:\n" + ("Line of verified diagnostic output.\n" * 80)

        task_rows = {
            tid: {
                "task_id": tid,
                "project_id": pid,
                "title": "System audit",
                "state": "COMPLETED",
                "result": {"finding": long_finding, "summary": "Completed audit", "artifacts": []},
            }
        }
        rt = _RealRTAdapter(pid, task_rows)
        watcher = dc.SQLiteWatchedTasks(db_path)
        comp = self._make_companion(rt, watcher, db_path)
        watcher.watch(tid, pid, "chan-1", "req-1")

        sent = []

        async def _send(channel_id, text, files):
            sent.append((channel_id, text, files))
            return mock.Mock(id="msg-101")

        stats = asyncio.run(
            dlb.process_pending_deliveries(
                watcher=watcher,
                rt=rt,
                comp=comp,
                send_fn=_send,
                file_factory=lambda blob, name: (bytes(blob), name),
            )
        )
        self.assertEqual(stats["delivered"], 1)
        self.assertEqual(len(sent), 1)
        sent_files = sent[0][2]
        self.assertEqual(len(sent_files), 1)
        delivered_bytes, delivered_name = sent_files[0]
        self.assertEqual(delivered_name, "report.md")
        expected_sha = hashlib.sha256(delivered_bytes).hexdigest()

        # Reopen watcher & companion from disk (simulated restart)
        watcher2 = dc.SQLiteWatchedTasks(db_path)
        comp2 = self._make_companion(rt, watcher2, db_path)
        watcher2.record_message_task("msg-101", tid, pid)

        for idx, prompt in enumerate(("把完整報告給我", "full report v1")):
            res = comp2.handle_message(
                user_id="owner-1",
                channel_id="chan-1",
                text=prompt,
                is_dm=False,
                reply_to_message_id="msg-101",
            )
            self.assertTrue(res.get("ok"), f"unexpected for {prompt}: {res}")
            self.assertEqual(res.get("action"), "full_report")
            meta = res.get("artifact_meta") or []
            self.assertEqual(len(meta), 1, f"missing artifact_meta for {prompt}: {res}")
            self.assertEqual(meta[0]["name"], "report.md")
            self.assertEqual(meta[0]["sha256"], expected_sha)
            cand, _, sha, _ = runtime19.open_deliverable(pid, meta[0]["name"], task_id=tid, version=meta[0].get("version"))
            got_bytes = Path(cand).read_bytes()
            self.assertEqual(sha, expected_sha)
            self.assertEqual(hashlib.sha256(got_bytes).hexdigest(), expected_sha)

    def test_ws1_collision_uses_finding_report_md_without_overwriting_agent_report(self):
        pid = runtime19.project("ws1-coll", "WS1 Collision", "No overwrite test")
        db_path = self.tmp / "companion.sqlite"
        tid = "task-coll-001"
        agent_report = b"# Agent-Authored Report\nORIGINAL BYTES\n"
        long_finding = "LONG SUMMARY:\n" + ("Extra diagnostic context line.\n" * 80)

        agent_src = self.tmp / "report.md"
        agent_src.write_bytes(agent_report)
        runtime19.register_deliverable(pid, str(agent_src), task_id=tid)

        task_rows = {
            tid: {
                "task_id": tid,
                "project_id": pid,
                "title": "Collision audit",
                "state": "COMPLETED",
                "result": {"finding": long_finding, "summary": "Done", "artifacts": ["report.md"]},
            }
        }
        rt = _RealRTAdapter(pid, task_rows)
        watcher = dc.SQLiteWatchedTasks(db_path)
        comp = self._make_companion(rt, watcher, db_path)
        watcher.watch(tid, pid, "chan-1", "req-2")

        sent = []

        async def _send(channel_id, text, files):
            sent.append((channel_id, text, files))
            return mock.Mock(id="msg-202")

        stats = asyncio.run(
            dlb.process_pending_deliveries(
                watcher=watcher,
                rt=rt,
                comp=comp,
                send_fn=_send,
                file_factory=lambda blob, name: (bytes(blob), name),
            )
        )
        self.assertEqual(stats["delivered"], 1)
        names = [n for _, n in sent[0][2]]
        self.assertIn("report.md", names)
        self.assertIn("finding_report.md", names)

        # Verify agent-authored report.md v1 bytes were NOT overwritten
        cand_agent, _, _, _ = runtime19.open_deliverable(pid, "report.md", task_id=tid, version=1)
        self.assertEqual(Path(cand_agent).read_bytes(), agent_report)
        cand_auto, _, _, _ = runtime19.open_deliverable(pid, "finding_report.md", task_id=tid, version=1)
        self.assertTrue(Path(cand_auto).read_bytes().startswith(b"LONG SUMMARY:"))

    def test_ws2_send_started_at_reconciles_lost_ack_and_rejects_wrong_bot_or_old_msg(self):
        db_path = self.tmp / "companion.sqlite"
        watcher = dc.SQLiteWatchedTasks(db_path)
        tid = "task-rec-001"
        watcher.watch(tid, "proj-rec", "12345", "req-rec")

        t_start = 1_700_000_000.0
        t_accepted = 1_700_000_002.5
        t_timeout = 1_700_000_010.0
        t_check = 1_700_000_030.0
        idem = "done:task-rec-001:COMPLETED:abcdef0123456789"

        won = watcher.claim_for_delivery(
            tid,
            owner="worker-1",
            idempotency_key=idem,
            now_ts=t_start,
            lease_token="tok-1",
        )
        self.assertTrue(won)
        watcher.record_send_attempt(tid, now_ts=t_timeout)
        watcher.mark_pending_verify(tid, reason="timeout_after_send", now_ts=t_timeout, lease_token="tok-1")

        row = watcher.get_task(tid)
        self.assertAlmostEqual(float(row["send_started_at"]), t_start, places=3)
        self.assertAlmostEqual(float(row["send_attempt_at"]), t_timeout, places=3)

        # Case A: message from OTHER bot or BEFORE send_started_at must NOT match
        ch_bad = _FakeChannel([
            _FakeMsg("m-old", f"Completed\nref: `{idem}`", t_start - 5.0, bot=True, author_id="my-bot"),
            _FakeMsg("m-other", f"Completed\nref: `{idem}`", t_accepted, bot=True, author_id="other-bot"),
        ])

        async def _fetch_bad(cid):
            return ch_bad

        rec_bad = dlb.make_discord_history_reconciler(
            _fetch_bad, scan_limit=100, min_settle_s=15.0, clock=lambda: t_check, expected_bot_id="my-bot"
        )
        res_bad = asyncio.run(rec_bad(row))
        self.assertFalse(res_bad["found"])
        self.assertFalse(res_bad["authoritative"])

        # Case B: message from expected bot accepted BETWEEN send_started_at and send_attempt_at MUST match
        ch_good = _FakeChannel([
            _FakeMsg("m-good", f"Completed\nref: `{idem}`", t_accepted, bot=True, author_id="my-bot"),
        ])

        async def _fetch_good(cid):
            return ch_good

        rec_good = dlb.make_discord_history_reconciler(
            _fetch_good, scan_limit=100, min_settle_s=15.0, clock=lambda: t_check, expected_bot_id="my-bot"
        )
        res_good = asyncio.run(rec_good(row))
        self.assertTrue(res_good["found"])
        self.assertEqual(res_good["message_id"], "m-good")

    def test_ws2_outbound_note_includes_compact_ref_footer(self):
        db_path = self.tmp / "companion.sqlite"
        watcher = dc.SQLiteWatchedTasks(db_path)
        tid = "task-ref-001"
        proj = "proj-ref"
        watcher.watch(tid, proj, "chan-1", "req-ref")

        rt = mock.Mock()
        rt.workspace.return_value = {
            "tasks": [{
                "task_id": tid,
                "project_id": proj,
                "title": "Quick check",
                "state": "COMPLETED",
                "result": {"summary": "All green.", "artifacts": []},
            }]
        }
        rt.get_task.return_value = {
            "task_id": tid,
            "project_id": proj,
            "title": "Quick check",
            "state": "COMPLETED",
            "result": {"summary": "All green.", "artifacts": []},
        }
        rt.deliverables.return_value = []
        rt.register_deliverable_bytes = None
        comp = self._make_companion(rt, watcher, db_path)

        captured = []

        async def _send(channel_id, text, files):
            captured.append(text)
            return mock.Mock(id="msg-ref-1")

        stats = asyncio.run(
            dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=comp, send_fn=_send)
        )
        self.assertEqual(stats["delivered"], 1)
        row = watcher.get_task(tid)
        self.assertIn(f"ref: `{row['idempotency_key']}`", captured[0])

    def test_ws3_unified_reporting_sha_dedup_window_malformed_and_verdicts(self):
        sd = self.tmp / "research_state"
        sprint = sd / "sprint_20261227_audit"
        sprint.mkdir(parents=True)
        end_ts = 1_700_086_400.0
        start_ts = end_ts - 86_400.0
        in_win_ts = end_ts - 3_600.0
        future_ts = end_ts + 3_600.0

        valid_body = json.dumps({"ok": True, "score": 1}).encode("utf-8")
        r1 = sprint / "receipt_a.json"
        r1.write_bytes(valid_body)
        os.utime(r1, (in_win_ts, in_win_ts))

        r_copy = sprint / "receipt_copy.json"
        r_copy.write_bytes(valid_body)
        os.utime(r_copy, (in_win_ts + 10, in_win_ts + 10))

        r_bad = sprint / "receipt_bad.json"
        r_bad.write_text("{not-valid-json", encoding="utf-8")
        os.utime(r_bad, (in_win_ts + 20, in_win_ts + 20))

        r_future = sprint / "receipt_future.json"
        r_future.write_text(json.dumps({"future": True}), encoding="utf-8")
        os.utime(r_future, (future_ts, future_ts))

        rev = sprint / "codex_review_out.txt"
        rev.write_text("Final verdict: NEEDS_FIX\nDetails follow.\n", encoding="utf-8")
        os.utime(rev, (in_win_ts + 30, in_win_ts + 30))

        # Direct helper check
        items = ar._collect_research_receipts(sd, start_ts, end_ts)
        self.assertEqual(len(items), 2)
        kinds = sorted(i["kind"] for i in items)
        self.assertEqual(kinds, ["receipt", "review"])
        verdicts = [i["verdict"] for i in items if i.get("verdict")]
        self.assertEqual(verdicts, ["NEEDS_FIX"])

        # collect_activity check: receipts_recorded must NOT include sprint artifacts
        data = ar.collect_activity(
            window="24h",
            now=end_ts,
            state_dir=sd,
            repos=(),
            research_issues_path=None,
            include_live_host=False,
        )
        self.assertEqual(data["receipts_recorded"], 0)
        self.assertEqual(data["sprint_artifacts_count"], 2)
        self.assertEqual(data["sprint_review_verdicts"], ["NEEDS_FIX"])

        rendered = ar.format_report(data, zh=True)
        self.assertIn("NEEDS_FIX", rendered)
        self.assertIn("SHA 去重", rendered)


if __name__ == "__main__":
    unittest.main()
