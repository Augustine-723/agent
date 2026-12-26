"""Independent audit round regression tests (Workstreams A & B, written FIRST to fail on f1485e0)."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch17
import recovery_contract as rc
import runtime19
import studio


class TestRC3AuditRound(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self._orig_root = studio.ROOT
        studio.ROOT = self.tmp / "state"
        studio.ROOT.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        studio.ROOT = self._orig_root
        self._tmp.cleanup()

    def _register_v1_v2(self, pid, tid):
        f1 = self.tmp / "v1" / "report.md"
        f2 = self.tmp / "v2" / "report.md"
        f1.parent.mkdir(parents=True, exist_ok=True)
        f2.parent.mkdir(parents=True, exist_ok=True)
        f1.write_text("first", encoding="utf-8")
        f2.write_text("second", encoding="utf-8")
        r1 = runtime19.register_deliverable(pid, str(f1), task_id=tid)
        r2 = runtime19.register_deliverable(pid, str(f2), task_id=tid)
        return r1, r2

    def test_a_manifest_empty_dict_entry_raises_and_recovers(self):
        pid = runtime19.project("aud-a1", "Aud A1", "Manifest [{}]")
        self._register_v1_v2(pid, "t-1")
        mp = studio.ROOT / "workspaces" / pid / "artifacts" / "_manifest.json"
        orig = mp.read_text(encoding="utf-8")
        mp.write_text("[{}]", encoding="utf-8")
        with self.assertRaises(RuntimeError):
            runtime19.deliverables(pid, task_id="t-1")
        mp.write_text(orig, encoding="utf-8")
        ds = runtime19.deliverables(pid, task_id="t-1")
        self.assertEqual(sorted(d["version"] for d in ds), [1, 2])

    def test_a_manifest_v2_missing_relpath_raises_never_serves_v1(self):
        pid = runtime19.project("aud-a2", "Aud A2", "Missing v2 relpath")
        self._register_v1_v2(pid, "t-2")
        mp = studio.ROOT / "workspaces" / pid / "artifacts" / "_manifest.json"
        orig = mp.read_text(encoding="utf-8")
        data = json.loads(orig)
        for e in data:
            if e.get("version") == 2:
                e.pop("relpath", None)
        mp.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(RuntimeError):
            runtime19.deliverables(pid, task_id="t-2")
        mp.write_text(orig, encoding="utf-8")
        ds = runtime19.deliverables(pid, task_id="t-2")
        self.assertEqual(sorted(d["version"] for d in ds), [1, 2])

    def test_a_manifest_deleted_while_task_files_exist_raises_and_recovers(self):
        pid = runtime19.project("aud-a3", "Aud A3", "Deleted manifest")
        self._register_v1_v2(pid, "t-3")
        mp = studio.ROOT / "workspaces" / pid / "artifacts" / "_manifest.json"
        orig = mp.read_text(encoding="utf-8")
        mp.unlink()
        with self.assertRaises(RuntimeError):
            runtime19.deliverables(pid, task_id="t-3")
        mp.write_text(orig, encoding="utf-8")
        ds = runtime19.deliverables(pid, task_id="t-3")
        self.assertEqual(sorted(d["version"] for d in ds), [1, 2])

    def test_a_pure_text_project_without_manifest_or_tasks_dir_stays_empty(self):
        pid = runtime19.project("aud-text", "Pure Text", "No artifacts ever")
        self.assertEqual(runtime19.deliverables(pid), [])

    def test_b_retry_budget_matrix_unified_first_run_free(self):
        # First execution does NOT consume a retry: (attempts <= retry_limit)
        cases = [
            (1, 0, "explicit_block", "FAILED"),
            (1, 1, "safe_retry", "QUEUED"),
            (2, 1, "explicit_block", "FAILED"),
            (1, 2, "safe_retry", "QUEUED"),
            (2, 2, "safe_retry", "QUEUED"),
            (3, 2, "explicit_block", "FAILED"),
        ]
        for attempts, retry_limit, exp_strat, exp_state in cases:
            with self.subTest(attempts=attempts, retry_limit=retry_limit):
                dec = rc.choose_recovery_strategy(
                    failure_kind="disconnect",
                    attempts=attempts,
                    retry_limit=retry_limit,
                    idempotent=True,
                    fenced=True,
                )
                self.assertEqual(dec["strategy"], exp_strat)
                db = sqlite3.connect(":memory:")
                db.row_factory = sqlite3.Row
                dispatch17.init(db)
                db.execute(
                    """INSERT INTO dispatch17
                       (project_id,task_id,prompt,priority,owner,resource_budget,approval_state,
                        expected_artifacts,timeout,retry_limit,idempotency_key,state,round,context,attempts,run_token)
                       VALUES ('p','t','do',50,'duo','{}','SCOPED','[]',60,?,'k1','RUNNING',1,'{}',?,'tok1')""",
                    (retry_limit, attempts),
                )
                row = db.execute("SELECT * FROM dispatch17 WHERE project_id='p' AND task_id='t'").fetchone()
                res = dispatch17.recover_task(
                    db, row, failure_kind="disconnect", idempotent=True, fenced=True
                )
                self.assertEqual(res["state"], exp_state)
                db.close()

    def test_b_non_idempotent_unfenced_still_blocked(self):
        dec = rc.choose_recovery_strategy(
            failure_kind="disconnect", attempts=1, retry_limit=2, idempotent=False, fenced=False
        )
        self.assertEqual(dec["strategy"], "explicit_block")

    def test_b_get_task_exposes_retry_limit(self):
        pid = runtime19.project("aud-gt", "GetTask", "Retry limit field")
        tid = runtime19.submit(pid, "hello", request_id="gt-1")
        row = runtime19.get_task(pid, tid)
        self.assertIn("retry_limit", row)
        self.assertIsInstance(row["retry_limit"], int)


if __name__ == "__main__":
    unittest.main()
