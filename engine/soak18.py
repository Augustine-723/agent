"""Unattended, restart-safe health and CPU training soak for the isolated v18 sandbox."""
import argparse
import json
import time

import training18

import director18
import research17 as store
import studio


def step(*, now=None):
    now = time.time() if now is None else now
    with store.transaction() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS soak18_meta (
            id INTEGER PRIMARY KEY CHECK(id=1), started REAL NOT NULL
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS soak18_samples (
            slot INTEGER PRIMARY KEY, at REAL NOT NULL, project TEXT NOT NULL, phase TEXT NOT NULL
        )""")
        db.execute("INSERT OR IGNORE INTO soak18_meta VALUES(1,?)", (now,))
        started = db.execute("SELECT started FROM soak18_meta").fetchone()[0]
        hours = int((now - started) // 3600)
        slot = int((now - started) // 60)
        sample = db.execute("SELECT phase FROM soak18_samples WHERE slot=?", (slot,)).fetchone()
        if sample:
            return {"state": sample["phase"], "elapsed_hours": (now - started) / 3600, "duplicate": True}
        if hours >= 8:
            projects = db.execute(
                "SELECT project,phase FROM director18 WHERE project LIKE 'soak18-hour-%' ORDER BY project"
            ).fetchall()
            coverage = db.execute("SELECT count(*) FROM soak18_samples").fetchone()[0]
            passed = len(projects) == 8 and all(row["phase"] == "COMPLETED" for row in projects) and coverage >= 460
            return {"state": "PASS" if passed else "FAIL", "elapsed_hours": (now - started) / 3600,
                    "samples": coverage, "hourly_runs": [dict(row) for row in projects]}
    project = f"soak18-hour-{hours:02}"
    with store.transaction(write=False) as db:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE name='director18'").fetchone()
        exists = exists and db.execute("SELECT 1 FROM director18 WHERE project=?", (project,)).fetchone()
    if not exists:
        director18.pilot(project, rounds=0)
    health = store.tick(now=now)
    outcome = director18.tick(project)
    phase = outcome if isinstance(outcome, str) else "COMPLETED"
    with store.transaction() as db:
        db.execute("INSERT OR IGNORE INTO soak18_samples VALUES(?,?,?,?)", (slot, now, project, phase))
    return {"state": phase, "elapsed_hours": (now - started) / 3600, "slot": slot,
            "expired_hosts": health["expired_hosts"], "project": project}


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--dev-state", required=True)
    args.add_argument("--once", action="store_true")
    args = args.parse_args()
    studio.configure_development(args.dev_state, 18759)
    while True:
        outcome = step()
        print(json.dumps(outcome), flush=True)
        if outcome["state"] in {"PASS", "FAIL"}:
            training18.atomic_json(studio.ROOT / "soak18-result.json", outcome)
            return
        if args.once:
            return
        time.sleep(60)


if __name__ == "__main__":
    main()
