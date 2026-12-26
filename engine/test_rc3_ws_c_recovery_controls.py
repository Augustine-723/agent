"""Workstream C trusted recovery eligibility negative controls."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch17
import recovery_contract as rc


class TestRC3WSCRecoveryNegativeControls(unittest.TestCase):
    def _make_db(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        dispatch17.init(db)
        return db

    def _insert(self, db, *, task_id, state="RUNNING", context=None, attempts=1, retry_limit=2, run_token="tok-1", expires=1.0):
        db.execute(
            """INSERT INTO dispatch17
               (project_id,task_id,prompt,priority,owner,resource_budget,approval_state,
                expected_artifacts,timeout,retry_limit,idempotency_key,state,round,context,attempts,run_token,expires)
               VALUES ('p',?,'do',50,'duo','{}','SCOPED','[]',60,?,?,'RUNNING',1,?,?,?,?)""",
            (task_id, retry_limit, f"k-{task_id}", json.dumps(context or {}), attempts, run_token, expires),
        )
        if state != "RUNNING":
            db.execute("UPDATE dispatch17 SET state=? WHERE task_id=?", (state, task_id))
        return db.execute("SELECT * FROM dispatch17 WHERE project_id='p' AND task_id=?", (task_id,)).fetchone()

    def test_non_idempotent_without_recovery_evidence_blocked(self):
        dec = rc.choose_recovery_strategy(
            failure_kind="disconnect", attempts=1, retry_limit=2, idempotent=False, fenced=False
        )
        self.assertEqual(dec["strategy"], "explicit_block")
        dec2 = rc.choose_recovery_strategy(
            failure_kind="crash", attempts=1, retry_limit=2, idempotent=False, fenced=True, checkpoint_verified=False
        )
        self.assertEqual(dec2["strategy"], "explicit_block")

    def test_live_worker_not_verified_exited(self):
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], start_new_session=True)
        try:
            ident = dispatch17.capture_worker_identity(proc.pid)
            self.assertFalse(dispatch17.verify_local_worker_exited({"context": json.dumps({"worker_identity": ident})}))
        finally:
            proc.terminate()
            proc.wait(timeout=5)

    def test_missing_or_invalid_worker_identity_fails_closed(self):
        self.assertFalse(dispatch17.verify_local_worker_exited({"context": "{}"}))
        self.assertFalse(dispatch17.verify_local_worker_exited({"context": json.dumps({"worker_identity": {"pid": "bad"}})}))
        self.assertFalse(dispatch17.verify_local_worker_exited({"context": "not-json"}))

    def test_exhausted_retry_budget_blocks(self):
        db = self._make_db()
        row = self._insert(db, task_id="exhausted", attempts=3, retry_limit=2)
        res = dispatch17.recover_task(db, row, failure_kind="disconnect", idempotent=True, fenced=True)
        self.assertEqual(res["state"], "FAILED")
        db.close()

    def test_stale_execution_token_rejected(self):
        db = self._make_db()
        stale_row = self._insert(db, task_id="stale", run_token="tok-new")
        # Construct copy with old run_token
        old_row = dict(stale_row)
        old_row["run_token"] = "tok-old"
        res = dispatch17.recover_task(db, old_row, failure_kind="disconnect", idempotent=True, fenced=True)
        self.assertFalse(res.get("requeued", False))
        cur = db.execute("SELECT run_token, state FROM dispatch17 WHERE task_id='stale'").fetchone()
        self.assertEqual(cur["run_token"], "tok-new")
        self.assertEqual(cur["state"], "RUNNING")
        db.close()

    def test_unverified_cross_host_recovery_blocks(self):
        dec = rc.choose_recovery_strategy(
            failure_kind="disconnect", attempts=1, retry_limit=2,
            idempotent=True, host_available=False, alt_host_ready=True, fenced=False,
        )
        self.assertEqual(dec["strategy"], "explicit_block")


if __name__ == "__main__":
    unittest.main()
