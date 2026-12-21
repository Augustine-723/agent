"""Phase 1 reliability tests for task-scoped GPU leases, boot_id, and reconciliation."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import dual_host15
import dual_worker15
import studio


class OrcaPhase1ReliabilityTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_root = studio.ROOT
        studio.configure_development(self._tmp.name, 18798)
        self.workdir = Path(self._tmp.name) / "worker-root"
        self.workdir.mkdir()

    def tearDown(self):
        studio.ROOT = self._old_root
        self._tmp.cleanup()

    def _spec(self, run_id="run-p1-01", fp="fp-aaa"):
        return {
            "run_id": run_id,
            "host": "host-a",
            "fingerprint": fp,
            "workdir": str(self.workdir),
            "argv": ["python3", "-c", "print('ok')"],
            "device": None,
            "timeout_s": 30,
            "artifacts": ["out.json"],
            "frozen": {},
            "summary": None,
            "topic": "topic-p1",
            "wake_parent": None,
            "host_config": {"transport": "local", "python": "python3", "worker": "/tmp/w.py", "workdir": str(self.workdir)},
        }

    def test_launch_records_boot_id_and_deterministic_lease_token(self):
        spec = self._spec()
        st = dual_worker15.launch(spec, detached=False)
        self.assertEqual(st["state"], "LAUNCHING")
        self.assertTrue(st["boot_id"])
        self.assertEqual(st["lease_token"], dual_worker15.make_lease_token(spec, st["boot_id"]))
        # Re-launching identical identity returns persisted status without overwrite.
        st2 = dual_worker15.launch(spec, detached=False)
        self.assertEqual(st2["lease_token"], st["lease_token"])
        # Different fingerprint must be rejected.
        with self.assertRaises(ValueError):
            dual_worker15.launch(self._spec(fp="fp-bbb"), detached=False)

    def test_reconcile_reattaches_without_relaunch_and_rejects_lease_mismatch(self):
        spec = self._spec()
        token = dual_worker15.make_lease_token(spec, "boot-1")
        with studio.db() as c:
            dual_host15.init(c)
            c.execute(
                "INSERT INTO dual_runs15 VALUES(?,?,?,?,?,?,0,?)",
                (spec["run_id"], spec["fingerprint"], json.dumps(spec), "host-a", "UNKNOWN",
                 json.dumps({"run_id": spec["run_id"], "host": "host-a", "fingerprint": spec["fingerprint"],
                             "state": "RUNNING", "boot_id": "boot-1", "lease_token": token}), 1.0),
            )
        # Re-attach matching worker snapshot.
        now = __import__("time").time()
        with mock.patch.object(dual_host15, "call", return_value={
            "run_id": spec["run_id"], "host": "host-a", "fingerprint": spec["fingerprint"],
            "state": "RUNNING", "boot_id": "boot-1", "lease_token": token, "updated_at": now,
        }) as call_mock:
            res = dual_host15.reconcile(spec["run_id"])
            self.assertEqual(res["action"], "reattached")
            self.assertEqual(res["lease_token"], token)
            call_mock.assert_called_once()
            self.assertEqual(call_mock.call_args.args[1], "status")

        # Mismatched lease token must fail loudly.
        with mock.patch.object(dual_host15, "call", return_value={
            "run_id": spec["run_id"], "host": "host-a", "fingerprint": spec["fingerprint"],
            "state": "RUNNING", "boot_id": "boot-2", "lease_token": "deadbeef" * 3, "updated_at": now,
        }):
            with self.assertRaises(ValueError):
                dual_host15.reconcile(spec["run_id"])

        # Offline host transitions safely without relaunch.
        with mock.patch.object(dual_host15, "call", side_effect=OSError("ssh timeout")):
            res = dual_host15.reconcile(spec["run_id"])
            self.assertEqual(res["action"], "still_offline")

    def test_preflight_skill_present(self):
        skill = Path(__file__).resolve().parent.parent / "skills" / "ml-experiment-preflight" / "SKILL.md"
        self.assertTrue(skill.is_file())
        self.assertGreater(skill.stat().st_size, 200)


if __name__ == "__main__":
    unittest.main()
