import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import design18
import director18 as director
import dispatch17
import remote18
import research17 as workers
import soak18
import studio
import training18


class Director18Tests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(studio, "ROOT", self.root))

    def make_case(self, project="test", rounds=3, mode="AUTONOMOUS"):
        return director.pilot(project, rounds=rounds, mode=mode)

    def finish_baseline(self):
        with workers.transaction() as db:
            row = db.execute("SELECT * FROM director18 WHERE project='test'").fetchone()
            director.update(db, row, "DECIDE", result={"metrics": training18.evaluate([[0, 0, 0], [0, 0, 0]])})
        return director.tick("test")

    def test_manual_supervised_and_protected_scope(self):
        manual = self.make_case("manual", mode="MANUAL")
        supervised = self.make_case("supervised", mode="SUPERVISED")
        self.assertEqual(director.tick("manual"), "STOPPED")
        self.assertEqual(director.tick("supervised"), "WAIT_APPROVAL")
        with self.assertRaises(ValueError):
            director.approve("manual", manual["id"])
        with self.assertRaises(ValueError):
            self.make_case("FINAL_CC_2026")
        director.approve("supervised", supervised["id"])
        self.assertEqual(director.status("supervised")[0]["phase"], "STAGE")

    def test_evidence_paired_promotion_and_next_round(self):
        self.make_case()
        plan = self.finish_baseline()
        self.assertEqual(plan["method"], "single_factor")
        row = director.status("test")[1]
        self.assertEqual(len(row["payload"]["evidence"]), 1)
        with workers.transaction() as db:
            state = db.execute("SELECT * FROM director18 WHERE id=?", (row["id"],)).fetchone()
            director.update(db, state, "DECIDE", result={"metrics": training18.evaluate([[2,-3,0.7],[2,-3,0.7]])},
                            review={"finding": "held-out independently checked", "verdict": "promote"})
        self.assertEqual(director.tick("test")["method"], "multi_factor")
        self.assertEqual(director.status("test")[1]["payload"]["promotion"], "promoted")

    def test_unavailable_quota_is_resumable_and_failures_are_bounded(self):
        self.make_case()
        self.finish_baseline()
        fail = lambda payload, **kwargs: {"result": None, "reason": "CLI failure", "agent": "codex"}
        self.assertEqual(director.tick("test", available={}, execute=lambda *a, **kw: None), "ENGINEER")
        self.assertIn("unavailable", director.status("test")[1]["payload"]["waiting"])
        self.assertEqual(director.tick("test", available={"codex": True}, execute=fail), "ENGINEER")
        self.assertEqual(director.tick("test", available={"codex": True}, execute=fail), "BLOCKED")
        self.assertEqual(director.status("test")[1]["payload"]["agent_failures"], 2)

    def test_controller_restart_cannot_replay_agent(self):
        self.make_case()
        plan = self.finish_baseline()
        with workers.transaction() as db:
            db.execute("UPDATE director18 SET claim='lost',expires=0 WHERE id=?", (plan["next"],))
        self.assertEqual(director.tick("test", execute=lambda *a, **kw: self.fail("replayed")), "BLOCKED")

    def test_recover_training_receipt_after_launch_crash(self):
        row = self.make_case()
        job = director.job_path("test", row["id"])
        job.mkdir(parents=True)
        (job / "started").touch()
        (job / "lease.json").write_text("{}")
        with workers.transaction() as db:
            db.execute("UPDATE director18 SET phase='LAUNCH',claim='lost',expires=0 WHERE id=?", (row["id"],))
        self.assertEqual(director.tick("test"), "WATCH")

    def test_paired_evaluation_validates_weights_and_evaluation_sources(self):
        metric = training18.evaluate([[2,-3,0.7],[2,-3,0.7]])
        self.assertEqual(len(metric["paired"]), 4)
        self.assertLess(metric["mean_mse"], 0.005)
        with self.assertRaises(ValueError):
            training18.evaluate([[float("nan"),0,0],[0,0,0]])

    def test_resource_conflict_defers_before_remote_launch(self):
        self.make_case()
        with workers.transaction() as db:
            db.execute("UPDATE director18 SET phase='LAUNCH',payload=?",
                       (json.dumps({"ssh_alias": "test-host"}),))
        with patch.object(remote18, "request", return_value={"external_training": True}) as remote:
            self.assertEqual(director.tick("test"), "LAUNCH")
            remote.assert_called_once_with("test-host", {"action": "probe"})
        self.assertIn("external training", director.status("test")[0]["payload"]["waiting"])

    def test_ssh_drop_and_fencing_preserve_result_state(self):
        task = self.make_case()["id"]
        path = director.job_path("test", task)
        path.mkdir(parents=True)
        row = {"project": "test", "id": task, "expires": time.time() + 30}
        with patch.object(remote18, "collect", side_effect=ValueError("SSH dropped")):
            self.assertIsNone(director.watch(row, {"ssh_alias": "worker"}))
            with self.assertRaisesRegex(ValueError, "retain lease"):
                director.watch(row | {"expires": 0}, {"ssh_alias": "worker"})

    def test_factorial_pairing_and_ablation(self):
        control = {"rate": 0.05, "momentum": 0}
        factors = {"rate": 0.15, "momentum": 0.5}
        factorial = design18.matrix("multi_factor", control, factors)
        self.assertEqual(len(factorial), 4)
        observations = {cell["id"]: {"24-85": 1 - 0.1 * len(cell["active"])} for cell in factorial}
        self.assertAlmostEqual(design18.paired_effects(factorial, observations)["rate"]["mean_delta"], -0.1)
        self.assertEqual(len(design18.matrix("ablation", control, factors)), 3)
        with self.assertRaises(ValueError):
            design18.paired_effects(factorial, {key: {} for key in observations})

    def test_agy_response_fallback_keeps_strict_schema(self):
        payload = {"finding": "reviewed", "next_step": "ablate", "verdict": "hold"}
        stdout = json.dumps({"event": "result", "result": {"conversation_id": "new-session",
                            "status": "SUCCESS", "response": "Review completed.\n" + json.dumps(payload)}})
        result, session, reason, code = dispatch17.parse_result(
            "agy", stdout, "", 0, response_schema=director.REVIEW_SCHEMA)
        self.assertEqual((result, session, reason, code), (payload, "new-session", "", 0))

    def test_soak_repeated_event_slot_is_idempotent(self):
        with patch.object(director, "tick", return_value="STAGE") as invoke:
            first = soak18.step(now=1000)
            self.assertEqual(first["slot"], 0)
            duplicate = soak18.step(now=1001)
            self.assertTrue(duplicate["duplicate"])
            invoke.assert_called_once()


if __name__ == "__main__":
    unittest.main()
