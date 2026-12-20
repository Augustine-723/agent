import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import agent_protocol19 as protocol
import dispatch17
import memory14
import orchestrator16
import peer181
import research17 as store
import runtime19 as runtime
import studio


class UnifiedRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(studio, "ROOT", Path(self.enterContext(tempfile.TemporaryDirectory()))))

    def project(self, **kwargs):
        return runtime.project("pilot", "Pilot", "Check runtime evidence", **kwargs)

    def submit(self, **kwargs):
        return runtime.submit("pilot", "Verify the benchmark", request_id="request-1", **kwargs)

    def test_runtime_and_legacy_ticks_reach_active_projects_beyond_dashboard_page(self):
        for index in range(30):
            peer181.start(f"a{index:02}", runtime=True)
        peer181.start("zzz-runtime", runtime=True)
        peer181.start("zzz-legacy")
        peer181.start("zzz-paused", runtime=True)
        peer181.pause("zzz-paused", True)
        with store.transaction() as db:
            db.execute("UPDATE peer181 SET state='BUDGET_EXHAUSTED' WHERE project LIKE 'a%'")
        self.assertNotIn("zzz-runtime", [item["project"] for item in peer181.dashboard()])
        with patch.object(peer181, "step", return_value="DISPATCHING") as advance:
            self.assertEqual(runtime.step()["skills"], {"zzz-runtime": "DISPATCHING"})
            self.assertEqual(runtime.step("zzz-runtime")["skills"], {"zzz-runtime": "DISPATCHING"})
            self.assertEqual(peer181.tick_all(), {"zzz-legacy": "DISPATCHING", "zzz-runtime": "DISPATCHING"})
        self.assertEqual(advance.call_count, 4)

    def test_peer_selector_matches_canonical_ownership_for_duo_and_foreign_locks(self):
        peer181.start("duo-locked", runtime=True)
        peer181.start("foreign-locked", runtime=True)
        orchestrator16.acquire_lock("project:duo-locked", "duo", "duo-worker")
        orchestrator16.acquire_lock("project:foreign-locked", "human", "manual-owner")
        with store.transaction(write=False) as db:
            eligible = peer181.runnable_projects(db, runtime_only=True)
            for project in ("duo-locked", "foreign-locked"):
                self.assertEqual(project in eligible, store.managed(db, project, 0))
        self.assertEqual(eligible, ["duo-locked"])

    def test_idempotent_ingress_reuses_legacy_dispatch_table(self):
        self.project()
        task = self.submit()
        self.assertEqual(self.submit(), task)
        with self.assertRaises(ValueError):
            runtime.submit("pilot", "Conflicting payload", request_id="request-1")
        row = dispatch17.status("pilot")[0]
        self.assertEqual(row["task_id"], task)
        self.assertEqual(len(runtime.workspace("pilot")["tasks"]), 1)
        self.assertEqual(json.loads(row["context"])["runtime19"]["version"], 19)

    def test_memory_scopes_preserve_request_identity_and_isolation(self):
        self.project()
        with studio.db() as db:
            memory14.api(db, {"action": "memory-save", "scope": "project", "topic": "pilot",
                              "key": "benchmark", "body": "Benchmark paired project evidence", "revision": 0})
            memory14.api(db, {"action": "memory-save", "scope": "global",
                              "key": "benchmark", "body": "Benchmark curated global note", "revision": 0})
        first = self.submit()
        another = runtime.submit("pilot", "Verify another benchmark", request_id="request-2")
        self.assertNotEqual(first, another)
        primary, _ = dispatch17.status("pilot")
        context = json.loads(primary["context"])
        self.assertTrue(context["memory"]["project"])
        self.assertEqual(context["memory"]["long_term"], [])
        self.assertTrue(primary["idempotency_key"])

    def test_runtime_uses_dispatch_final_state_without_parallel_followup(self):
        self.project()
        self.submit(role="builder")
        captured = []

        def executor(row):
            captured.append(row["agent_id"])
            return {"finding": "verified", "next_step": "done"}, "unique-session", "", 0

        result = dispatch17.tick(project="pilot", execute=executor, availability={"codex": True, "agy": True})
        self.assertEqual(captured, ["codex"])
        self.assertEqual(result["state"], "COMPLETED")
        self.assertIsNone(result["next_task"])
        self.assertEqual(len(dispatch17.status("pilot")), 1)

    def test_quota_stop_persists_task_and_reuses_its_identity_when_quota_returns(self):
        self.project()
        task = self.submit()
        with patch.object(runtime.orch, "quota_status", return_value={"all_exhausted": True, "available": {}}):
            self.assertEqual(runtime.step("pilot")["dispatch"]["pilot"]["state"], "IDLE")
        row = dispatch17.status("pilot")[0]
        self.assertEqual((row["task_id"], row["state"], row["attempts"], row["reason"]),
                         (task, "QUEUED", 0, "quota exhausted"))
        outcome = dispatch17.tick(project="pilot", availability={"codex": True},
                                  execute=lambda row: ({"finding": "available", "next_step": "done"}, "resume", "", 0))
        self.assertEqual(outcome["state"], "COMPLETED")
        self.assertEqual(outcome["task"], task)

    def test_supervised_scope_and_owner(self):
        self.project(mode="SUPERVISED")
        task = self.submit()
        self.assertEqual(dispatch17.status("pilot")[0]["state"], "BLOCKED_APPROVAL")
        with self.assertRaises(ValueError):
            runtime.control("other", task, "approve")
        runtime.control("pilot", task, "approve")
        self.assertEqual(dispatch17.status("pilot")[0]["state"], "QUEUED")
        runtime.control("pilot", task, "cancel")
        self.assertEqual(dispatch17.status("pilot")[0]["state"], "CANCELLED")
        with self.assertRaises(ValueError):
            runtime.project("final_cc_2026", "Intersection", "Protected")

    def test_legacy_project_remains_readable_without_reenrollment(self):
        peer181.start("legacy")
        self.assertEqual(runtime.workspace("legacy")["project"]["skills"], [])
        with self.assertRaises(ValueError):
            runtime.submit("legacy", "legacy task", request_id="untrusted")
        self.assertEqual(peer181.status("legacy")["state"], "PROMPT_READY")

    def test_role_and_provider_fallback(self):
        self.assertEqual(protocol.research_role(0, None), "builder")
        self.assertEqual(protocol.research_role(1, "codex"), "investigator")
        self.assertEqual(protocol.research_role(2, "agy"), "synthesizer")
        p = protocol.metadata("paired-research", "builder", goal="prepare")
        self.assertEqual(protocol.candidates(["codex", "agy", "claude"], p, previous="codex"),
                         ["agy", "claude", "codex"])

    def test_logical_worker_offline_has_no_effect_on_analysis_queue(self):
        self.project()
        store.heartbeat("host-b", "offline",
                        {"cpu": 0, "ram_mib": 0, "disk_mib": 0, "gpus": {}}, intent="offline")
        self.submit()
        result = dispatch17.tick(project="pilot", availability={"agy": True},
                                 execute=lambda row: ({"finding": "local", "next_step": "done"}, "local", "", 0))
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(store.snapshot()["hosts"][0]["state"], "EXPECTED_OFFLINE")

    def test_paired_research_uses_same_runtime_ingress_for_execution_role(self):
        peer181.start("research", runtime=True)
        self.assertEqual(runtime.step("research")["skills"]["research"], "DISPATCHING")
        item = runtime.workspace("research")
        self.assertEqual(item["project"]["skills"], ["paired-research"])
        self.assertEqual(item["tasks"][0]["role"], "builder")
        self.assertEqual(item["tasks"][0]["skill"], "paired-research")

    def test_unknown_inflight_execution_is_fenced(self):
        self.project()
        self.submit()
        reserved = dispatch17._take({"codex": True}, "pilot")
        with store.transaction() as db:
            db.execute("UPDATE dispatch17 SET expires=0 WHERE project_id='pilot'")
        self.assertIsNone(dispatch17._take({"codex": True}, "pilot"))
        item = runtime.workspace("pilot")["tasks"][0]
        self.assertEqual(item["task_id"], reserved["task_id"])
        self.assertEqual(item["state"], "FAILED")
        self.assertIn("unknown", item["reason"])


if __name__ == "__main__":
    unittest.main()
