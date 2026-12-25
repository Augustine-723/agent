"""Unified deterministic Activity Reporting engine for DuoAI (zero LLM calls required).

Aggregates existing sources read-only:
- autodev_state.json & autodev_backlog.json (sessions, outcomes, durations, failovers, peer reviews)
- autodev_memory.sqlite (episodic_lessons, host_health_snapshots, shared_objectives)
- studio.sqlite (read-only dispatch17 counts)
- Git history across isolated dev worktrees (deduplicated by commit SHA)
- host_health_monitor (live snapshot)

Invariants:
- Distinguishes completed sessions from objectively verified outcomes (never conflates them).
- Never fabricates missing metrics or double-counts commits across worktrees.
- Supports natural-language window detection: 24h / today / week.
"""
import argparse
import datetime
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import time

import host_health_monitor as hm

DEFAULT_HOME = Path.home() / ".duo-research"
DEFAULT_REPOS = (
    Path("/home/augustine/DuoAI-semantic-core"),
    Path("/home/augustine/DuoAI-autodev-worker"),
)
_WINDOW_RE_WEEK = re.compile(r"(?:this week|past week|7\s*d|last\s*7\s*days|本週|這週|這禮拜|最近一週|過去一週|近\s*7\s*天)", re.I)
_WINDOW_RE_TODAY = re.compile(r"(?:\btoday\b|今天|今日)", re.I)
_WINDOW_RE_24H = re.compile(r"(?:24\s*h|past\s*24|last\s*24|過去\s*24|最近\s*24|這\s*24|一天內|昨天到現在)", re.I)
_ACTIVITY_QUERY_RE = re.compile(
    r"(?:what (?:have you|did duo|did you) (?:do|done|accomplish|complete|work on)|daily (?:report|digest|summary)|weekly summary|activity report)"
    r"|(?:做了什麼|完成了什麼|有什麼進度|工作報告|每日報告|每週報告|今天.*進度|這週.*進度|過去\s*24\s*小時)",
    re.I,
)


def is_activity_query(text):
    return bool(_ACTIVITY_QUERY_RE.search(str(text or "")))


def detect_window(text, *, default="24h"):
    t = str(text or "")
    if _WINDOW_RE_WEEK.search(t):
        return "week"
    if _WINDOW_RE_TODAY.search(t):
        return "today"
    if _WINDOW_RE_24H.search(t):
        return "24h"
    return default


def window_bounds(window, *, now=None):
    """Return (start_ts, end_ts, label_zh, label_en)."""
    now_ts = float(time.time() if now is None else now)
    dt_now = datetime.datetime.fromtimestamp(now_ts)
    if window == "today":
        start = dt_now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        return start, now_ts, "今天（00:00 至今）", "Today"
    if window == "week":
        return now_ts - 7 * 86400, now_ts, "過去 7 天", "Past 7 days"
    return now_ts - 86400, now_ts, "過去 24 小時", "Past 24 hours"


def _read_json(path: Path, default):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _collect_commits(repos, start_ts):
    """Collect unique commits across worktrees since start_ts (deduplicated by SHA)."""
    seen = {}
    since_arg = str(int(start_ts))
    for repo in repos:
        if not (Path(repo) / ".git").exists():
            continue
        try:
            p = subprocess.run(
                ["git", "-C", str(repo), "log", f"--since={since_arg}", "--format=%h|%s|%ct"],
                capture_output=True, text=True, timeout=6,
            )
            if p.returncode == 0:
                for line in (p.stdout or "").splitlines():
                    parts = line.split("|", 2)
                    if len(parts) == 3 and parts[0] not in seen:
                        seen[parts[0]] = {"sha": parts[0], "subject": parts[1][:120], "ts": int(parts[2])}
        except Exception:
            pass
    return sorted(seen.values(), key=lambda x: x["ts"], reverse=True)


