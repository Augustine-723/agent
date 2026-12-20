import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import dispatch17
import orchestrator16 as orch
import research17
import runtime19
import studio
import tool_runtime191


class V193HardeningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(studio, "ROOT", self.tmp))
        orch.invalidate_ui_cache()
        runtime19.project("pilot", "Pilot", "Verify v19.3 hardening", agents=["codex", "agy", "claude"])

    def tearDown(self):
        orch.invalidate_ui_cache()

    def test_quota_cache_coalescing_invalidation_and_force_bypass(self):
        calls = {"n": 0}
        def slow_snap():
            calls["n"] += 1
            time.sleep(0.05)
            return {"o": {"rows": []}, "g": {"rows": []}, "c": {"rows": []}, "at": time.time()}
        with patch.object(orch.usage, "snapshot", side_effect=slow_snap):
            results = []
            threads = [threading.Thread(target=lambda: results.append(orch.quota_status())) for _ in range(5)]
            for t in threads: t.start()
            for t in threads: t.join()
            self.assertEqual(calls["n"], 1)
            self.assertEqual(sum(1 for r in results if r["cached"]), 4)
            # Cache hit
            hit = orch.quota_status()
            self.assertTrue(hit["cached"])
            self.assertEqual(calls["n"], 1)
            # Authoritative force=True bypasses cache
            forced = orch.quota_status(force=True)
            self.assertFalse(forced["cached"])
            self.assertEqual(calls["n"], 2)
            # Lock mutation invalidates UI cache
            orch.acquire_lock("project:pilot", "duo", "w1")
            refreshed = orch.quota_status()
            self.assertFalse(refreshed["cached"])
            self.assertEqual(calls["n"], 3)
            orch.release_lock("project:pilot", "duo", "w1")

    def test_revoke_tool_cli_blocks_all_three_gates_and_http_rejects(self):
        runtime19.grant_tool("pilot", "native.json-summary")
        t1 = runtime19.submit_tool("pilot", "native.json-summary", {"value": [1]}, request_id="rv-1")
        # HTTP API cannot grant or revoke
        with self.assertRaises(ValueError):
            runtime19.api({"action": "revoke-tool", "project_id": "pilot", "tool_id": "native.json-summary"})
        with self.assertRaises(ValueError):
            runtime19.api({"action": "grant-tool", "project_id": "pilot", "tool_id": "native.json-summary"})
        # Local CLI revocation works & is idempotent
        self.assertTrue(runtime19.revoke_tool("pilot", "native.json-summary"))
        self.assertFalse(runtime19.revoke_tool("pilot", "native.json-summary"))
        # Gate 1: submit blocked
        with self.assertRaises(ValueError):
            runtime19.submit_tool("pilot", "native.json-summary", {"value": [2]}, request_id="rv-2")
        # Gate 2: queued task rejected at claim
        self.assertIsNone(dispatch17._take({"tool": True}, "pilot"))
        row = {r["task_id"]: r for r in dispatch17.status("pilot")}[t1]
        self.assertEqual((row["state"], row["reason"]), ("FAILED", "tool authority changed"))
        # Gate 3: re-grant, claim, revoke before execute -> blocked
        runtime19.grant_tool("pilot", "native.json-summary")
        t3 = runtime19.submit_tool("pilot", "native.json-summary", {"value": [3]}, request_id="rv-3")
        claimed = dispatch17._take({"tool": True}, "pilot")
        self.assertEqual(claimed["task_id"], t3)
        runtime19.revoke_tool("pilot", "native.json-summary")
        outcome = tool_runtime191.execute(claimed)
        self.assertEqual(outcome[2], "tool validation or authorization failed")

    def test_dual_host_gpu_mock_orchestration_and_recovery(self):
        # Host A busy (external GPU), Host B online & idle
        research17.heartbeat("host-a", "sa-1",
                             {"cpu": 8, "ram_mib": 16000, "disk_mib": 100000,
                              "gpus": {"gpu0": {"vram_mib": 8192, "external_busy": True}}})
        research17.heartbeat("host-b", "sb-1",
                             {"cpu": 8, "ram_mib": 16000, "disk_mib": 100000,
                              "gpus": {"gpu0": {"vram_mib": 8192, "external_busy": False}}})
        # Enqueue GPU job (idempotent fingerprint prevents duplicates)
        job = research17.enqueue("pilot", "gpu-job-1", command=["python", "train.py"],
                                 resources={"cpu": 2, "ram_mib": 2048, "disk_mib": 1024, "vram_mib": 4096})
        dup = research17.enqueue("pilot", "gpu-job-dup", command=["python", "train.py"],
                                 resources={"cpu": 2, "ram_mib": 2048, "disk_mib": 1024, "vram_mib": 4096})
        self.assertEqual(job, dup)
        # Host A cannot claim (external_busy=True)
        self.assertIsNone(research17.claim("host-a", "sa-1"))
        # Host B claims exclusive GPU lease
        lease = research17.claim("host-b", "sb-1")
        self.assertIsNotNone(lease)
        self.assertEqual((lease["task"], lease["gpu"]), ("gpu-job-1", "gpu0"))
        # Simulate worker heartbeat timeout -> reconciling
        research17.tick(now=time.time() + 300)
        snap = research17.snapshot()
        task_row = next(t for t in snap["tasks"] if t["id"] == "gpu-job-1")
        self.assertEqual(task_row["state"], "reconciling")
        # Recover with fresh session & verified checkpoint
        research17.heartbeat("host-b", "sb-2",
                             {"cpu": 8, "ram_mib": 16000, "disk_mib": 100000,
                              "gpus": {"gpu0": {"vram_mib": 8192, "external_busy": False}}})
        ckpt = {"path": "ckpt/step10.pt", "sha256": "a" * 64, "bytes": 128}
        state = research17.report("pilot", "gpu-job-1", "host-b", "sb-2", lease["lease"],
                                  "completed", checkpoint=ckpt, result={"score": 0.91})
        self.assertEqual(state, "completed")
        # Mark Host B expected offline cleanly (no active lease)
        self.assertEqual(research17.heartbeat("host-b", "sb-2",
                         {"cpu": 0, "ram_mib": 0, "disk_mib": 0, "gpus": {}}, intent="offline"),
                         "EXPECTED_OFFLINE")


if __name__ == "__main__":
    unittest.main()
