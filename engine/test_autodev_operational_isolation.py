"""Failure-first tests against the scheduler at 0802095c; no live credentials."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import autonomous_dev_loop as adl

class OperationalIsolationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = self.root / "research"
        self.repo.mkdir()
        for args in (["init", "-q"], ["-c", "user.name=Test", "-c",
                      "user.email=test@example.invalid", "commit", "--allow-empty", "-qm", "base"]):
            subprocess.run(["git", *args], cwd=self.repo, check=True)
        self.pin = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.repo, text=True).strip()
        self.state = self.root / "state"
        self.env = dict(os.environ, HOME=str(self.root / "home"),
                        DUO_AUTODEV_REPO=str(self.repo),
                        DUO_AUTODEV_ROOT=str(self.root / "wrong-repo"),
                        DUO_AUTODEV_STATE_DIR=str(self.state),
                        DUO_AUTODEV_REPO_SHA=self.pin)
        self.env.pop("DUO_AUTODEV_DRY_RUN", None)
        self.env.pop("DUO_AUTODEV_ISOLATED", None)

    def cli(self, *args, env=None):
        p = subprocess.run([sys.executable, adl.__file__, *args],
                           env=env or self.env, text=True, capture_output=True, check=True)
        return json.loads(p.stdout)

    def test_dry_run_uses_explicit_repo_without_state_write(self):
        for action in ("--tick", "--pause", "--wake"):
            r = self.cli(action, "--dry-run")
            self.assertEqual(r["status"], "dry_run")
            self.assertEqual(r["repo"], str(self.repo))
            self.assertFalse(r["llm_invoked"])
            self.assertFalse(self.state.exists())

    def test_isolated_wrong_pin_fails_before_any_write(self):
        r = self.cli("--tick", env=dict(self.env, DUO_AUTODEV_REPO_SHA="0"*40))
        self.assertEqual(r["reason"], "isolated_repo_pin_mismatch")
        self.assertFalse(self.state.exists())

    def test_isolated_symlink_escape_rejected(self):
        self.state.mkdir()
        outside = self.root / "outside"
        outside.write_text("sentinel")
        (self.state / "autodev_state.json").symlink_to(outside)
        r = self.cli("--pause")
        self.assertEqual(r["reason"], "isolated_path_outside_state_dir")
        self.assertEqual(outside.read_text(), "sentinel")

    def test_isolated_notifier_suppressed_without_unittest_guard(self):
        script = "import autonomous_dev_loop as a,json; print(json.dumps(a._notify_discord('milestone','id','msg')))"
        p = subprocess.run([sys.executable, "-c", script], cwd=Path(adl.__file__).parent,
                           env=self.env, text=True, capture_output=True, check=True)
        self.assertEqual(json.loads(p.stdout)["suppressed"], "isolated_or_dry_run")
        self.assertFalse(self.state.exists())

    def test_replan_collision_never_executes_discarded_proposal(self):
        p = self.root / "controlled"
        p.mkdir()
        backlog = p / "backlog.json"
        backlog.write_text('{"objectives":[]}')
        lock = p / "worker.lock"
        calls = []
        def runner(agent, prompt, root, timeout):
            calls.append((agent, root))
            if len(calls) > 1:
                self.fail("discarded proposal must not execute")
            with adl._ctl_lock(lock):
                adl._write_json(backlog, {"objectives": [{"id": "AUTO-RACE", "status": "pending",
                    "prompt": "Existing independently approved objective", "agent": "agy"}]})
            return 0, json.dumps({"has_work":True, "id":"auto-race", "agent":"agy",
                                  "prompt":"A conflicting generated proposal for research."}), ""
        with patch.object(adl, "_check_host_headroom", return_value=(True,"ok")):
            r = adl.tick(repo_root=self.repo, state_path=p/"state.json", backlog_path=backlog,
                         lock_path=lock, receipts_dir=p/"receipts", memory_db_path=p/"mem.sqlite",
                         quota_ledger_path=p/"quota.json", cli_leases_dir=p/"leases",
                         agent_runner=runner, check_git=False, available_providers=["agy"])
        self.assertEqual(r["status"], "replan_concurrent_id_conflict")
        self.assertEqual(calls, [("agy",self.repo)])
        self.assertEqual(json.loads(backlog.read_text())["objectives"][0]["id"],"AUTO-RACE")

if __name__ == "__main__":
    unittest.main()
