"""Negative-control tests for all 7 operational blockers on feat/autodev-isolation-reconciled."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ENGINE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ENGINE_DIR)
import autonomous_dev_loop as adl  # noqa: E402
import research_backlog_adapter as rba  # noqa: E402


class TestOperationalBlockers(unittest.TestCase):
    def test_live_mode_wrong_repo_pin_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            repo.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.email", "t@t"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)
            (repo / "a.txt").write_text("hi", encoding="utf-8")
            subprocess.run(["git", "add", "a.txt"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, check=True)

            err = None
            old = os.environ.get("DUO_AUTODEV_REPO_SHA")
            os.environ["DUO_AUTODEV_REPO_SHA"] = "0" * 40
            try:
                err = adl._check_repo_pin(repo, required=False)
            finally:
                if old is None:
                    os.environ.pop("DUO_AUTODEV_REPO_SHA", None)
                else:
                    os.environ["DUO_AUTODEV_REPO_SHA"] = old
            self.assertEqual(err, "live_repo_pin_mismatch")

    def test_safe_objective_id_and_receipt_path_reject_traversal_and_symlink(self):
        with tempfile.TemporaryDirectory() as td:
            rdir = Path(td) / "receipts"
            rdir.mkdir()
            outside = Path(td) / "outside.md"
            outside.write_text("secret", encoding="utf-8")
            os.symlink(outside, rdir / "sym-obj.md")

            self.assertFalse(adl._safe_objective_id("../escape")[0])
            self.assertFalse(adl._safe_objective_id("a/b")[0])
            self.assertIsNone(adl._safe_receipt_path(rdir, "../escape")[0])
            self.assertEqual(adl._safe_receipt_path(rdir, "sym-obj")[1], "receipt_symlink_rejected")
            ok_p, ok_err = adl._safe_receipt_path(rdir, "valid-obj_1.2")
            self.assertIsNone(ok_err)
            self.assertEqual(ok_p, rdir.resolve() / "valid-obj_1.2.md")

    def test_notify_sink_bound_to_state_dir(self):
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "state"
            state.mkdir()
            outside = Path(td) / "escape.jsonl"
            link = state / "link.jsonl"
            os.symlink(outside, link)

            old = os.environ.get("DUO_NOTIFY_SINK_FILE")
            try:
                os.environ["DUO_NOTIFY_SINK_FILE"] = str(outside)
                self.assertEqual(adl._validated_notify_sink(state)[1], "notify_sink_outside_state_dir")
                os.environ["DUO_NOTIFY_SINK_FILE"] = str(link)
                self.assertEqual(adl._validated_notify_sink(state)[1], "notify_sink_symlink_rejected")
                good = state / "notify_sink.jsonl"
                os.environ["DUO_NOTIFY_SINK_FILE"] = str(good)
                p, err = adl._validated_notify_sink(state)
                self.assertIsNone(err)
                self.assertEqual(p, good.resolve())
            finally:
                if old is None:
                    os.environ.pop("DUO_NOTIFY_SINK_FILE", None)
                else:
                    os.environ["DUO_NOTIFY_SINK_FILE"] = old

    def test_adapter_dry_run_makes_zero_filesystem_changes_including_lock(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "research.json"
            src.write_text(json.dumps({
                "items": [{"id": "d-1", "status": "queued", "approved_for_autodev": True, "hypothesis": "h"}]
            }), encoding="utf-8")
            target_dir = Path(td) / "never_created"
            dst = target_dir / "autodev_backlog.json"
            res = rba.adapt_research_backlog(src, dst, dry_run=True, max_new=1)
            self.assertEqual(res["added_ids"], ["d-1"])
            self.assertFalse(target_dir.exists())
            self.assertFalse((target_dir / "autodev_ctl.lock").exists())

    def test_prose_receipt_does_not_qualify_as_objectively_verified(self):
        with tempfile.TemporaryDirectory() as td:
            rdir = Path(td) / "receipts"
            rdir.mkdir()
            state_dir = Path(td) / "state"
            state_dir.mkdir()
            repo = Path(td) / "repo"
            repo.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.email", "t@t"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)
            (repo / "a.txt").write_text("hi", encoding="utf-8")
            subprocess.run(["git", "add", "a.txt"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, check=True)

            bl = state_dir / "autodev_backlog.json"
            bl.write_text(json.dumps({"objectives": [{
                "id": "obj-prose-only",
                "status": "pending",
                "agent": "agy",
                "prompt": "Return prose only",
                "requires_objective_verification": True,
            }]}), encoding="utf-8")

            res = adl.tick(
                repo_root=repo,
                state_path=state_dir / "autodev_state.json",
                backlog_path=bl,
                lock_path=state_dir / "autodev.lock",
                receipts_dir=rdir,
                memory_db_path=state_dir / "mem.sqlite",
                quota_ledger_path=state_dir / "ql.json",
                check_git=False,
                available_providers=["agy"],
                agent_runner=lambda *a, **kw: (0, "I totally verified everything!", ""),
            )
            self.assertFalse(res["receipt"]["objective_verified"])
            self.assertEqual(res["receipt"]["outcome"], "COMPLETED_UNREVIEWED")

    def test_adapter_to_scheduler_contract_downgrades_unverified_prose(self):
        with tempfile.TemporaryDirectory() as td:
            rdir = Path(td) / "receipts"
            rdir.mkdir()
            state_dir = Path(td) / "state"
            state_dir.mkdir()
            repo = Path(td) / "repo"
            repo.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.email", "t@t"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)
            (repo / "a.txt").write_text("hi", encoding="utf-8")
            subprocess.run(["git", "add", "a.txt"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, check=True)

            src = state_dir / "research.json"
            bl = state_dir / "autodev_backlog.json"
            src.write_text(json.dumps({"items": [{
                "id": "adapted-prose-obj",
                "status": "queued",
                "approved_for_autodev": True,
                "hypothesis": "Prose claim without independent verification command.",
            }]}), encoding="utf-8")
            rba.adapt_research_backlog(src, bl, max_new=1)

            res = adl.tick(
                repo_root=repo,
                state_path=state_dir / "autodev_state.json",
                backlog_path=bl,
                lock_path=state_dir / "autodev.lock",
                receipts_dir=rdir,
                memory_db_path=state_dir / "mem.sqlite",
                quota_ledger_path=state_dir / "ql.json",
                check_git=False,
                available_providers=["agy"],
                agent_runner=lambda *a, **kw: (0, "Looks good to me!", ""),
            )
            self.assertFalse(res["receipt"]["objective_verified"])
            self.assertEqual(res["receipt"]["outcome"], "COMPLETED_UNREVIEWED")

    def test_verification_cmd_executes_independently_and_sets_objective_verified(self):
        with tempfile.TemporaryDirectory() as td:
            rdir = Path(td) / "receipts"
            rdir.mkdir()
            state_dir = Path(td) / "state"
            state_dir.mkdir()
            repo = Path(td) / "repo"
            repo.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.email", "t@t"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)
            (repo / "test_ok.py").write_text("import unittest\nclass T(unittest.TestCase):\n def test_p(self): self.assertEqual(1,1)\n", encoding="utf-8")
            subprocess.run(["git", "add", "test_ok.py"], cwd=repo, check=True)
            subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, check=True)

            bl = state_dir / "autodev_backlog.json"
            bl.write_text(json.dumps({"objectives": [{
                "id": "vcmd-pass-obj",
                "status": "pending",
                "agent": "agy",
                "prompt": "Check test_ok.py",
                "requires_objective_verification": True,
                "verification_cmd": ["python3", "-m", "unittest", "test_ok.py"],
            }]}), encoding="utf-8")
            res = adl.tick(
                repo_root=repo,
                state_path=state_dir / "autodev_state.json",
                backlog_path=bl,
                lock_path=state_dir / "autodev.lock",
                receipts_dir=rdir,
                memory_db_path=state_dir / "mem.sqlite",
                quota_ledger_path=state_dir / "ql.json",
                check_git=False,
                available_providers=["agy"],
                agent_runner=lambda *a, **kw: (0, "Checked.", ""),
            )
            self.assertTrue(res["receipt"]["objective_verified"])
            self.assertEqual(res["receipt"]["outcome"], "COMPLETED")


if __name__ == "__main__":
    unittest.main()
