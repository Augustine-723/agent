import hashlib
import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import discord_companion as dc
import discord_live_bot as dlb
import research_query as rq
import semantic_router as sr


QUESTION = "你今天發現了哪些值得關注的 RL、DRL 或機器人導航新技術？哪些可能成為我未來的論文研究方向？請附上原始論文及 GitHub 連結。"


class ResearchQueryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.rdir = self.base / "autodev_receipts"
        self.rdir.mkdir()
        (self.base / "autodev_ctl.lock").touch()
        self.now = datetime.now(ZoneInfo("Asia/Taipei"))
        self.oid = "rli-crowd-nav"
        self.sid = "autodev-123456789abc"
        self.report = f"# {self.oid} ({self.sid}, mode=single, outcome=COMPLETED_UNREVIEWED, agent=agy)\n\nGNN crowd navigation: recorded research gap. https://arxiv.org/abs/fixture\n"
        self.path = self.rdir / (self.oid + ".md")
        self.path.write_text(self.report)
        self.state = {"sessions": [{"objective_id": self.oid, "session_id": self.sid,
                   "finished_at": self.now.timestamp(), "outcome": "COMPLETED_UNREVIEWED", "objective_verified": False}]}
        self.backlog = {"objectives": [
            {"id": self.oid, "status": "completed_unreviewed", "last_session_id": self.sid, "prompt": "GNN crowd navigation"},
            {"id":"rli-world-model", "status":"pending","priority": 1, "prompt":"World Models RL navigation"}]}
        self.save()
        cfg = dc.DiscordAuthConfig(owner_user_ids=frozenset({"owner"}), allowed_channel_ids=frozenset({"ch"}), approval_secret="s")
        self.rt = Mock()
        self.classifier = Mock(side_effect=AssertionError("classifier must not run for recorded research"))
        self.comp = dc.DiscordCompanion(cfg, runtime_mod=self.rt, classifier=self.classifier)
        self.env = patch.dict(os.environ, {"DUO_AUTODEV_STATE_DIR": str(self.base), "DUO_AUTODEV_RECEIPTS_DIR": str(self.rdir), "DUO_ALLOWED_ARTIFACT_DIRS": ""})
        self.env.start()
        self.addCleanup(self.env.stop)

    def save(self):
        (self.base / "autodev_state.json").write_text(json.dumps(self.state))
        (self.base / "autodev_backlog.json").write_text(json.dumps(self.backlog))

    def handle(self, text=QUESTION, **kwargs):
        return self.comp.handle_message(user_id=kwargs.get("user_id", "owner"), channel_id="ch", text=text)

    def test_exact_discord_prompt_delivers_actual_receipt_without_submit_or_classifier(self):
        before = {p: p.read_bytes() for p in self.base.rglob("*") if p.is_file()}
        res = self.handle()
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["action"], "autodev_research_query")
        self.assertIn("GNN crowd navigation", res["reply"])
        self.assertIn("客觀驗證 0", res["reply"])
        items, errors = dlb.prepare_direct_reply_attachments(res)
        self.assertFalse(errors)
        self.assertEqual(dict(items)[self.path.name], self.report.encode())
        self.assertIn(b"https://arxiv.org/abs/fixture", dict(items)["autodev-research-summary.md"])
        self.assertEqual({p: p.read_bytes() for p in self.base.rglob("*") if p.is_file()}, before)
        self.rt.submit.assert_not_called()
        self.classifier.assert_not_called()

    def test_current_query_and_no_new_task_constraint(self):
        for q in ("你目前在研究什麼？", "今天研究了什麼？", "幫我唯讀檢查今天自主研究成果，不新增任務或修改設定"):
            self.assertEqual(self.handle(q)["action"], "autodev_research_query")

    def test_denial_and_authorization(self):
        for q in ("今天研究了什麼？禁止 讀取", "今天研究了什麼？不使用工具", "今天研究了什麼？禁止讀取", "今天研究了什麼？不要使用工具", "Do not use tools. What did you research today?"):
            self.assertEqual(self.handle(q)["action"], "explain_only")
        self.assertFalse(self.handle(user_id="stranger")["ok"])
        self.rt.submit.assert_not_called()

    def test_missing_lock_does_not_create_state_or_submit(self):
        (self.base / "autodev_ctl.lock").unlink()
        res = self.handle()
        self.assertFalse(res["ok"])
        self.assertFalse((self.base / "autodev_ctl.lock").exists())
        self.rt.submit.assert_not_called()

    def test_session_mismatch_and_symlink_never_delivered(self):
        self.path.write_text("# other session\nwrong\n")
        res = self.handle()
        self.assertEqual(len(res["attachments"]), 1)
        self.path.unlink()
        external = self.base / "external.md"
        external.write_text(self.report)
        self.path.symlink_to(external)
        self.assertEqual(len(self.handle()["attachments"]), 1)

    def test_verified_link_attachment(self):
        allowed = self.base / "allowed"
        allowed.mkdir()
        file = allowed / "full.md"
        file.write_bytes(b"# exact report bytes")
        self.path.write_text(self.report + f"[Report](file://{file})")
        with patch.dict(os.environ, {"DUO_ALLOWED_ARTIFACT_DIRS":str(allowed)}):
            items, failed = dlb.prepare_direct_reply_attachments(self.handle())
        self.assertFalse(failed)
        self.assertEqual(dict(items)[self.path.name], file.read_bytes())
        self.assertEqual(len(self.handle()["attachments"]), 2)  # receipt only when no linked permission

    def test_new_research_and_controls_not_intercepted(self):
        for q in ("幫我研究今天最新 RL 論文", "Search for the latest RL research", "今天的研究先暫停", "/task p research today"):
            self.assertFalse(rq.matches(q), q)

    def test_policy_explicit_readonly_and_explicit_denial(self):
        classifier = Mock(return_value={"intent": "chat", "forbid_tools": True})
        for q in ("唯讀讀取伺服器研究報告，不修改任何檔案", "Read the research report; do not modify anything."):
            self.assertTrue(sr.decide(q, classifier=classifier)["allow_readonly_tools"])
        for q in ("禁止使用工具，讀取報告", "Do not read the report.", "Do not use tools. Read the report."):
            self.assertFalse(sr.decide(q, classifier=classifier)["allow_readonly_tools"])
        classifier.assert_not_called()


if __name__ == "__main__":
    unittest.main()
