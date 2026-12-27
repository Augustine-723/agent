"""Negative-control tests for autodev repo, notification, and shared-lock isolation."""
import fcntl
import json
import os
import subprocess
import sys
import tempfile
import unittest

ENGINE_DIR = os.path.dirname(os.path.abspath(__file__))


class TestAutodevIsolationHardening(unittest.TestCase):
    def test_duo_autodev_repo_overrides_root(self):
        with tempfile.TemporaryDirectory() as td:
            env = dict(os.environ)
            env["DUO_AUTODEV_REPO"] = td
            env["DUO_AUTODEV_ROOT"] = "/should/not/be/used"
            env["PYTHONPATH"] = ENGINE_DIR
            p = subprocess.run(
                [sys.executable, "-c", "import autonomous_dev_loop as a; print(a.DEFAULT_ROOT)"],
                capture_output=True, text=True, env=env, check=True,
            )
            self.assertEqual(p.stdout.strip(), td)

    def test_isolated_state_dir_suppresses_live_discord_notify(self):
        with tempfile.TemporaryDirectory() as td:
            env = dict(os.environ)
            env["DUO_AUTODEV_STATE_DIR"] = td
            env.pop("DUO_DISABLE_DISCORD_NOTIFY", None)
            env.pop("DUO_ALLOW_ISOLATED_NOTIFY", None)
            env.pop("DUO_NOTIFY_SINK_FILE", None)
            env["PYTHONPATH"] = ENGINE_DIR
            # Run outside unittest module name in child process to prove non-test guard works!
            p = subprocess.run(
                [sys.executable, "-c", "import json, autonomous_dev_loop as a; print(json.dumps(a._notify_discord('info','k','s')))"],
                capture_output=True, text=True, env=env, check=True,
            )
            res = json.loads(p.stdout.strip())
            self.assertFalse(res["ok"])
            self.assertEqual(res["suppressed"], "isolated_state_dir")

    def test_notify_sink_redirects_notifications_locally(self):
        with tempfile.TemporaryDirectory() as td:
            sink = os.path.join(td, "notify_sink.jsonl")
            env = dict(os.environ)
            env["DUO_AUTODEV_STATE_DIR"] = td
            env["DUO_NOTIFY_SINK_FILE"] = sink
            env["PYTHONPATH"] = ENGINE_DIR
            p = subprocess.run(
                [sys.executable, "-c", "import json, autonomous_dev_loop as a; print(json.dumps(a._notify_discord('milestone','ev1','hello sink')))"],
                capture_output=True, text=True, env=env, check=True,
            )
            res = json.loads(p.stdout.strip())
            self.assertTrue(res["ok"])
            self.assertEqual(res["suppressed"], "isolated_sink")
            with open(sink, encoding="utf-8") as f:
                row = json.loads(f.readline())
            self.assertTrue(row["isolated_sink"])
            self.assertEqual(row["event_key"], "ev1")

    def test_adapter_uses_shared_autodev_lock_file(self):
        sys.path.insert(0, ENGINE_DIR)
        import research_backlog_adapter as rba
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "research.json")
            dst = os.path.join(td, "autodev_backlog.json")
            lock_file = os.path.join(td, "autodev.lock")
            with open(src, "w", encoding="utf-8") as f:
                json.dump({"items": [{"id": "lk-1", "status": "queued", "approved_for_autodev": True, "hypothesis": "h"}]}, f)
            rba.adapt_research_backlog(src, dst, max_new=1)
            self.assertTrue(os.path.isfile(lock_file))
            # Verify no separate autodev_backlog.json.lock was created
            self.assertFalse(os.path.exists(f"{dst}.lock"))


if __name__ == "__main__":
    unittest.main()
