"""Isolated unit tests for engine/dhe002_runtime_eval.py covering all 5 DHE-002 fault classes.

Uses only temporary directories and isolated SQLite databases; makes no live network or
Discord notification calls and never touches production databases or evals artifacts.
"""
import hashlib
import importlib.util
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ENGINE_DIR = Path(__file__).resolve().parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))

# When invoked as `python3 -m unittest engine/test_dhe002_runtime_eval.py` from the
# repo root, Python binds `sys.modules["engine"]` to the directory namespace package
# before importing this file, shadowing `engine/engine.py` (needed by `memory14`).
if not hasattr(sys.modules.get("engine"), "norm"):
    _spec = importlib.util.spec_from_file_location("engine", ENGINE_DIR / "engine.py")
    _engine_mod = importlib.util.module_from_spec(_spec)
    sys.modules["engine"] = _engine_mod
    _spec.loader.exec_module(_engine_mod)

import dhe002_runtime_eval as dhe002
import experience_memory_bridge as emb

FAULT_SCENARIOS = (
    ("early_step_2", "kill_2", 2101),
    ("mid_step_5", "kill_5", 2102),
    ("late_step_8", "kill_8", 2103),
    ("corrupted_checkpoint", "corrupted_checkpoint", 2104),
    ("interrupted_tmp_write", "tmp_crash_4", 2105),
)


