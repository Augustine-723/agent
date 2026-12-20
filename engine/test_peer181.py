import hashlib
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import adapters17
import chat114
import director18
import dispatch17
import peer181 as peer
import research17 as store
import studio


class Peer181Tests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(studio, "ROOT", self.root))
        peer.start("pilot")

    def external(self, *, metrics=0.5):
        adapters17.register("pilot", "external", "agy", "external-1")
        peer.attach_external("pilot", "external")
        root = director18.job_path("pilot", "external") / "external"
        root.mkdir(parents=True)
        result = b"test report"
        (root / "report.txt").write_bytes(result)
        return {"project_id": "pilot", "task_id": "external", "agent_id": "agy", "session_id": "external-1",
                "iteration_id": 0, "status": "SUCCEEDED", "result_summary": "review the benchmark",
                "artifact_paths": [{"path": "report.txt", "bytes": len(result),
                                    "sha256": hashlib.sha256(result).hexdigest()}],
                "metrics": {"mean_mse": metrics}, "git_commit": "a" * 40, "failure_reason": "",
                "completed_at": time.time(), "idempotency_key": "manifest-1"}

    def test_external_listener_deduplicates_and_rejects_forgery(self):
        manifest = self.external()
        with self.assertRaises(ValueError):
            peer.external_completion(manifest | {"agent_id": "codex"})
        with self.assertRaises(ValueError):
            peer.external_completion(manifest | {"artifact_paths": [
                {"path": "/etc/passwd", "bytes": 0, "sha256": "0" * 64}]})
        self.assertIs(peer.external_completion(manifest), True)
        self.assertIs(peer.external_completion(manifest), False)
        self.assertEqual(peer.step("pilot"), "REVIEW_PENDING")
        with self.assertRaises(ValueError):
            peer.external_completion(manifest | {"result_summary": "modified"})
        with store.transaction(write=False) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM chat114").fetchone()[0], 1)

    def test_external_manifest_file_watch_and_approval_transition(self):
        manifest = self.external()
        first = manifest | {"status": "BLOCKED_APPROVAL", "idempotency_key": "approval", "completed_at": time.time()-5}
        root = director18.job_path("pilot", "external") / "external"
        (root / "completion.json").write_text(json.dumps(first))
        self.assertEqual(peer.step("pilot"), "COLLECTING_EVIDENCE")
        self.assertEqual(peer.step("pilot"), "BLOCKED_APPROVAL")
        (root / "completion.json").write_text(json.dumps(manifest))
        self.assertEqual(peer.step("pilot"), "COLLECTING_EVIDENCE")
        self.assertEqual(peer.step("pilot"), "REVIEW_PENDING")

    def test_intersection_ownership_exclusion_and_source_safety(self):
        with self.assertRaises(ValueError):
            peer.start("final_cc_2026")
        with self.assertRaises(ValueError):
            peer.compile_prompt("goal", "rm -rf /", {}, {})
        prompt = peer.compile_prompt("goal", "rate-020", {}, {"experiment_plan": "arbitrary command"})
        self.assertIn("one CPU", prompt)
        self.assertIn("Use no tools", prompt)

    def test_supervised_approval_pause_resume(self):
        peer.start("supervised", mode="SUPERVISED")
        self.assertEqual(peer.step("supervised"), "BLOCKED_APPROVAL")
        state = peer.status("supervised")
        peer.approve("supervised", state["data"]["task"])
        peer.pause("supervised", True)
        self.assertEqual(peer.step("supervised"), "PAUSED")
        self.assertIsNone(dispatch17._take({"agy": True}, "supervised"))
        peer.pause("supervised", False)
        self.assertEqual(peer.step("supervised"), "DISPATCHING")

    def test_model_failure_recovery_preserves_completed_turns(self):
        peer.external_completion(self.external())
        peer.step("pilot")
        with store.transaction() as db:
            job = chat114.last(db, "pilot")
            job.update(state="interrupted", hint="restarted")
            job["peer"]["answers"]["independent:o"] = "already saved"
            chat114.save(db, job)
        self.assertEqual(peer.step("pilot"), "REVIEW_PENDING")
        with store.transaction(write=False) as db:
            self.assertEqual(chat114.last(db, "pilot")["peer"]["answers"]["independent:o"], "already saved")

    def test_preview_restart_preserves_live_review_lease(self):
        peer.external_completion(self.external())
        peer.step("pilot")
        with store.transaction() as db:
            job = chat114.last(db, "pilot")
            job.update(state="running", turn_expires=time.time() + 60)
            chat114.save(db, job)
        chat114.init()
        with store.transaction(write=False) as db:
            self.assertEqual(chat114.last(db, "pilot")["state"], "running")

    def test_quota_pause_and_recovery_without_duplicate_chat(self):
        peer.external_completion(self.external())
        peer.step("pilot")
        with store.transaction() as db:
            job = chat114.last(db, "pilot")
            job.update(state="quota_paused", hint="额度")
            chat114.save(db, job)
        with patch.object(peer.orch, "quota_status", return_value={"all_exhausted": True, "available": {}}):
            self.assertEqual(peer.step("pilot"), "QUOTA_PAUSED")
        with patch.object(peer.orch, "quota_status", return_value={"all_exhausted": False, "available": {"o": True, "g": True}}):
            self.assertEqual(peer.step("pilot"), "REVIEW_PENDING")

    def test_invalid_consensus_cannot_dispatch(self):
        peer.external_completion(self.external())
        peer.step("pilot")
        with store.transaction() as db:
            _, data = peer.load(db, "pilot")
            data["decision"] = {"experiment_plan": "baseline"}
            peer.save(db, "pilot", "CONSENSUS", data)
        self.assertEqual(peer.step("pilot"), "FAILED")
        with self.assertRaises(ValueError):
            chat114.validate_decision('{"experiment_plan":"baseline"}', peer.SCHEMA)

    def test_goal_stops_before_review(self):
        peer.step("pilot")
        with store.transaction() as db:
            _, data = peer.load(db, "pilot")
            data["receipt"] = {"metrics": {"mean_mse": 0.00001}, "idempotency_key": "local",
                               "status": "SUCCEEDED", "git_commit": "a" * 40}
            peer.save(db, "pilot", "COLLECTING_EVIDENCE", data)
        self.assertEqual(peer.step("pilot"), "GOAL_REACHED")
        self.assertEqual(peer.step("pilot"), "GOAL_REACHED")

    def test_agent_failure_event_is_not_success(self):
        peer.step("pilot")
        with store.transaction() as db:
            db.execute("UPDATE dispatch17 SET state='FAILED',reason='CLI exited with an error',exit_code=9")
        self.assertEqual(peer.step("pilot"), "FAILED")
        result = peer.status("pilot")["receipts"][0]
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["artifact_paths"], [])

    def test_agent_busy_keeps_queue_and_unknown_is_recoverable(self):
        peer.step("pilot")
        with patch.object(dispatch17, "tick", return_value={"state": "IDLE"}):
            self.assertEqual(peer.step("pilot"), "WAITING_AGENT")
        with store.transaction() as db:
            db.execute("UPDATE dispatch17 SET state='FAILED',reason='dispatch outcome unknown after timeout'")
        self.assertEqual(peer.step("pilot"), "RECOVERING")
        self.assertEqual(peer.status("pilot")["receipts"][0]["status"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
