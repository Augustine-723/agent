"""Shared atomic task ownership & stale-branch detection for interactive AGY + scheduled autodev-worker.

Reuses the existing SQLite database (~/.duo-research/autodev_memory.sqlite) — no parallel service.
"""
from pathlib import Path
import sqlite3
import subprocess
import time

DEFAULT_COORD_DB = Path.home() / ".duo-research" / "autodev_memory.sqlite"


def _connect(db_path):
    p = Path(db_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p), timeout=10.0, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute(
        """CREATE TABLE IF NOT EXISTS shared_objectives (
            objective_id TEXT PRIMARY KEY,
            owner TEXT NOT NULL,
            worktree TEXT NOT NULL,
            branch TEXT NOT NULL,
            base_sha TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL,
            heartbeat_at REAL NOT NULL,
            updated_at REAL NOT NULL
        )"""
    )
    return con


def claim_objective(objective_id, *, owner, worktree, branch, base_sha="", db_path=DEFAULT_COORD_DB, now=None):
    """Atomically claim an objective so interactive AGY and scheduled autodev never duplicate work."""
    ts = float(time.time() if now is None else now)
    con = _connect(db_path)
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute(
            "SELECT owner, status FROM shared_objectives WHERE objective_id=?", (str(objective_id),)
        ).fetchone()
        if row and row["status"] == "ACTIVE" and row["owner"] != str(owner):
            con.execute("COMMIT")
            return False, f"claimed_by:{row['owner']}"
        if row and row["status"] == "ACTIVE" and row["owner"] == str(owner):
            con.execute(
                "UPDATE shared_objectives SET heartbeat_at=?, updated_at=? WHERE objective_id=?",
                (ts, ts, str(objective_id)),
            )
            con.execute("COMMIT")
            return True, "renewed"
        con.execute(
            """INSERT OR REPLACE INTO shared_objectives
               (objective_id, owner, worktree, branch, base_sha, status, heartbeat_at, updated_at)
               VALUES (?, ?, ?, ?, ?, 'ACTIVE', ?, ?)""",
            (str(objective_id), str(owner), str(worktree), str(branch), str(base_sha), ts, ts),
        )
        con.execute("COMMIT")
        return True, "claimed"
    except Exception:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def release_objective(objective_id, *, owner, status="COMPLETED", db_path=DEFAULT_COORD_DB, now=None):
    ts = float(time.time() if now is None else now)
    con = _connect(db_path)
    try:
        con.execute("BEGIN IMMEDIATE")
        cur = con.execute(
            "UPDATE shared_objectives SET status=?, updated_at=? WHERE objective_id=? AND owner=? AND status='ACTIVE'",
            (str(status), ts, str(objective_id), str(owner)),
        )
        ok = cur.rowcount == 1
        con.execute("COMMIT")
        return ok
    except Exception:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def list_objectives(*, db_path=DEFAULT_COORD_DB):
    con = _connect(db_path)
    try:
        rows = con.execute(
            "SELECT objective_id, owner, worktree, branch, base_sha, status, heartbeat_at, updated_at FROM shared_objectives ORDER BY updated_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()


def recover_stale_claims(*, stale_after_s=900.0, db_path=DEFAULT_COORD_DB, now=None):
    cutoff = float(time.time() if now is None else now) - float(stale_after_s)
    con = _connect(db_path)
    try:
        con.execute("BEGIN IMMEDIATE")
        cur = con.execute(
            "UPDATE shared_objectives SET status='STALE', updated_at=? WHERE status='ACTIVE' AND heartbeat_at < ?",
            (cutoff + float(stale_after_s), cutoff),
        )
        n = cur.rowcount
        con.execute("COMMIT")
        return n
    except Exception:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def is_branch_stale(worktree_path, base_ref="origin/feat/semantic-decision-core"):
    """Return True iff worktree HEAD is missing commits present on base_ref."""
    try:
        p = subprocess.run(
            ["git", "merge-base", "--is-ancestor", base_ref, "HEAD"],
            cwd=str(worktree_path), capture_output=True, text=True, timeout=5,
        )
        return p.returncode != 0
    except Exception:
        return False
