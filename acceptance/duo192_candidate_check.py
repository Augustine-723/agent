"""Fixture for comparing generated scheduler candidates in a read-only offline container."""
import sqlite3
import time
from types import SimpleNamespace

import candidate

candidate.time = time
candidate.TERMINAL = {"FAILED", "COMPLETED", "BUDGET_EXHAUSTED", "GOAL_REACHED", "STOPPED"}

def managed(db, project, now):
    return project.casefold() != "final_cc_2026" and bool(db.execute("""
        SELECT 1 FROM orch_projects WHERE id=? AND mode='managed' AND owner='duo'
        AND NOT EXISTS (SELECT 1 FROM orch_locks WHERE lock_key=? AND owner_kind!='duo'
                        AND (expires_at IS NULL OR expires_at>?))
    """, (project, "project:" + project, now)).fetchone())

candidate.store = SimpleNamespace(PROTECTED="final_cc_2026", managed=managed)
import json
candidate.json = json
db = sqlite3.connect(":memory:")
db.row_factory = sqlite3.Row
assert candidate.runnable_projects(db) == []
db.executescript("""
CREATE TABLE peer181(project TEXT PRIMARY KEY,state TEXT,data TEXT);
CREATE TABLE orch_projects(id TEXT PRIMARY KEY,mode TEXT,owner TEXT,config TEXT);
CREATE TABLE orch_locks(lock_key TEXT PRIMARY KEY,owner_kind TEXT,expires_at REAL);
""")
def row(name, state="WAITING_AGENT", paused=False, mode="managed", owner="duo", enabled=True):
    db.execute("INSERT INTO peer181 VALUES(?,?,?)", (name, state, json.dumps({"paused":paused})))
    db.execute("INSERT INTO orch_projects VALUES(?,?,?,?)",
               (name, mode, owner, json.dumps({"peer181":{"runtime19":enabled}})))
for i in range(35):
    row(f"a-{i:02}",state="BUDGET_EXHAUSTED")
row("zzz")
row("z-legacy",enabled=False)
row("z-paused",paused=True)
row("z-expired")
row("z-locked")
row("z-permanent")
row("z-foreign",owner="agy")
row("z-readonly",mode="read_only")
row("z-misconfigured-mode",mode="duo")
row("z-misconfigured-owner",owner="DUO")
row("z-zero-expiry")
row("FINAL_CC_2026")
db.execute("INSERT INTO peer181 VALUES('z-orphan','WAITING_AGENT','{}')")
for name, expires in (("z-locked",time.time()+120),("z-expired",time.time()-120),("z-permanent",None),("z-zero-expiry",0)):
    db.execute("INSERT INTO orch_locks VALUES(?, 'agy',?)", ("project:"+name,expires))
assert candidate.runnable_projects(db) == ["z-expired","z-legacy","z-zero-expiry","zzz"]
assert candidate.runnable_projects(db,runtime_only=True) == ["z-expired","z-zero-expiry","zzz"]
assert candidate.runnable_projects(db,"zzz",runtime_only=True) == ["zzz"]
assert candidate.runnable_projects(db,"z-legacy",runtime_only=True) == []
assert candidate.runnable_projects(db,"zzz' OR 1=1 --") == []
print("PASS: pagination, ownership, pause, terminal state, runtime policy, lease expiry, and exact lookup")