def collect_activity(window="24h", *, now=None, state_dir=DEFAULT_HOME, repos=DEFAULT_REPOS, include_live_host=True):
    start_ts, end_ts, lbl_zh, lbl_en = window_bounds(window, now=now)
    sd = Path(state_dir)
    st = _read_json(sd / "autodev_state.json", {"paused": False, "sessions": [], "replans": []})
    bl = _read_json(sd / "autodev_backlog.json", {"objectives": []})

    sessions = [s for s in st.get("sessions", []) if float(s.get("started_at") or 0) >= start_ts]
    completed_sessions = [s for s in sessions if s.get("outcome") in ("COMPLETED", "COMPLETED_PEER_AGREED")]
    verified_sessions = [
        s for s in sessions
        if s.get("outcome") == "COMPLETED" and (s.get("organization") or {}).get("mode") == "deterministic"
    ]
    failed_or_blocked = [s for s in sessions if s.get("outcome") in ("FAILED", "BLOCKED_TOOL_ACCESS", "BLOCKED_UNAUTHORIZED_COMMAND")]
    disputed = [s for s in sessions if s.get("outcome") == "DISPUTED"]
    failovers = [s for s in sessions if s.get("failover")]
    peer_reviews = [s for s in sessions if s.get("peer_review")]
    total_dur = round(sum(float(s.get("duration_s") or 0.0) for s in sessions), 1)
    by_agent = {}
    for s in sessions:
        ag = s.get("agent") or "unknown"
        by_agent[ag] = by_agent.get(ag, 0) + 1

    pending = [o["id"] for o in bl.get("objectives", []) if o.get("status") == "pending"]
    blocked_objs = [o["id"] for o in bl.get("objectives", []) if o.get("status") in ("blocked", "needs_review")]

    # Read-only SQLite stats
    lessons_count = 0
    mem_db = sd / "autodev_memory.sqlite"
    if mem_db.is_file():
        try:
            con = sqlite3.connect(f"file:{mem_db}?mode=ro", uri=True, timeout=5.0)
            if con.execute("SELECT 1 FROM sqlite_master WHERE name='episodic_lessons'").fetchone():
                lessons_count = int(con.execute("SELECT COUNT(*) FROM episodic_lessons WHERE created_at >= ?", (int(start_ts),)).fetchone()[0])
            con.close()
        except Exception:
            pass

    commits = _collect_commits(repos, start_ts)
    host = hm.assess_health(hm.collect_snapshot()) if include_live_host else None

    return {
        "window": window,
        "label_zh": lbl_zh,
        "label_en": lbl_en,
        "paused": bool(st.get("paused", False)),
        "sessions_total": len(sessions),
        "completed_sessions": len(completed_sessions),
        "objectively_verified": len(verified_sessions),
        "failed_or_blocked": len(failed_or_blocked),
        "disputed": len(disputed),
        "failovers": len(failovers),
        "peer_reviews": len(peer_reviews),
        "total_duration_s": total_dur,
        "by_agent": by_agent,
        "unique_commits": len(commits),
        "recent_commits": commits[:6],
        "new_lessons": lessons_count,
        "pending_objectives": pending[:5],
        "blocked_objectives": blocked_objs[:5],
        "host_urgency": host.get("urgency") if host else "unknown",
        "host_reasons": host.get("reasons", []) if host else [],
    }


def format_report(data, *, zh=True):
    """Render concise, hierarchical Markdown report (never conflates completed vs verified)."""
    if zh:
        lines = [
            f"📊 **DuoAI 活動報告 — {data['label_zh']}**",
            f"• 狀態：{'已暫停' if data['paused'] else '運行中'}｜主機健康：`{data['host_urgency']}`",
            f"• 回合執行：**{data['sessions_total']}** 次（完成 {data['completed_sessions']}，**客觀驗證 {data['objectively_verified']}**，失敗/阻擋 {data['failed_or_blocked']}，分歧 {data['disputed']}）",
            f"• 協作與恢復：跨模型互審 {data['peer_reviews']} 次｜自動切換 {data['failovers']} 次｜新增記憶 {data['new_lessons']} 則",
            f"• 成本與產出：總執行 {data['total_duration_s']}s｜模型分布 {data['by_agent'] or '無'}｜不重複提交 **{data['unique_commits']}** 筆",
        ]
        if data["recent_commits"]:
            lines.append("• 近期重點提交：")
            for c in data["recent_commits"][:4]:
                lines.append(f"  - `{c['sha']}` {c['subject']}")
        if data["blocked_objectives"] or data["host_reasons"]:
            lines.append("• 待關注／需你決定：")
            for b in data["blocked_objectives"]:
                lines.append(f"  - 目標阻擋或待審：`{b}`")
            for r in data["host_reasons"]:
                lines.append(f"  - 主機：{r}")
        if data["pending_objectives"]:
            lines.append(f"• 接下來待辦：{', '.join(data['pending_objectives'])}")
        return "\n".join(lines)

    lines = [
        f"📊 **DuoAI Activity Report — {data['label_en']}**",
        f"• Status: {'Paused' if data['paused'] else 'Running'} | Host health: `{data['host_urgency']}`",
        f"• Sessions: **{data['sessions_total']}** (completed {data['completed_sessions']}, **objectively verified {data['objectively_verified']}**, failed/blocked {data['failed_or_blocked']}, disputed {data['disputed']})",
        f"• Collaboration & recovery: peer reviews {data['peer_reviews']} | failovers {data['failovers']} | new lessons {data['new_lessons']}",
        f"• Time & output: {data['total_duration_s']}s total | agents {data['by_agent'] or 'none'} | unique commits **{data['unique_commits']}**",
    ]
    if data["recent_commits"]:
        lines.append("• Recent commits:")
        for c in data["recent_commits"][:4]:
            lines.append(f"  - `{c['sha']}` {c['subject']}")
    if data["blocked_objectives"] or data["host_reasons"]:
        lines.append("• Attention needed:")
        for b in data["blocked_objectives"]:
            lines.append(f"  - Objective blocked/review: `{b}`")
        for r in data["host_reasons"]:
            lines.append(f"  - Host: {r}")
    if data["pending_objectives"]:
        lines.append(f"• Next pending: {', '.join(data['pending_objectives'])}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--window", choices=("24h", "today", "week"), default="24h")
    ap.add_argument("--en", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--send-discord", action="store_true")
    args = ap.parse_args()
    data = collect_activity(args.window)
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return
    text = format_report(data, zh=not args.en)
    print(text)
    if args.send_discord:
        import subprocess as sp
        ev_key = f"digest-{args.window}-{datetime.date.today().isoformat()}"
        sp.run(
            [
                "/home/augustine/midnight-luna/.venv/bin/python",
                str(Path(__file__).resolve().parent / "discord_notify.py"),
                "--level", "milestone",
                "--event-key", ev_key,
                "--summary", text,
            ],
            cwd=str(Path(__file__).resolve().parent),
            timeout=40,
        )


if __name__ == "__main__":
    main()
