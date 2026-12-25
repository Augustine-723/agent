"""P3 Experience Ledger: project structured (state, action, outcome, reward) tuples from dispatch17 receipts."""
import json


def compute_reward(state, exit_code, attempts, has_deliverable=False, policy_violation=False):
    """Deterministic scalar reward aligned with objective completion and efficiency."""
    if policy_violation:
        return -2.0
    if state == "COMPLETED" and exit_code == 0:
        bonus = 0.25 if has_deliverable else 0.0
        retry_penalty = max(0, int(attempts or 1) - 1) * 0.15
        return round(1.0 + bonus - retry_penalty, 4)
    if state == "CANCELLED":
        return 0.0
    return -1.0


def extract_transitions(db, *, limit=200):
    """Read-only projection from existing dispatch17 table into RL-ready experience dicts."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='dispatch17'").fetchone():
        return []
    rows = db.execute(
        """SELECT task_id, project_id, state, agent_id, exit_code, attempts, reason, context, result
           FROM dispatch17 ORDER BY rowid ASC LIMIT ?""",
        (limit,),
    ).fetchall()
    transitions = []
    for r in rows:
        ctx = json.loads(r["context"]) if r["context"] else {}
        res = json.loads(r["result"]) if r["result"] else {}
        state_vec = {
            "project_id": r["project_id"],
            "execution_policy": ctx.get("execution_policy", "RESEARCH"),
            "allow_readonly_tools": bool(ctx.get("allow_readonly_tools", False)),
            "history_len": len(ctx.get("conversation_history") or []),
            "has_workspace": bool(ctx.get("authorized_workspace")),
        }
        action = {
            "agent_id": r["agent_id"] or "none",
            "strategy": (ctx.get("runtime19") or {}).get("execution_mode", "adaptive"),
        }
        has_deliv = bool(res.get("artifacts")) if isinstance(res, dict) else False
        reward = compute_reward(r["state"], r["exit_code"], r["attempts"], has_deliverable=has_deliv)
        transitions.append({
            "task_id": r["task_id"],
            "state": state_vec,
            "action": action,
            "outcome": {
                "state": r["state"],
                "exit_code": r["exit_code"],
                "attempts": r["attempts"],
                "reason": r["reason"] or "",
            },
            "reward": reward,
        })
    return transitions
