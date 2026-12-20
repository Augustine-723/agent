import concurrent.futures
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import adapters17
import dispatch17
import orchestrator16 as orch
import preflight17
import research17 as workers
import scheduler15
import studio
import worker17


class Research17Test(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(studio, "ROOT", Path(root)))
        Path(root, ".duo-development").touch()
        self.create_project("pilot")
        self.gpu = {"cpu": 8, "ram_mib": 4096, "disk_mib": 8000,
                    "gpus": {"GPU-test": {"vram_mib": 2048, "external_busy": False}}}
        self.need = {"cpu": 2, "ram_mib": 1024, "disk_mib": 500, "vram_mib": 1024}

    def create_project(self, project, mode="AUTONOMOUS", rounds=3):
        orch.upsert_project(project, project, "Run synthetic evaluations", mode="managed", owner="duo",
                            config={"dispatch17": {"mode": mode, "agents": ["codex", "agy"],
                                                   "max_rounds": rounds, "max_tasks": 8,
                                                   "seconds": 20, "retry_limit": 1}})

    def enqueue(self, task, *, project="pilot", dependencies=(), **kwargs):
        return workers.enqueue(project, task, command=["synthetic", task], resources=self.need,
                               dependencies=dependencies, **kwargs)

    def test_host_lifecycle_and_checkpoint_recovery(self):
        now = time.time()
        self.assertEqual(workers.heartbeat("A", "s1", self.gpu, now=now), "ONLINE")
        self.enqueue("first", max_attempts=2)
        claim = workers.claim("A", "s1", now=now)
        self.assertEqual(workers.heartbeat("A", "s1", self.gpu, "drain", now=now), "DRAINING")
        with self.assertRaises(ValueError):
            workers.heartbeat("A", "s1", self.gpu, "offline", now=now)
        self.assertEqual(workers.tick(now=now + 181), {"expired_hosts": 1})
        self.assertEqual(workers.snapshot()["hosts"][0]["state"], "UNEXPECTED_OFFLINE")
        self.assertEqual(workers.heartbeat("A", "s2", self.gpu, now=now + 182), "RECOVERING")
        self.assertIsNone(workers.claim("A", "s2", now=now + 182))
        with self.assertRaises(ValueError):
            workers.report("pilot", "first", "A", "s1", claim["lease"], "completed")
        checkpoint = {"path": "test.ckpt", "sha256": "a" * 64, "bytes": 1}
        self.assertEqual(workers.report("pilot", "first", "A", "s2", claim["lease"],
                                        "verified_stopped", checkpoint=checkpoint), "queued")
        self.assertEqual(workers.heartbeat("A", "s2", self.gpu, "offline", now=now + 183), "EXPECTED_OFFLINE")
        self.assertEqual(workers.tick(now=now + 500), {"expired_hosts": 0})
        workers.heartbeat("B", "b1", self.gpu, now=now + 500)
        retry = workers.claim("B", "b1", now=now + 500)
        self.assertEqual(retry["checkpoint"], checkpoint)
        self.assertEqual(workers.report("pilot", "first", "B", "b1", retry["lease"], "failed"), "blocked")

    def test_gpu_lock_is_atomic_across_controller_processes(self):
        workers.heartbeat("A", "s1", self.gpu)
        self.enqueue("first")
        self.enqueue("second")

        def claim():
            args = [sys.executable, str(Path(__file__).with_name("research17ctl.py")),
                    "--dev-state", str(studio.ROOT), "--port", "18757", "claim"]
            outcome = subprocess.run(args, input='{"host":"A","session":"s1"}', text=True,
                                     capture_output=True, check=True, timeout=15)
            return json.loads(outcome.stdout)

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.map(lambda _: claim(), range(2))
        self.assertEqual(sum(result is not None for result in (first, second)), 1)
        with self.assertRaises(ValueError):
            orch.acquire_lock("gpu:A", "antigravity", "external")

    def test_dag_external_occupancy_dedup_and_scope(self):
        self.create_project("other")
        self.create_project("final_cc_2026")
        root = self.enqueue("first")
        self.assertEqual(workers.enqueue("pilot", "duplicate", command=["synthetic", "first"], resources=self.need), root)
        with self.assertRaises(ValueError):
            self.enqueue("foreign", project="other", dependencies=[root])
        with self.assertRaises(ValueError):
            self.enqueue("protected", project="final_cc_2026")
        self.enqueue("dependent", dependencies=[root], priority=100)
        self.gpu["gpus"]["GPU-test"]["external_busy"] = True
        workers.heartbeat("A", "s1", self.gpu)
        self.assertIsNone(workers.claim("A", "s1"))
        self.gpu["gpus"]["GPU-test"]["external_busy"] = False
        workers.heartbeat("A", "s1", self.gpu)
        claim = workers.claim("A", "s1")
        self.assertEqual(claim["task"], root)
        args = ("pilot", root, "A", "s1", claim["lease"], "completed")
        self.assertEqual(workers.report(*args, result={"score": 1}), "completed")
        self.assertEqual(workers.report(*args, result={"score": 1}), "duplicate")
        self.assertEqual(workers.claim("A", "s1")["task"], "dependent")

    def test_external_agent_handover_requires_consent(self):
        orch.upsert_project("external", "External", "Monitor")
        adapters17.register("external", "live", "agy", "independent-session")
        self.assertTrue(adapters17.observe("external", "live", "agy", observation="running"))
        with self.assertRaises(ValueError):
            adapters17.handover("external", "live", "agy", "codex")
        adapters17.register("pilot", "review", "agy", "standalone")
        with self.assertRaises(ValueError):
            adapters17.handover("pilot", "review", "agy", "codex", approve=True)
        adapters17.handover("pilot", "review", "agy", "codex", context={"goal": "review"})
        adapters17.handover("pilot", "review", "agy", "codex", approve=True)
        self.assertTrue(adapters17.observe("pilot", "review", "codex", observation="receipt confirmed"))

    def test_three_round_dispatch_with_quota_recovery_and_handoff(self):
        evidence = {"latest_valid_results": {"metric": 1}}
        first = dispatch17.observe("pilot", "experiment_completed", evidence)
        self.assertEqual(dispatch17.observe("pilot", "experiment_completed", evidence), first)
        self.assertEqual(dispatch17.tick(availability={})["state"], "IDLE")

        def execute(row):
            context = json.loads(row["context"])
            if row["round"] > 1:
                self.assertEqual(context["previous_round"]["result"]["finding"], "verified")
            if row["round"] == 1:
                self.assertEqual(row["task_id"], first)
            return {"finding": "verified", "next_step": "test next hypothesis"}, "test-session", "", 0

        for agent in ("codex", "agy", "codex"):
            result = dispatch17.tick(execute=execute, availability={"codex": True, "agy": True})
            self.assertEqual((result["state"], result["agent"]), ("COMPLETED", agent))
        self.assertIsNone(result["next_task"])
        self.assertEqual(len(dispatch17.status("pilot")), 3)

    def test_approval_and_recovery(self):
        self.create_project("manual", "MANUAL")
        self.create_project("supervised", "SUPERVISED")
        manual = dispatch17.observe("manual", "new_strategy", {"finding": 1})
        supervised = dispatch17.observe("supervised", "stagnation", {"finding": 1})
        with self.assertRaises(ValueError):
            dispatch17.approve("manual", manual)
        dispatch17.approve("supervised", supervised)
        running = dispatch17._take({"codex": True})
        self.assertEqual(running["state"], "QUEUED")
        self.assertIsNone(dispatch17._take({"codex": True}))
        with workers.transaction() as db:
            db.execute("UPDATE dispatch17 SET expires=0 WHERE task_id=?", (supervised,))
        self.assertEqual(dispatch17.tick(availability={"codex": True})["state"], "IDLE")
        self.assertEqual(dispatch17.status("supervised")[0]["state"], "FAILED")

    def test_experiment_completion_wakes_once(self):
        self.enqueue("first")
        workers.heartbeat("A", "s1", self.gpu)
        lease = workers.claim("A", "s1")["lease"]
        workers.report("pilot", "first", "A", "s1", lease, "completed", result={"metric": 1})
        for _ in range(2):
            self.assertEqual(dispatch17.tick(availability={})["state"], "IDLE")
        rows = dispatch17.status("pilot")
        self.assertEqual(len(rows), 1)
        self.assertEqual(json.loads(rows[0]["context"])["evidence"]["result"], {"metric": 1})

    def test_ml_preflight_and_scratch_checkpoint(self):
        design = {"hypothesis": "new protocol", "baseline": "old protocol", "dataset_split": "dev",
                  "metric": "success", "promotion_gate": "0.75 on held-out data", "seeds": [1, 2],
                  "complexity": 3, "budget_seconds": 120}
        with self.assertRaises(ValueError):
            preflight17.validate(design, self.need)
        design["supporting_evidence"] = ["P1 baseline result"]
        self.enqueue("preflight", design=design)
        checkpoint = studio.ROOT / "weights.ckpt"
        checkpoint.write_bytes(b"synthetic evidence")
        verified = worker17.checkpoint(studio.ROOT, checkpoint.name)
        self.assertEqual(worker17.checkpoint(studio.ROOT, checkpoint.name, expected_sha256=verified["sha256"]), verified)
        with self.assertRaises(ValueError):
            worker17.checkpoint(studio.ROOT, checkpoint.name, expected_sha256="incorrect")

    def test_bounded_failures_and_scheduler_health(self):
        task = dispatch17.observe("pilot", "anomaly", {"failure": "test"})
        fail = lambda row: (None, None, "CLI exited with an error", 1)
        self.assertEqual(dispatch17.tick(execute=fail, availability={"codex": True})["state"], "QUEUED")
        with workers.transaction() as db:
            db.execute("UPDATE dispatch17 SET retry_at=0 WHERE task_id=?", (task,))
        self.assertEqual(dispatch17.tick(execute=fail, availability={"codex": True})["state"], "FAILED")
        workers.heartbeat("A", "s1", self.gpu, now=0)
        scheduler15.upsert("research-worker-health", "research_worker_health", "research17")
        run = scheduler15.run_one("research-worker-health", force=True)
        self.assertEqual(run["status"], "ok")
        self.assertEqual(workers.snapshot()["hosts"][0]["state"], "UNEXPECTED_OFFLINE")


if __name__ == "__main__":
    unittest.main()