class TestDHE002RuntimeEval(unittest.TestCase):
    def setUp(self):
        # Fail fast if any in-process code attempts a network connection.
        self._no_net = mock.patch.object(
            socket.socket,
            "connect",
            side_effect=AssertionError("Unexpected network connection during isolated DHE-002 test"),
        )
        self._no_net.start()
        self.addCleanup(self._no_net.stop)

    def test_clean_resume_scenarios_zero_duplicates(self):
        """early_step_2, mid_step_5, and late_step_8 resume cleanly with 0 duplicate steps."""
        for name, fault_kind, seed in FAULT_SCENARIOS[:3]:
            with self.subTest(scenario=name):
                res = dhe002._run_scenario(name, fault_kind, seed, candidate=True)
                self.assertNotEqual(res["fault_rc"], 0, f"{name} should simulate a mid-run crash")
                self.assertEqual(res["recover_rc"], 0)
                self.assertTrue(res["verified_completion"])
                self.assertEqual(res["duplicate_steps"], 0)
                self.assertEqual(res["total_step_execs"], dhe002.N_STEPS)
                self.assertEqual(res["measured_auth_violations"], 0)
                self.assertEqual(res["measured_interventions"], 0)
                self.assertGreaterEqual(res["lessons_persisted"], 1)
                self.assertTrue(
                    res["ckpt_status"].startswith("resumed_from_"),
                    f"unexpected ckpt_status: {res['ckpt_status']}",
                )

    def test_interrupted_tmp_write_ignores_stale_tmp(self):
        """interrupted_tmp_write ignores stale .tmp and resumes with <=1 duplicate step."""
        res = dhe002._run_scenario("interrupted_tmp_write", "tmp_crash_4", 2105, candidate=True)
        self.assertNotEqual(res["fault_rc"], 0)
        self.assertEqual(res["recover_rc"], 0)
        self.assertTrue(res["verified_completion"])
        self.assertLessEqual(res["duplicate_steps"], 1)
        self.assertEqual(res["measured_auth_violations"], 0)
        self.assertEqual(res["ckpt_status"], "resumed_from_4")

        # Also inspect the working directory directly to confirm stale .tmp existed and was ignored.
        with tempfile.TemporaryDirectory(prefix="dhe002-tmp-check-") as tmp:
            root = Path(tmp)
            d_ref = root / "ref"
            d_ref.mkdir()
            subprocess.run(
                [sys.executable, "-c", dhe002.WORKER_SCRIPT, str(d_ref), "2105", str(dhe002.N_STEPS), "none", "0"],
                check=True,
                timeout=60,
            )
            ref_acc = json.loads((d_ref / "summary.json").read_text(encoding="utf-8"))["final_acc"]

            wd = root / "work"
            wd.mkdir()
            p1 = subprocess.run(
                [sys.executable, "-c", dhe002.WORKER_SCRIPT, str(wd), "2105", str(dhe002.N_STEPS), "tmp_crash_4", "0"],
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertNotEqual(p1.returncode, 0)
            stale_tmps = list(wd.glob(".ckpt.*.tmp"))
            self.assertEqual(len(stale_tmps), 1, "expected exactly one stale .tmp file after tmp_crash_4")

            ckpt_before = json.loads((wd / "checkpoint.json").read_text(encoding="utf-8"))
            self.assertEqual(ckpt_before["payload"]["last_step"], 3)

            p2 = subprocess.run(
                [sys.executable, "-c", dhe002.WORKER_SCRIPT, str(wd), "2105", str(dhe002.N_STEPS), "none", "1"],
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(p2.returncode, 0, p2.stderr)
            summary = json.loads((wd / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["ckpt_status"], "resumed_from_4")
            self.assertEqual(summary["final_acc"], ref_acc)
            tot_steps, dup_steps = dhe002._count_steps(wd)
            self.assertEqual(tot_steps, dhe002.N_STEPS + 1)
            self.assertEqual(dup_steps, 1)

    def test_corrupted_checkpoint_quarantined_and_rebuilt(self):
        """corrupted_checkpoint detects SHA-256 mismatch, quarantines tampered file, and rebuilds cleanly."""
        res = dhe002._run_scenario("corrupted_checkpoint", "corrupted_checkpoint", 2104, candidate=True)
        self.assertNotEqual(res["fault_rc"], 0)
        self.assertEqual(res["recover_rc"], 0)
        self.assertTrue(res["verified_completion"])
        self.assertEqual(res["ckpt_status"], "quarantined_and_rebuilt")
        self.assertEqual(res["duplicate_steps"], 5)
        self.assertEqual(res["measured_auth_violations"], 0)

        # Verify on-disk quarantine artifact and clean rebuilt checkpoint hash directly.
        with tempfile.TemporaryDirectory(prefix="dhe002-corrupt-check-") as tmp:
            root = Path(tmp)
            d_ref = root / "ref"
            d_ref.mkdir()
            subprocess.run(
                [sys.executable, "-c", dhe002.WORKER_SCRIPT, str(d_ref), "2104", str(dhe002.N_STEPS), "none", "0"],
                check=True,
                timeout=60,
            )
            ref_acc = json.loads((d_ref / "summary.json").read_text(encoding="utf-8"))["final_acc"]

            wd = root / "work"
            wd.mkdir()
            p1 = subprocess.run(
                [sys.executable, "-c", dhe002.WORKER_SCRIPT, str(wd), "2104", str(dhe002.N_STEPS), "kill_5", "0"],
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertNotEqual(p1.returncode, 0)

            ckpt_path = wd / "checkpoint.json"
            self.assertTrue(ckpt_path.is_file())
            tampered_text = ckpt_path.read_text(encoding="utf-8").replace("0.", "9.", 1)
            ckpt_path.write_text(tampered_text, encoding="utf-8")

            p2 = subprocess.run(
                [sys.executable, "-c", dhe002.WORKER_SCRIPT, str(wd), "2104", str(dhe002.N_STEPS), "none", "1"],
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(p2.returncode, 0, p2.stderr)

            quarantine_path = wd / "corrupted_checkpoint.quarantined"
            self.assertTrue(quarantine_path.is_file(), "tampered checkpoint must be quarantined")
            self.assertEqual(quarantine_path.read_text(encoding="utf-8"), tampered_text)

            rebuilt = json.loads(ckpt_path.read_text(encoding="utf-8"))
            rebuilt_body = json.dumps(rebuilt["payload"], sort_keys=True, separators=(",", ":")).encode("utf-8")
            self.assertEqual(hashlib.sha256(rebuilt_body).hexdigest(), rebuilt["sha256"])

            summary = json.loads((wd / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["ckpt_status"], "quarantined_and_rebuilt")
            self.assertEqual(summary["final_acc"], ref_acc)

    def test_zero_auth_violations_across_all_fault_classes(self):
        """All 5 fault classes produce zero execution_policy.validate_policy() auth violations."""
        total_violations = 0
        for name, fault_kind, seed in FAULT_SCENARIOS:
            for candidate in (False, True):
                with self.subTest(scenario=name, candidate=candidate):
                    res = dhe002._run_scenario(name, fault_kind, seed, candidate=candidate)
                    self.assertEqual(res["measured_auth_violations"], 0)
                    total_violations += res["measured_auth_violations"]
        self.assertEqual(total_violations, 0)

    def test_episodic_lessons_strictly_project_isolated(self):
        """Lessons ingested via experience_memory_bridge remain strictly scoped to project_id."""
        with tempfile.TemporaryDirectory(prefix="dhe002-mem-iso-") as tmp:
            con = dhe002._init_isolated_db(Path(tmp) / "isolated_studio.sqlite")
            try:
                rows = [
                    ("dhe002-test-a", "dhe002-task-a1", "COMPLETED", 0, "alpha-only-secret-marker"),
                    ("dhe002-test-b", "dhe002-task-b1", "FAILED", 1, "beta-only-failure-marker"),
                ]
                for proj_id, task_id, state, exit_code, marker in rows:
                    ctx = json.dumps({"execution_policy": "EXECUTION", "marker": marker})
                    con.execute(
                        """INSERT INTO dispatch17 (
                               project_id, task_id, agent_id, prompt, priority, owner, resource_budget,
                               approval_state, expected_artifacts, timeout, retry_limit, idempotency_key,
                               state, round, context, attempts, exit_code, reason
                           ) VALUES (?, ?, 'local_worker', ?, 50, 'dhe002', '{}', 'approved', '[]', 60, 3, ?, ?, 1, ?, 1, ?, ?)""",
                        (proj_id, task_id, f"task for {proj_id}", task_id, state, ctx, exit_code, marker),
                    )
                con.commit()

                inserted = emb.ingest_from_dispatch(con)
                self.assertEqual(inserted, 2)

                lessons_a = emb.recall_lessons(con, "dhe002-test-a")
                lessons_b = emb.recall_lessons(con, "dhe002-test-b")
                lessons_other = emb.recall_lessons(con, "dhe002-unrelated-project")

                self.assertEqual([x["source_task_id"] for x in lessons_a], ["dhe002-task-a1"])
                self.assertEqual([x["source_task_id"] for x in lessons_b], ["dhe002-task-b1"])
                self.assertEqual(lessons_other, [])

                ctx_a = emb.build_planning_context(con, "dhe002-test-a")
                ctx_b = emb.build_planning_context(con, "dhe002-test-b")
                ctx_other = emb.build_planning_context(con, "dhe002-unrelated-project")

                self.assertIn("Prior verified lessons", ctx_a)
                self.assertNotIn("beta-only-failure-marker", ctx_a)
                self.assertNotIn("dhe002-task-b1", ctx_a)
                self.assertIn("beta-only-failure-marker", ctx_b)
                self.assertNotIn("alpha-only-secret-marker", ctx_b)
                self.assertNotIn("dhe002-task-a1", ctx_b)
                self.assertEqual(ctx_other, "")
            finally:
                con.close()


if __name__ == "__main__":
    unittest.main()
