"""Failure-first independent acceptance tests for the 6ab3ae5 audit (P0-1, P0-2, P0-3, P1)."""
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
    """Real runtime19-backed adapter with optional fault injection on register_deliverable_bytes."""

    def __init__(self, project_id: str, task_rows: dict, *, pub_faults=None):
        self.project_id = project_id
        self.task_rows = task_rows
        self.pub_faults = list(pub_faults or [])
        self.pub_calls = 0

    def workspace(self, project_id, after_seq=None, limit=None):
        return {"tasks": list(self.task_rows.values())}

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
        self.pub_calls += 1
        if self.pub_faults:
            fault = self.pub_faults.pop(0)
            if isinstance(fault, Exception):
                raise fault
            if fault == "ack_lost_after_commit":
                b64 = base64.b64encode(bytes(blob)).decode("ascii")
                runtime19.register_deliverable_bytes(project_id, task_id, name, b64)
                raise TimeoutError("ack_lost_after_commit")
            if fault == "malformed_success":
                return {"unexpected": True}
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


class TestRC3_6ABAuditAcceptance(unittest.TestCase):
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
            default_project_id="p0-proj",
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

    def test_p0_1_publication_failure_blocks_delivery_and_recovers_cleanly(self):
        pid = runtime19.project("p0-1-pubfail", "P0-1 Pub Fail", "Must not finalize without durability")
        db_path = self.tmp / "c.sqlite"
        tid = "task-p0-1"
        long_finding = "LONG AUDIT:\n" + ("Verified diagnostic line.\n" * 80)
        task_rows = {
            tid: {
                "task_id": tid,
                "project_id": pid,
                "state": "COMPLETED",
                "result": {"finding": long_finding, "artifacts": []},
            }
        }
        rt = _RealRTAdapter(pid, task_rows, pub_faults=[RuntimeError("HTTP 503"), "malformed_success"])
        watcher = dc.SQLiteWatchedTasks(db_path)
        comp = self._make_companion(rt, watcher, db_path)
        watcher.watch(tid, pid, "chan-1", "req-1")

        sent = []

        async def _send(channel_id, text, files):
            sent.append((channel_id, text, files))
            return mock.Mock(id=f"m-{len(sent)}")

        # Poll 1: HTTP 503 -> must NOT send or finalize
        s1 = asyncio.run(dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=comp, send_fn=_send, file_factory=lambda b, n: (bytes(b), n)))
        self.assertEqual(s1["delivered"], 0)
        self.assertEqual(len(sent), 0)
        self.assertNotEqual(watcher.get_task(tid)["delivery_state"], dc.DELIVERY_DELIVERED)

        # Poll 2: malformed success -> must NOT send or finalize (reopen stores)
        watcher = dc.SQLiteWatchedTasks(db_path)
        comp = self._make_companion(rt, watcher, db_path)
        s2 = asyncio.run(dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=comp, send_fn=_send, file_factory=lambda b, n: (bytes(b), n)))
        self.assertEqual(s2["delivered"], 0)
        self.assertEqual(len(sent), 0)
        self.assertNotEqual(watcher.get_task(tid)["delivery_state"], dc.DELIVERY_DELIVERED)

        # Poll 3: healthy -> publishes once and delivers once
        watcher = dc.SQLiteWatchedTasks(db_path)
        comp = self._make_companion(rt, watcher, db_path)
        s3 = asyncio.run(dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=comp, send_fn=_send, file_factory=lambda b, n: (bytes(b), n)))
        self.assertEqual(s3["delivered"], 1)
        self.assertEqual(len(sent), 1)
        self.assertEqual(len(sent[0][2]), 1)
        delivs = runtime19.deliverables(pid, task_id=tid)
        self.assertEqual(len(delivs), 1)
        self.assertEqual(delivs[0]["name"], "report.md")
        self.assertEqual(delivs[0]["version"], 1)

    def test_p0_2_pre_accept_retries_and_pub_ack_loss_stay_idempotent_single_version(self):
        pid = runtime19.project("p0-2-idem", "P0-2 Idempotent", "No duplicate versions or attachments")
        db_path = self.tmp / "c.sqlite"
        tid = "task-p0-2"
        long_finding = "LONG AUDIT:\n" + ("Unchanged content line.\n" * 80)
        task_rows = {
            tid: {
                "task_id": tid,
                "project_id": pid,
                "state": "COMPLETED",
                "result": {"finding": long_finding, "artifacts": []},
            }
        }
        # First publish commits on disk but raises ACK-loss timeout
        rt = _RealRTAdapter(pid, task_rows, pub_faults=["ack_lost_after_commit"])
        sent = []
        send_errors = [ConnectionRefusedError("down-1"), ConnectionRefusedError("down-2")]

        async def _send(channel_id, text, files):
            if send_errors:
                raise send_errors.pop(0)
            sent.append((channel_id, text, files))
            return mock.Mock(id="m-final")

        watcher = dc.SQLiteWatchedTasks(db_path)
        watcher.watch(tid, pid, "chan-1", "req-2")

        for _ in range(3):
            watcher = dc.SQLiteWatchedTasks(db_path)
            comp = self._make_companion(rt, watcher, db_path)
            asyncio.run(dlb.process_pending_deliveries(watcher=watcher, rt=rt, comp=comp, send_fn=_send, file_factory=lambda b, n: (bytes(b), n)))

        self.assertEqual(watcher.get_task(tid)["delivery_state"], dc.DELIVERY_DELIVERED)
        self.assertEqual(len(sent), 1)
        # Exactly ONE attachment in final message
        self.assertEqual(len(sent[0][2]), 1)
        self.assertEqual(sent[0][2][0][1], "report.md")
        # Exactly ONE registered deliverable/version for the task
        delivs = runtime19.deliverables(pid, task_id=tid)
        self.assertEqual(len(delivs), 1)
        self.assertEqual(delivs[0]["name"], "report.md")
        self.assertEqual(delivs[0]["version"], 1)
        # Persisted manifest includes the generated report
        manifest = json.loads(watcher.get_task(tid)["artifact_manifest"])
        self.assertEqual(len(manifest), 1)
        self.assertEqual(manifest[0]["name"], "report.md")

    def test_p0_3_model_prose_with_ref_cannot_suppress_correlation_footer(self):
        pid = runtime19.project("p0-3-ref", "P0-3 Ref", "Reserved footer always appended")
        db_path = self.tmp / "c.sqlite"
        tid = "task-p0-3"
        task_rows = {
            tid: {
                "task_id": tid,
                "project_id": pid,
                "state": "COMPLETED",
                "result": {"finding": "ref: Isolated probe notes in model prose.", "artifacts": []},
            }
        }
        rt = _RealRTAdapter(pid, task_rows)
        watcher = dc.SQLiteWatchedTasks(db_path)
        comp = self._make_companion(rt, watcher, db_path)
        watcher.watch(tid, pid, "12345", "req-3")

        captured = []
        t_start = 1_700_000_000.0
        t_accepted = 1_700_000_001.5
        t_check = 1_700_000_030.0

        async def _send_timeout(channel_id, text, files):
            captured.append(text)
            raise TimeoutError("ack_lost_after_accept")

        asyncio.run(
            dlb.process_pending_deliveries(
                watcher=watcher, rt=rt, comp=comp, send_fn=_send_timeout, now_ts=t_start
            )
        )
        row = watcher.get_task(tid)
        idem = row["idempotency_key"]
        self.assertEqual(row["delivery_state"], dc.DELIVERY_PENDING_VERIFY)
        self.assertIn(f"ref: `{idem}`", captured[0])

        # Reconciler matches exact structured footer from expected bot after send_started_at
        ch = _FakeChannel([_FakeMsg("m-ok", captured[0], t_accepted, bot=True, author_id="my-bot")])

        async def _fetch(cid):
            return ch

        rec = dlb.make_discord_history_reconciler(
            _fetch, scan_limit=100, min_settle_s=15.0, clock=lambda: t_check, expected_bot_id="my-bot"
        )
        res = asyncio.run(rec(row))
        self.assertTrue(res["found"])
        self.assertEqual(res["message_id"], "m-ok")

        # Bare prose echoing the key without the structured footer must NOT match
        ch_spoof = _FakeChannel([_FakeMsg("m-spoof", f"quoted earlier {idem} inside text", t_accepted, bot=True, author_id="my-bot")])

        async def _fetch_spoof(cid):
            return ch_spoof

        rec_spoof = dlb.make_discord_history_reconciler(
            _fetch_spoof, scan_limit=100, min_settle_s=15.0, clock=lambda: t_check, expected_bot_id="my-bot"
        )
        self.assertFalse(asyncio.run(rec_spoof(row))["found"])

    def test_p1_structured_verdict_parsing_handles_negation_quotes_and_conflicts(self):
        sd = self.tmp / "research"
        sprint = sd / "sprint_20261227_verdict"
        sprint.mkdir(parents=True)
        end_ts = 1_700_086_400.0
        start_ts = end_ts - 86_400.0
        ts = end_ts - 1_000.0

        # Case 1: contradictory negation on same line -> NEEDS_FIX (never READY_FOR_STAGING_ACCEPTANCE)
        f1 = sprint / "codex_review_neg.txt"
        f1.write_text("Final verdict: NEEDS_FIX. Do not mark READY_FOR_STAGING_ACCEPTANCE.\n", encoding="utf-8")
        os.utime(f1, (ts, ts))

        # Case 2: quoted historical approval + current NEEDS_FIX -> NEEDS_FIX
        f2 = sprint / "codex_review_quote.txt"
        f2.write_text("> Verdict: READY_FOR_OWNER_RELEASE_APPROVAL\nFinal verdict: NEEDS_FIX\n", encoding="utf-8")
        os.utime(f2, (ts + 1, ts + 1))

        # Case 3: multiple conflicting structured verdicts -> UNRESOLVED_CONFLICT (never READY_*)
        f3 = sprint / "codex_review_conflict.txt"
        f3.write_text("Verdict: READY_FOR_STAGING_ACCEPTANCE\nFinal verdict: NEEDS_FIX\n", encoding="utf-8")
        os.utime(f3, (ts + 2, ts + 2))

        # Case 4: plain prose mentioning READY with no structured verdict line -> None
        f4 = sprint / "codex_review_prose.txt"
        f4.write_text("This is not READY_FOR_STAGING_ACCEPTANCE yet.\n", encoding="utf-8")
        os.utime(f4, (ts + 3, ts + 3))

        items = {i["name"]: i["verdict"] for i in ar._collect_research_receipts(sd, start_ts, end_ts)}
        self.assertEqual(items["codex_review_neg.txt"], "NEEDS_FIX")
        self.assertEqual(items["codex_review_quote.txt"], "NEEDS_FIX")
        self.assertEqual(items["codex_review_conflict.txt"], "UNRESOLVED_CONFLICT")
        self.assertIsNone(items["codex_review_prose.txt"])


if __name__ == "__main__":
    unittest.main()
