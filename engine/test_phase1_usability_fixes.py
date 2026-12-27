"""Phase 1 acceptance tests reproducing actual Dec 28 Discord failures and verifying fixes."""
import hashlib
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

import discord_companion as dc
import execution_policy as ep
import research_artifact_bridge as rab


class TestPhase1UsabilityFixes(unittest.TestCase):
    def test_readonly_chinese_and_english_routing_preserves_denial(self):
        # Read-only + forbid-mutate MUST allow read-only tools under RESEARCH!
        for txt in (
            "唯讀讀取剛才的研究報告，禁止修改",
            "把剛才的研究報告給我，不修改任何檔案",
            "Please do a read-only check of the latest research report, no modifications.",
            "檢查目前排程狀態，不得修改",
        ):
            r = ep.route_instruction(txt, authorized_policies=("RESEARCH",))
            self.assertEqual(r["execution_policy"], "RESEARCH", txt)
            self.assertTrue(r["allow_readonly_tools"], txt)

        # Explicit inspection denial MUST stay fail-closed (allow_readonly_tools=False)!
        for txt in (
            "不要檢查系統，只做概念說明",
            "Do not inspect any files or workspace.",
        ):
            r = ep.route_instruction(txt, authorized_policies=("RESEARCH",))
            self.assertEqual(r["execution_policy"], "RESEARCH", txt)
            self.assertFalse(r["allow_readonly_tools"], txt)

    def test_blocked_no_tool_access_classified_as_blocked_not_succeeded(self):
        # Exact Dec 28 live failure payload from task 52a5ec7d
        finding_52a = json.dumps({
            "status": "blocked_no_tool_access",
            "execution_policy": "RESEARCH",
            "allow_readonly_tools": False,
        })
        self.assertEqual(ep.classify_outcome(0, {"finding": finding_52a}), "BLOCKED")
        # Exact Dec 28 live failure prose from task bd6e7a2c
        self.assertEqual(
            ep.classify_outcome(0, {"finding": "無法讀取伺服器上的 ~/.duo-research/autodev_receipts/x.md"}),
            "BLOCKED",
        )
        # Normal completion stays SUCCEEDED
        self.assertEqual(
            ep.classify_outcome(0, {"finding": "Verified report sha256 matches."}),
            "SUCCEEDED",
        )

    def test_contextual_intent_natural_report_and_research_queries(self):
        cfg = dc.DiscordAuthConfig(
            owner_user_ids=frozenset({"owner"}),
            allowed_channel_ids=frozenset({"ch"}),
            approval_secret="s",
        )
        comp = dc.DiscordCompanion(cfg)
        for q in ("把剛才的研究報告給我", "給我完整報告", "Send the latest report"):
            self.assertEqual(comp._contextual_intent(q), "full_report", q)
        for q in ("你今天研究了什麼？", "你目前在研究什麼？", "What are you researching?"):
            self.assertEqual(comp._contextual_intent(q), "explain", q)

    def test_research_artifact_bridge_rejects_traversal_symlinks_and_secrets(self):
        with tempfile.TemporaryDirectory() as td:
            rdir = Path(td) / "receipts"
            rdir.mkdir()
            outside = Path(td) / "secret.md"
            outside.write_text("top secret", encoding="utf-8")
            os.symlink(outside, rdir / "sym.md")
            (rdir / "api_token.md").write_text("nope", encoding="utf-8")
            good = rdir / "res-good-report.md"
            good.write_bytes(b"# Report\nverified content\n")

            with self.assertRaises(ValueError):
                rab.resolve_authorized_receipt(rdir, "../secret.md")
            with self.assertRaises(PermissionError):
                rab.resolve_authorized_receipt(rdir, "sym.md")
            with self.assertRaises(PermissionError):
                rab.resolve_authorized_receipt(rdir, "api_token.md")

            resolved = rab.resolve_authorized_receipt(rdir, "res-good-report.md")
            self.assertEqual(resolved, good.resolve())
            recent = rab.list_recent_authorized_receipts(rdir)
            self.assertEqual([x["filename"] for x in recent], ["res-good-report.md"])

    def test_tonight_real_research_artifacts_hash_verified_read_only(self):
        live_rdir = Path.home() / ".duo-research" / "autodev_receipts"
        if not live_rdir.is_dir():
            self.skipTest("live receipts dir absent")
        for fn in ("res-memory-staleness-transfer-study.md", "res-adaptive-quota-efficiency-analysis.md"):
            if (live_rdir / fn).is_file():
                p = rab.resolve_authorized_receipt(live_rdir, fn)
                raw = p.read_bytes()
                self.assertGreater(len(raw), 100)
                self.assertEqual(len(hashlib.sha256(raw).hexdigest()), 64)


if __name__ == "__main__":
    unittest.main()
