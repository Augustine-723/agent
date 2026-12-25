"""Bridge real episodic dispatch17 transitions into project-isolated, provenance-tagged memory lessons.

Reuses the existing SQLite database and experience_ledger.extract_transitions().
Supports idempotent ingestion, secret redaction, project isolation, and explicit invalidation/correction.
"""
import json
import re
import time

import experience_ledger

_SECRET_REDACT = re.compile(
    r"(?i)(?:sk-[a-z0-9]{12,}|ghp_[a-z0-9]{20,}|(?:token|secret|password|api[_-]?key)\s*[:=]\s*[^\s,;]+)"
)


def init_schema(db):
    db.execute(
        """CREATE TABLE IF NOT EXISTS episodic_lessons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id TEXT NOT NULL,
            source_task_id TEXT UNIQUE NOT NULL,
            agent_id TEXT NOT NULL,
            execution_policy TEXT NOT NULL,
            outcome_state TEXT NOT NULL,
            reward REAL NOT NULL,
            lesson_text TEXT NOT NULL,
            provenance_json TEXT NOT NULL,
            superseded INTEGER NOT NULL DEFAULT 0,
            superseded_reason TEXT,
            created_at INTEGER NOT NULL
        )"""
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_episodic_lessons_proj ON episodic_lessons(project_id, superseded, created_at)"
    )


def _redact(text):
    return _SECRET_REDACT.sub("[REDACTED]", str(text or ""))


def _synthesize_lesson(tr):
    st = tr["state"]
    act = tr["action"]
    out = tr["outcome"]
    policy = st.get("execution_policy", "RESEARCH")
    agent = act.get("agent_id", "none")
    state = out.get("state", "UNKNOWN")
    attempts = int(out.get("attempts") or 1)
    if state == "COMPLETED" and out.get("exit_code") == 0:
        return f"[{policy}] agent={agent} succeeded (attempts={attempts}, reward={tr['reward']})."
    reason = _redact(out.get("reason", ""))[:180]
    suffix = f" reason={reason}" if reason else ""
    return f"[{policy}] agent={agent} ended {state} (attempts={attempts}, reward={tr['reward']}).{suffix}"


def ingest_from_dispatch(db, *, limit=200, now=None):
    """Idempotently convert dispatch17 transitions into project-isolated episodic_lessons rows."""
    init_schema(db)
    ts = int(time.time() if now is None else now)
    transitions = experience_ledger.extract_transitions(db, limit=limit)
    inserted = 0
    for tr in transitions:
        proj = str(tr["state"].get("project_id") or "").strip()
        tid = str(tr.get("task_id") or "").strip()
        if not proj or not tid:
            continue
        lesson = _redact(_synthesize_lesson(tr))
        prov = {
            "source": "dispatch17",
            "task_id": tid,
            "exit_code": tr["outcome"].get("exit_code"),
            "attempts": tr["outcome"].get("attempts"),
            "allow_readonly_tools": bool(tr["state"].get("allow_readonly_tools", False)),
        }
        cur = db.execute(
            """INSERT OR IGNORE INTO episodic_lessons
               (project_id, source_task_id, agent_id, execution_policy, outcome_state, reward, lesson_text, provenance_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                proj,
                tid,
                str(tr["action"].get("agent_id") or "none"),
                str(tr["state"].get("execution_policy") or "RESEARCH"),
                str(tr["outcome"].get("state") or "UNKNOWN"),
                float(tr.get("reward") or 0.0),
                lesson,
                json.dumps(prov, sort_keys=True),
                ts,
            ),
        )
        inserted += int(cur.rowcount == 1)
    return inserted


def recall_lessons(db, project_id, *, limit=10, include_superseded=False):
    """Recall project-scoped lessons strictly isolated to project_id."""
    init_schema(db)
    proj = str(project_id or "").strip()
    if not proj:
        raise ValueError("project_id is required for isolated memory recall")
    if include_superseded:
        rows = db.execute(
            """SELECT id, source_task_id, agent_id, execution_policy, outcome_state, reward,
                      lesson_text, provenance_json, superseded, superseded_reason, created_at
               FROM episodic_lessons WHERE project_id=? ORDER BY id DESC LIMIT ?""",
            (proj, int(limit)),
        ).fetchall()
    else:
        rows = db.execute(
            """SELECT id, source_task_id, agent_id, execution_policy, outcome_state, reward,
                      lesson_text, provenance_json, superseded, superseded_reason, created_at
               FROM episodic_lessons WHERE project_id=? AND superseded=0 ORDER BY id DESC LIMIT ?""",
            (proj, int(limit)),
        ).fetchall()
    out = []
    for r in rows:
        out.append({
            "id": r[0],
            "source_task_id": r[1],
            "agent_id": r[2],
            "execution_policy": r[3],
            "outcome_state": r[4],
            "reward": r[5],
            "lesson_text": r[6],
            "provenance": json.loads(r[7]),
            "superseded": bool(r[8]),
            "superseded_reason": r[9],
            "created_at": r[10],
        })
    return out


def mark_superseded(db, project_id, source_task_id, reason):
    """Invalidate a stale or corrected lesson without deleting provenance."""
    init_schema(db)
    cur = db.execute(
        "UPDATE episodic_lessons SET superseded=1, superseded_reason=? WHERE project_id=? AND source_task_id=?",
        (_redact(reason)[:240], str(project_id), str(source_task_id)),
    )
    return cur.rowcount == 1


def build_planning_context(db, project_id, *, limit=5, max_chars=600):
    """Return a concise, redacted, project-isolated text block of verified lessons for planning."""
    lessons = recall_lessons(db, project_id, limit=limit, include_superseded=False)
    if not lessons:
        return ""
    lines = ["Prior verified lessons (project-scoped):"]
    used = len(lines[0])
    for item in lessons:
        line = f"- {item['lesson_text']}"
        if used + len(line) + 1 > max_chars:
            break
        lines.append(line)
        used += len(line) + 1
    return "\n".join(lines) if len(lines) > 1 else ""
