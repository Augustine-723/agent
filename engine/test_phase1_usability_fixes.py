"""Phase 1 acceptance tests reproducing Dec 28 failures & verifying real runtime19 contract."""
import base64
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

import discord_companion as dc
import execution_policy as ep
import research_artifact_bridge as rab
import runtime19
import studio


class TestPhase1UsabilityFixes(unittest.TestCase):
    def test_readonly_routing_and_explicit_tool_denial_semantics(self):
        for txt in (
            "唯讀讀取剛才的研究報告，禁止修改",
            "把剛才的研究報告給我，不修改任何檔案",
            "Please do a read-only check of the latest research report, no modifications.",
            "檢查目前排程狀態，不得修改",
        ):
            r = ep.route_instruction(txt, authorized_policies=("RESEARCH",))
            self.assertEqual(r["execution_policy"], "RESEARCH", txt)
            self.assertTrue(r["allow_readonly_tools"], txt)

        # Explicit read / tool denials MUST remain fail-closed!
        for txt in (
            "不要檢查系統，只做概念說明",
            "禁止讀取伺服器檔案",
            "不要讀取任何設定檔",
            "禁止使用工具，純文字回答",
            "Do not read any files.",
            "Do not use tools for this analysis.",
            "Do not inspect any files or workspace.",
        ):
            r = ep.route_instruction(txt, authorized_policies=("RESEARCH",))
            self.assertEqual(r["execution_policy"], "RESEARCH", txt)
            self.assertFalse(r["allow_readonly_tools"], txt)

    def test_blocked_no_tool_access_classified_as_blocked_not_succeeded(self):
        finding_52a = json.dumps({
            "status": "blocked_no_tool_access",
            "execution_policy": "RESEARCH",
            "allow_readonly_tools": False,
        })
        self.assertEqual(ep.classify_outcome(0, {"finding": finding_52a}), "BLOCKED")
        self.assertEqual(
            ep.classify_outcome(0, {"finding": "無法讀取伺服器上的 ~/.duo-research/autodev_receipts/x.md"}),
            "BLOCKED",
        )
        self.assertEqual(
            ep.classify_outcome(0, {"finding": "Verified report sha256 matches."}),
            "SUCCEEDED",
        )

    def test_contextual_intent_distinguishes_retrieval_from_new_research(self):
        cfg = dc.DiscordAuthConfig(
            owner_user_ids=frozenset({"owner"}),
            allowed_channel_ids=frozenset({"ch"}),
            approval_secret="s",
        )
        comp = dc.DiscordCompanion(cfg)
        for q in ("把剛才的研究報告給我", "給我完整報告", "Send me the latest report"):
            self.assertEqual(comp._contextual_intent(q), "full_report", q)
        # New research requests containing "研究報告" / "research report" MUST NOT be intercepted!
        for q in (
            "幫我研究記憶衰減並寫一份研究報告",
            "Please write a new research report on adaptive routing",
            "幫我產出關於配額排程的研究報告",
        ):
            self.assertNotEqual(comp._contextual_intent(q), "full_report", q)
        # Research status queries resolve to autodev_status, NOT unrelated Discord tasks!
        for q in ("你今天研究了什麼？", "你目前在研究什麼？", "What are you researching?"):
            self.assertEqual(comp._contextual_intent(q), "autodev_status", q)

    def test_real_runtime19_registration_and_dec28_full_reports(self):
        live_rdir = Path.home() / ".duo-research" / "autodev_receipts"
        brain_root = Path.home() / ".gemini" / "antigravity-cli" / "brain"
        if not (live_rdir / "res-memory-staleness-transfer-study.md").is_file():
            self.skipTest("Dec 28 receipts absent")

        orig_root = studio.ROOT
        with tempfile.TemporaryDirectory() as td:
            studio.ROOT = Path(td)
            try:
                proj = "p1-dec28-accept"
                runtime19.project(proj, "Dec 28 Accept", "Verify full research report registration")
                r1 = rab.register_receipt_as_deliverable(
                    runtime19,
                    project_id=proj,
                    task_id="task-mem-study",
                    receipts_dir=live_rdir,
                    filename="res-memory-staleness-transfer-study.md",
                    allowed_artifact_dirs=(brain_root,),
                )
                r2 = rab.register_receipt_as_deliverable(
                    runtime19,
                    project_id=proj,
                    task_id="task-quota-study",
                    receipts_dir=live_rdir,
                    filename="res-adaptive-quota-efficiency-analysis.md",
                    allowed_artifact_dirs=(brain_root,),
                )
                # Verify BOTH linked full reports (11,351 & 10,455 bytes) were registered, NOT short receipts!
                self.assertEqual(r1["source_kind"], "linked_full_report")
                self.assertEqual(r2["source_kind"], "linked_full_report")
                self.assertEqual(r1["bytes"], 11351)
                self.assertEqual(r2["bytes"], 10455)

                # Verify task ownership isolation & exact SHA-256 byte round-trip after fresh lookup
                d1 = runtime19.deliverables(proj, task_id="task-mem-study")
                d2 = runtime19.deliverables(proj, task_id="task-quota-study")
                self.assertEqual(len(d1), 1)
                self.assertEqual(len(d2), 1)
                self.assertEqual(d1[0]["sha256"], r1["sha256"])
                self.assertEqual(d2[0]["sha256"], r2["sha256"])
                p1_path = runtime19.open_deliverable(proj, "res-memory-staleness-transfer-study.md", task_id="task-mem-study")
                p2_path = runtime19.open_deliverable(proj, "res-adaptive-quota-efficiency-analysis.md", task_id="task-quota-study")
                b1 = Path(p1_path[0] if isinstance(p1_path, tuple) else p1_path).read_bytes()
                b2 = Path(p2_path[0] if isinstance(p2_path, tuple) else p2_path).read_bytes()
                self.assertEqual(len(b1), 11351)
                self.assertEqual(len(b2), 10455)
                self.assertEqual(hashlib.sha256(b1).hexdigest(), r1["sha256"])
                self.assertEqual(hashlib.sha256(b2).hexdigest(), r2["sha256"])
            finally:
                studio.ROOT = orig_root

    def test_bridge_rejects_traversal_symlinks_and_secrets(self):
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
            self.assertEqual(rab.resolve_authorized_receipt(rdir, "res-good-report.md"), good.resolve())

    def test_handle_message_autodev_status_and_full_report_restart_journey(self):
        with tempfile.TemporaryDirectory() as td:
            rdir = Path(td) / "receipts"
            rdir.mkdir()
            art_dir = Path(td) / "allowed_reports"
            art_dir.mkdir()
            full_report_bytes = b"# Full Research Report\n" + (b"evidence line\n" * 40)
            full_path = art_dir / "full-study.md"
            full_path.write_bytes(full_report_bytes)
            receipt_path = rdir / "res-latest-study.md"
            receipt_path.write_text(
                f"# res-latest-study\nSee complete report: [full-study.md](file://{full_path})\n",
                encoding="utf-8",
            )
            db_path = Path(td) / "companion.sqlite"
            old_state = os.environ.get("DUO_AUTODEV_STATE_DIR")
            os.environ["DUO_AUTODEV_STATE_DIR"] = td
            (Path(td) / "autodev_ctl.lock").touch()
            (Path(td) / "autodev_state.json").write_text(json.dumps({"sessions": []}))
            (Path(td) / "autodev_backlog.json").write_text(json.dumps({"objectives": []}))
            old_rdir = os.environ.get("DUO_AUTODEV_RECEIPTS_DIR")
            old_adir = os.environ.get("DUO_ALLOWED_ARTIFACT_DIRS")
            os.environ["DUO_AUTODEV_RECEIPTS_DIR"] = str(rdir)
            os.environ["DUO_ALLOWED_ARTIFACT_DIRS"] = str(art_dir)
            try:
                cfg = dc.DiscordAuthConfig(
                    owner_user_ids=frozenset({"owner-1"}),
                    allowed_channel_ids=frozenset({"ch-1"}),
                    approval_secret="sec",
                )
                # 1. autodev_status handled inside real handle_message()
                comp1 = dc.DiscordCompanion(cfg, watched_tasks=dc.SQLiteWatchedTasks(str(db_path)))
                r_stat = comp1.handle_message(
                    user_id="owner-1",
                    channel_id="ch-1",
                    text="你目前在研究什麼？",
                    request_id="req-stat-1",
                )
                self.assertTrue(r_stat["ok"])
                self.assertEqual(r_stat["action"], "autodev_research_query")

                # 2. Simulate restart: fresh DiscordCompanion instance retrieves full authorized report attachment
                comp2 = dc.DiscordCompanion(cfg, watched_tasks=dc.SQLiteWatchedTasks(str(db_path)))
                r_rep = comp2.handle_message(
                    user_id="owner-1",
                    channel_id="ch-1",
                    text="把剛才的研究報告給我",
                    request_id="req-rep-1",
                )
                self.assertTrue(r_rep["ok"])
                self.assertEqual(r_rep["action"], "context_full_report")
                self.assertEqual(r_rep["source_kind"], "linked_full_report")
                self.assertEqual(len(r_rep["attachments"]), 1)
                att = r_rep["attachments"][0]
                self.assertEqual(att["filename"], "res-latest-study.md")
                self.assertEqual(att["bytes"], full_report_bytes)
                self.assertEqual(att["sha256"], hashlib.sha256(full_report_bytes).hexdigest())
                self.assertTrue(r_rep["deliver_attachments"])

                # 3. Verify ACTUAL discord_live_bot sender path accepts verified bytes & rejects tampered SHA
                import discord_live_bot as dlb
                items, failed = dlb.prepare_direct_reply_attachments(r_rep)
                self.assertEqual(failed, [])
                self.assertEqual(len(items), 1)
                self.assertEqual(items[0][0], "res-latest-study.md")
                self.assertEqual(items[0][1], full_report_bytes)

                tampered = dict(r_rep, attachments=[{"filename": "res-latest-study.md", "bytes": b"tampered", "sha256": att["sha256"]}])
                t_items, t_failed = dlb.prepare_direct_reply_attachments(tampered)
                self.assertEqual(t_items, [])
                self.assertEqual(t_failed, ["res-latest-study.md"])
            finally:
                if old_state is None:
                    os.environ.pop("DUO_AUTODEV_STATE_DIR", None)
                else:
                    os.environ["DUO_AUTODEV_STATE_DIR"] = old_state
                if old_rdir is None:
                    os.environ.pop("DUO_AUTODEV_RECEIPTS_DIR", None)
                else:
                    os.environ["DUO_AUTODEV_RECEIPTS_DIR"] = old_rdir
                if old_adir is None:
                    os.environ.pop("DUO_ALLOWED_ARTIFACT_DIRS", None)
                else:
                    os.environ["DUO_ALLOWED_ARTIFACT_DIRS"] = old_adir


if __name__ == "__main__":
    unittest.main()
