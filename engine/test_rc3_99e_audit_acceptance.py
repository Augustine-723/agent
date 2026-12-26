"""Independent behavioral acceptance tests for 99e94ae audit findings."""
import asyncio
import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discord_companion as dc
import discord_live_bot as dlb
import dispatch17
import runtime19
import studio


class TestRC399EAuditAcceptance(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self._orig_root = studio.ROOT
        studio.ROOT = self.tmp / "state"
        studio.ROOT.mkdir(parents=True, exist_ok=True)
        self.cfg = dc.DiscordAuthConfig(
            owner_user_ids=frozenset({"owner-1"}),
            allowed_channel_ids=frozenset({"123"}),
            approval_secret="test-secret-key",
            allow_dm=False,
            default_project_id="system-inspection",
        )

    def tearDown(self):
        studio.ROOT = self._orig_root
        self._tmp.cleanup()

    def test_inspection_policy_respects_router_and_denial(self):
        t_ok = runtime19.submit(None, "Check disk usage and failed services.", request_id="p-ok", system_inspection=True, allow_readonly_tools=True)
        t_deny = runtime19.submit(None, "Please explain DNS only. Do not inspect my server.", request_id="p-deny", system_inspection=True, allow_readonly_tools=True)
        t_chat = runtime19.submit(None, "How do rainbows form?", request_id="p-chat", system_inspection=True, allow_readonly_tools=True)
        with dispatch17.store.transaction(write=False) as db:
            c_ok = json.loads(db.execute("SELECT context FROM dispatch17 WHERE task_id=?", (t_ok,)).fetchone()["context"])
            c_deny = json.loads(db.execute("SELECT context FROM dispatch17 WHERE task_id=?", (t_deny,)).fetchone()["context"])
            c_chat = json.loads(db.execute("SELECT context FROM dispatch17 WHERE task_id=?", (t_chat,)).fetchone()["context"])
        self.assertTrue(c_ok["allow_readonly_tools"])
        self.assertIn("recovery", c_ok)
        self.assertFalse(c_deny["allow_readonly_tools"])
        self.assertNotIn("recovery", c_deny)
        self.assertFalse(c_chat["allow_readonly_tools"])
        self.assertNotIn("recovery", c_chat)

    def test_publishing_notes_does_not_clear_interrupted_report_marker(self):
        pid = runtime19.project("ws2-crossfile", "Cross-file marker", "Per-filename cleanup")
        art_dir = studio.ROOT / "workspaces" / pid / "artifacts"
        v1_dir = art_dir / "_tasks" / "t-x" / "v1"
        v1_dir.mkdir(parents=True, exist_ok=True)
        (v1_dir / "report.md").write_text("partial-report", encoding="utf-8")
        (v1_dir / "report.md.publishing").write_text("", encoding="utf-8")

        # Publishing notes.md must NOT clear report.md.publishing!
        notes = self.tmp / "notes.md"
        notes.write_text("notes-only", encoding="utf-8")
        runtime19.register_deliverable(pid, str(notes), task_id="t-x")
        with self.assertRaises(RuntimeError):
            runtime19.deliverables(pid, task_id="t-x")

        # Retrying report.md itself DOES resolve report.md.publishing!
        rep = self.tmp / "report.md"
        rep.write_text("fresh-report", encoding="utf-8")
        r2 = runtime19.register_deliverable(pid, str(rep), task_id="t-x")
        self.assertEqual(r2["version"], 2)
        names = sorted(d["name"] for d in runtime19.deliverables(pid, task_id="t-x"))
        self.assertEqual(names, ["notes.md", "report.md"])

    def test_explain_uses_finding_and_distinguishes_lookup_error(self):
        db = self.tmp / "w.sqlite"
        w = dc.SQLiteWatchedTasks(db)
        w.watch("t-f", "system-inspection", "123", reply_message_id="m-1", now_ts=100)
        w.record_message_task("bot-f", "t-f", "system-inspection", now_ts=101)

        class _RT:
            def get_task(self, pid, tid):
                return {"task_id": "t-f", "state": "COMPLETED", "result": {"finding": "Disk usage is 42% healthy"}}

            def deliverables(self, pid, *, task_id=None):
                raise RuntimeError("HTTP 503")

            def _safe_deliverable_name(self, name):
                return True

        comp = dc.DiscordCompanion(self.cfg, runtime_mod=_RT(), watched_tasks=w)
        r_exp = comp.handle_message(user_id="owner-1", channel_id="123", text="這個結果為什麼會這樣", reply_to_message_id="bot-f")
        self.assertTrue(r_exp["ok"])
        self.assertIn("Disk usage is 42% healthy", r_exp["reply"])

        r_rep = comp.handle_message(user_id="owner-1", channel_id="123", text="把完整報告給我", reply_to_message_id="bot-f")
        self.assertFalse(r_rep["ok"])
        self.assertEqual(r_rep["error"], "deliverables_lookup_failed")

    def test_history_reconciler_requires_exact_bot_fresh_ts_and_idempotency_key(self):
        now = 2000.0
        attempt_ts = 1950.0

        class _Author:
            def __init__(self, uid, bot=True):
                self.id = uid
                self.bot = bot

        class _Msg:
            def __init__(self, mid, author, content, ts):
                self.id = mid
                self.author = author
                self.content = content
                self.created_at = dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc)

        def _make_ch(msgs):
            class _Ch:
                async def history(self, **kw):
                    for m in msgs:
                        yield m
            return _Ch()

        item = {"channel_id": "123", "task_id": "task-1", "idempotency_key": "done:task-1:COMPLETED:abcd", "send_attempt_at": attempt_ts}

        for label, msgs, exp_status in [
            ("other_bot_mentions_task", [_Msg("9911", _Author("other-bot"), "task-1 done:task-1:COMPLETED:abcd", 1960)], "inconclusive"),
            ("running_status_same_bot", [_Msg("9912", _Author("my-bot"), "Running task-1...", 1960)], "inconclusive"),
            ("older_report_before_attempt", [_Msg("9913", _Author("my-bot"), "done:task-1:COMPLETED:abcd", 1920)], "inconclusive"),
            ("exact_bot_fresh_idem", [_Msg("9914", _Author("my-bot"), "[Done] Completed.\nref: `done:task-1:COMPLETED:abcd`", 1960)], "found"),
        ]:
            with self.subTest(label=label):
                async def _fetch(cid, _m=msgs):
                    return _make_ch(_m)
                rec = dlb.make_discord_history_reconciler(_fetch, clock=lambda: now, expected_bot_id="my-bot")
                out = asyncio.run(rec(item))
                self.assertEqual(out["status"], exp_status)


if __name__ == "__main__":
    unittest.main()
