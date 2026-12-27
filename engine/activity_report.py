"""Unified deterministic Activity Reporting engine for DuoAI (zero LLM calls by default).

Aggregates existing sources read-only:
- autodev_state.json & autodev_backlog.json (sessions, org decisions, replans, receipts, failovers, peer reviews)
- autodev_memory.sqlite (episodic_lessons, shared_objectives)
- studio.sqlite (read-only dispatch17 snapshot counts; never double-counted with autodev sessions)
- Git history across isolated dev worktrees (deduplicated by commit SHA)
- RESEARCH_ISSUES.md (open research findings)
- host_health_monitor (live resource consumption & health urgency)

Invariants:
- Distinguishes completed sessions from objectively verified outcomes (never conflates them).
- Never fabricates missing metrics or double-counts commits/tasks across agents or worktrees.
- Supports natural-language window detection: 24h / today / week.
- Configurable daily/weekly digest settings via ~/.duo-research/activity_report_config.json.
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
DEFAULT_CONFIG_FILE = DEFAULT_HOME / "activity_report_config.json"
DEFAULT_CONFIG = {
    "daily_time": "22:00",
    "timezone": "Asia/Taipei",
    "weekly_enabled": True,
    "weekly_day": "Sun",
    "weekly_time": "22:00",
}
DEFAULT_REPOS = (
    Path("/home/augustine/DuoAI-semantic-core"),
    Path("/home/augustine/DuoAI-autodev-worker"),
    Path("/home/augustine/DuoAI-rc3"),
    Path("/home/augustine/DuoAI-rc2"),
    Path("/home/augustine/DuoAI-maturity-bench"),
)
DEFAULT_RESEARCH_ISSUES = Path("/home/augustine/DuoAI-semantic-core/RESEARCH_ISSUES.md")

_WINDOW_RE_WEEK = re.compile(r"(?:this week|past week|7\s*d|last\s*7\s*days|本週|這週|這禮拜|最近一週|過去一週|近\s*7\s*天)", re.I)
_WINDOW_RE_TODAY = re.compile(r"(?:\btoday\b|今天|今日)", re.I)
_WINDOW_RE_24H = re.compile(r"(?:24\s*h|past\s*24|last\s*24|過去\s*24|最近\s*24|這\s*24|一天內|昨天到現在)", re.I)
_ACTIVITY_QUERY_RE = re.compile(
    r"(?:what (?:have you|did duo|did you) (?:do|done|accomplish|complete|work on)|daily (?:report|digest|summary)|weekly summary|activity report)"
    r"|(?:做了什麼|完成了什麼|有什麼進度|工作報告|每日報告|每週報告|今天.*進度|這週.*進度|過去\s*24\s*小時)",
    re.I,
)
_OPEN_RI_RE = re.compile(r"^###\s+(RI-\d+)\s*[—–-]\s*(.+)$")
_TEST_PASS_RE = re.compile(
    r"(?:Ran\s+([1-9]\d*)\s+tests?[\s\S]{0,120}?\bOK\b|\b([1-9]\d*)\s+passed,\s*0\s+failed\b)",
    re.I,
)
_USER_VISIBLE_VERIFIED_RE = re.compile(r"USER_VISIBLE_VERIFIED\s*:\s*true", re.I)


def _classify_session_evidence(session):
    """Classify a session strictly from task-specific acceptance evidence.

    Never equates exit_code, organization.mode, commit prefixes, model agreement,
    or textual test claims alone with independent objective verification.
    Returns (tested_claim: bool, indep_verified: bool, user_visible: bool).
    """
    txt = ""
    rf = session.get("receipt_file")
    if rf:
        p = Path(rf)
        if p.is_file():
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")[:32768]
            except Exception:
                txt = ""
    tested_claim = bool(_TEST_PASS_RE.search(txt))
    acc = session.get("acceptance_receipt") or {}
    indep_verified = bool(
        isinstance(acc, dict)
        and acc.get("verified") is True
        and bool(acc.get("tool_receipts") or acc.get("evidence"))
    )
    user_visible = bool(_USER_VISIBLE_VERIFIED_RE.search(txt)) or bool(
        isinstance(acc, dict) and acc.get("user_visible_verified") is True
    )
    return tested_claim, indep_verified, user_visible


def load_config(path=DEFAULT_CONFIG_FILE):
    cfg = dict(DEFAULT_CONFIG)
    p = Path(path)
    if p.is_file():
        try:
            loaded = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cfg.update({k: v for k, v in loaded.items() if k in DEFAULT_CONFIG})
        except Exception:
            pass
    return cfg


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


def _collect_research_receipts(state_dir: Path, start_ts: float, end_ts: float | None = None):
    """Discover sprint research/swarm/review artifacts within [start_ts, end_ts].

    Deduplicates by SHA-256 content hash so byte-identical copies are counted once,
    ignores malformed JSON receipts, and parses explicit review verdicts.
    """
    import hashlib
    out = []
    seen_sha = set()
    base = Path(state_dir)
    if not base.is_dir():
        return out
    upper = float(time.time() if end_ts is None else end_ts)
    for p in sorted(base.glob("sprint_*")):
        candidates = (
            [p]
            if p.is_file()
            else list(p.rglob("receipt*.json")) + list(p.rglob("*codex*review*.txt")) + list(p.rglob("initial_patch.diff"))
        )
        for c in candidates:
            if not c.is_file():
                continue
            try:
                mt = c.stat().st_mtime
                if mt < start_ts or mt > upper:
                    continue
                blob = c.read_bytes()
            except OSError:
                continue
            sha = hashlib.sha256(blob).hexdigest()
            if sha in seen_sha:
                continue
            kind = "patch" if c.name.endswith(".diff") else ("review" if "review" in c.name.lower() else "receipt")
            verdict = None
            if kind == "receipt":
                try:
                    parsed = json.loads(blob.decode("utf-8"))
                    if not isinstance(parsed, dict):
                        continue
                except Exception:
                    continue
            elif kind == "review":
                txt = blob.decode("utf-8", errors="ignore")
                import re as _re
                verdict_re = _re.compile(
                    r"^\s*(?:final\s+)?verdict\s*:\s*\*{0,2}`?"
                    r"(READY_FOR_OWNER_RELEASE_APPROVAL|READY_FOR_STAGING_ACCEPTANCE|NEEDS_FIX)"
                    r"`?\*{0,2}\b",
                    _re.IGNORECASE,
                )
                matched = set()
                for line in txt.splitlines():
                    stripped = line.lstrip()
                    if stripped.startswith(">"):
                        continue
                    m = verdict_re.match(line)
                    if m:
                        matched.add(m.group(1).upper())
                if len(matched) == 1:
                    verdict = next(iter(matched))
                elif len(matched) > 1:
                    verdict = "UNRESOLVED_CONFLICT"
            seen_sha.add(sha)
            out.append({"name": c.name, "kind": kind, "mtime": mt, "sha256": sha[:12], "verdict": verdict})
    return sorted(out, key=lambda x: x["mtime"], reverse=True)


def _collect_open_research_issues(path: Path):
    if not path or not Path(path).is_file():
        return []
    issues = []
    in_open = False
    try:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if line.startswith("## Open Issues"):
                in_open = True
                continue
            if line.startswith("## ") and in_open:
                break
            if in_open:
                m = _OPEN_RI_RE.match(line.strip())
                if m:
                    issues.append({"id": m.group(1), "title": m.group(2).strip()[:90]})
    except Exception:
        pass
    return issues


def _collect_dispatch17_snapshot(studio_db: Path):
    """Read-only snapshot of dispatch17 task states (separate from autodev sessions)."""
    if not studio_db.is_file():
        return None
    try:
        con = sqlite3.connect(f"file:{studio_db}?mode=ro", uri=True, timeout=5.0)
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name='dispatch17'").fetchone():
            con.close()
            return None
        rows = con.execute("SELECT state, COUNT(*) FROM dispatch17 GROUP BY state").fetchall()
        con.close()
        return {str(st or "unknown"): int(cnt) for st, cnt in rows}
    except Exception:
        return None


def collect_activity(
    window="24h",
    *,
    now=None,
    state_dir=DEFAULT_HOME,
    repos=DEFAULT_REPOS,
    research_issues_path=DEFAULT_RESEARCH_ISSUES,
    include_live_host=True,
):
    start_ts, end_ts, lbl_zh, lbl_en = window_bounds(window, now=now)
    sd = Path(state_dir)
    st = _read_json(sd / "autodev_state.json", {"paused": False, "sessions": [], "replans": []})
    bl = _read_json(sd / "autodev_backlog.json", {"objectives": []})

    sessions = [s for s in st.get("sessions", []) if start_ts <= float(s.get("started_at") or 0) <= end_ts]
    completed_sessions = [s for s in sessions if s.get("outcome") in ("COMPLETED", "COMPLETED_PEER_AGREED")]
    tested_sessions = []
    indep_verified_sessions = []
    user_visible_sessions = []
    for s in sessions:
        tested, indep, user_vis = _classify_session_evidence(s)
        if tested:
            tested_sessions.append(s)
        if indep:
            indep_verified_sessions.append(s)
        if user_vis:
            user_visible_sessions.append(s)
    failed_or_blocked = [
        s for s in sessions
        if s.get("outcome") in ("FAILED", "BLOCKED_TOOL_ACCESS", "BLOCKED_UNAUTHORIZED_COMMAND")
    ]
    disputed = [s for s in sessions if s.get("outcome") == "DISPUTED"]
    failovers = [s for s in sessions if s.get("failover")]
    peer_reviews = [s for s in sessions if s.get("peer_review")]
    receipt_count = sum(1 for s in sessions if s.get("receipt_file"))
    memory_recalled = sum(1 for s in sessions if s.get("memory_recalled"))
    total_dur = round(sum(float(s.get("duration_s") or 0.0) for s in sessions), 1)

    by_agent = {}
    org_decisions = {}
    org_reasons = {}
    for s in sessions:
        ag = s.get("agent") or "unknown"
        by_agent[ag] = by_agent.get(ag, 0) + 1
        org = s.get("organization") or {}
        mode = org.get("mode") or "unknown"
        org_decisions[mode] = org_decisions.get(mode, 0) + 1
        if org.get("reason") and mode not in org_reasons:
            org_reasons[mode] = str(org["reason"])[:60]

    replans = [r for r in st.get("replans", []) if float(r.get("ts") or 0) >= start_ts]
    pending = [o["id"] for o in bl.get("objectives", []) if o.get("status") == "pending"]
    blocked_objs = [o["id"] for o in bl.get("objectives", []) if o.get("status") in ("blocked", "needs_review")]

    # Read-only SQLite stats
    lessons_count = 0
    active_shared_objs = []
    mem_db = sd / "autodev_memory.sqlite"
    if mem_db.is_file():
        try:
            con = sqlite3.connect(f"file:{mem_db}?mode=ro", uri=True, timeout=5.0)
            if con.execute("SELECT 1 FROM sqlite_master WHERE name='episodic_lessons'").fetchone():
                lessons_count = int(
                    con.execute("SELECT COUNT(*) FROM episodic_lessons WHERE created_at >= ?", (int(start_ts),)).fetchone()[0]
                )
            if con.execute("SELECT 1 FROM sqlite_master WHERE name='shared_objectives'").fetchone():
                cols = {r[1] for r in con.execute("PRAGMA table_info(shared_objectives)").fetchall()}
                if {"objective_id", "status"} <= cols:
                    rows = con.execute(
                        "SELECT objective_id FROM shared_objectives WHERE status IN ('pending', 'active', 'in_progress') LIMIT 5"
                    ).fetchall()
                    active_shared_objs = [str(r[0]) for r in rows]
            con.close()
        except Exception:
            pass

    dispatch17 = _collect_dispatch17_snapshot(sd / "studio.sqlite")
    commits = _collect_commits(repos, start_ts)
    research_receipts = _collect_research_receipts(sd, start_ts, end_ts)
    open_issues = _collect_open_research_issues(Path(research_issues_path) if research_issues_path else None)

    snap = hm.collect_snapshot() if include_live_host else None
    host = hm.assess_health(snap) if snap else None
    host_resources = None
    if snap:
        mem = snap.get("memory") or {}
        disk = snap.get("disk_root") or {}
        gpu = snap.get("gpu") or {}
        host_resources = {
            "ram_used_pct": mem.get("used_pct"),
            "disk_used_pct": disk.get("used_pct"),
            "cpu_temp_c": snap.get("cpu_temp_c"),
            "load1": snap.get("load1"),
            "gpu_temp_c": gpu.get("temp_c") if gpu.get("present") else None,
            "gpu_util_pct": gpu.get("util_pct") if gpu.get("present") else None,
            "gpu_mem_used_mb": gpu.get("mem_used_mb") if gpu.get("present") else None,
            "gpu_healthy": gpu.get("healthy") if gpu.get("present") else None,
        }

    return {
        "window": window,
        "label_zh": lbl_zh,
        "label_en": lbl_en,
        "paused": bool(st.get("paused", False)),
        "last_tick_status": st.get("last_tick_status"),
        "last_tick_budget": st.get("last_tick_budget"),
        "sessions_total": len(sessions),
        "completed_sessions": len(completed_sessions),
        "implemented_changes": len(commits),
        "tested_capabilities": len(tested_sessions),
        "objectively_verified": len(indep_verified_sessions),
        "user_visible_improvements": len(user_visible_sessions),
        "receipts_recorded": receipt_count,
        "sprint_artifacts_count": len(research_receipts),
        "sprint_artifact_kinds": {
            k: sum(1 for r in research_receipts if r["kind"] == k)
            for k in ("receipt", "review", "patch")
            if any(r["kind"] == k for r in research_receipts)
        },
        "sprint_review_verdicts": [r["verdict"] for r in research_receipts if r.get("verdict")],
        "memory_recalled": memory_recalled,
        "failed_or_blocked": len(failed_or_blocked),
        "disputed": len(disputed),
        "failovers": len(failovers),
        "peer_reviews": len(peer_reviews),
        "replans_count": len(replans),
        "org_decisions": org_decisions,
        "org_reasons": org_reasons,
        "total_duration_s": total_dur,
        "by_agent": by_agent,
        "dispatch17_snapshot": dispatch17,
        "unique_commits": len(commits),
        "recent_commits": commits[:6],
        "new_lessons": lessons_count,
        "open_research_issues": open_issues[:5],
        "pending_objectives": pending[:5],
        "active_shared_objectives": active_shared_objs,
        "blocked_objectives": blocked_objs[:5],
        "host_urgency": host.get("urgency") if host else "unknown",
        "host_reasons": host.get("reasons", []) if host else [],
        "host_resources": host_resources,
        "quota_ledger_path": str(sd / "autodev_quota_ledger.json") if (sd / "autodev_quota_ledger.json").is_file() else None,
    }


def _fmt_host_resources(hr, *, zh=True):
    if not hr:
        return None
    parts = []
    if hr.get("ram_used_pct") is not None:
        parts.append(f"RAM {hr['ram_used_pct']}%")
    if hr.get("disk_used_pct") is not None:
        parts.append(f"{'磁碟' if zh else 'Disk'} {hr['disk_used_pct']}%")
    if hr.get("cpu_temp_c") is not None:
        parts.append(f"CPU {hr['cpu_temp_c']}°C")
    if hr.get("load1") is not None:
        parts.append(f"load {hr['load1']}")
    if hr.get("gpu_temp_c") is not None:
        gpu_txt = f"GPU {hr['gpu_temp_c']}°C"
        if hr.get("gpu_util_pct") is not None:
            gpu_txt += f"/{hr['gpu_util_pct']}%"
        parts.append(gpu_txt)
    return " · ".join(parts) if parts else None


def _truncate_discord(text, limit=1900):
    if len(text) <= limit:
        return text
    return text[: limit - 24].rstrip() + "\n…（內容過長已截斷）"


def _save_full_report_artifact(ev_key, full_text, *, state_dir=DEFAULT_HOME):
    reports_dir = Path(state_dir) / "activity_reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", str(ev_key or "report"))[:80]
    out = reports_dir / f"{safe}.md"
    out.write_text(full_text, encoding="utf-8")
    try:
        out.chmod(0o600)
    except Exception:
        pass
    return out


def format_report(data, *, zh=True):
    """Render concise, hierarchical Markdown report with 4-tier evidence separation."""
    hr_txt = _fmt_host_resources(data.get("host_resources"), zh=zh)
    org_str = ", ".join(
        f"{m}×{n}" + (f"({data['org_reasons'][m]})" if data.get("org_reasons", {}).get(m) else "")
        for m, n in (data.get("org_decisions") or {}).items()
    )

    _TICK_LABELS_ZH = {
        "provider_quota_exhausted": "模型額度不足",
        "replan_budget_exhausted": "內部規劃預算已滿（非額度不足）",
        "replan_daily_budget_reached": "內部規劃預算已滿（非額度不足）",
        "blocked_external": "外部阻擋",
        "dormant_no_new_signal": "休眠（無新訊號）",
        "dormant_no_meaningful_work": "休眠（無新工作）",
    }
    _TICK_LABELS_EN = {
        "provider_quota_exhausted": "provider quota exhausted",
        "replan_budget_exhausted": "internal replan budget exhausted",
        "replan_daily_budget_reached": "internal replan budget exhausted",
        "blocked_external": "external blocker",
        "dormant_no_new_signal": "dormant (no new signal)",
        "dormant_no_meaningful_work": "dormant (no meaningful work)",
    }
    tick_st = data.get("last_tick_status")

    if zh:
        status_zh = "已暫停" if data["paused"] else (_TICK_LABELS_ZH.get(tick_st) or "運行中")
        lines = [
            f"📊 **DuoAI 活動報告 — {data['label_zh']}**",
            f"• 狀態：{status_zh}｜主機健康：`{data['host_urgency']}`",
            f"• 證據分層：實作變更 **{data['implemented_changes']}** 筆提交｜已測試 **{data['tested_capabilities']}**/{data['sessions_total']} 回合｜**獨立驗證 {data['objectively_verified']}**｜使用者可見改善 **{data['user_visible_improvements']}**（完成回合 {data['completed_sessions']}，執行收據 {data.get('receipts_recorded', 0)}）",
        ]
        if org_str or data.get("replans_count"):
            lines.append(f"• 自主決策與理由：{org_str or '無'}｜自動重規劃 {data.get('replans_count', 0)} 次")
        ri_txt = f"｜未結研究議題 {len(data.get('open_research_issues') or [])} 項" if data.get("open_research_issues") else ""
        lines.append(
            f"• 協作與研究：跨模型互審 {data['peer_reviews']} 次｜新增記憶 {data['new_lessons']} 則（喚回 {data.get('memory_recalled', 0)} 次）{ri_txt}"
        )
        lines.append(
            f"• 失敗與恢復：失敗/阻擋 {data['failed_or_blocked']}｜分歧 {data['disputed']}｜自動切換 {data['failovers']}"
        )
        cost_line = f"• 模型與資源：{data['total_duration_s']}s｜模型分布 {data['by_agent'] or '無'}"
        if hr_txt:
            cost_line += f"｜{hr_txt}"
        lines.append(cost_line)
        if data.get("sprint_artifacts_count"):
            kinds = ", ".join(f"{k}:{v}" for k, v in (data.get("sprint_artifact_kinds") or {}).items())
            v_txt = f"｜審查結論 {', '.join(data['sprint_review_verdicts'][:3])}" if data.get("sprint_review_verdicts") else ""
            lines.append(f"  - 研究/審查產物（SHA 去重，不計入執行回合）：{data['sprint_artifacts_count']} 份（{kinds}）{v_txt}")
        if data.get("dispatch17_snapshot"):
            d17 = ", ".join(f"{k}:{v}" for k, v in sorted(data["dispatch17_snapshot"].items()))
            lines.append(f"  - Runtime 任務快照（`dispatch17`，不與回合重複計算）：{d17}")
        if data.get("quota_ledger_path"):
            try:
                import quota_scheduler as qs
                lines.append("• 配額與自主排程：")
                lines.append(qs.format_quota_summary(Path(data["quota_ledger_path"]), zh=True))
            except Exception:
                lines.append("  - 配額帳本目前無法讀取。")
        if data.get("recent_commits"):
            lines.append("• 近期實作提交（不代表已獨立驗證）：")
            for c in data["recent_commits"][:3]:
                lines.append(f"  - `{c['sha']}` {c['subject']}")
        next_objs = data.get("pending_objectives") or data.get("active_shared_objectives") or []
        if next_objs:
            lines.append(f"• 目前目標與下一步：{', '.join(next_objs[:4])}")
        if data["blocked_objectives"] or data["host_reasons"]:
            lines.append("• 需你決定／待關注：")
            for b in data["blocked_objectives"]:
                lines.append(f"  - 目標阻擋或待審：`{b}`")
            for r in data["host_reasons"]:
                lines.append(f"  - 主機：{r}")
        return "\n".join(lines)

    status_en = "Paused" if data["paused"] else (_TICK_LABELS_EN.get(tick_st) or "Running")
    lines = [
        f"📊 **DuoAI Activity Report — {data['label_en']}**",
        f"• Status: {status_en} | Host health: `{data['host_urgency']}`",
        f"• Evidence tiers: implemented **{data['implemented_changes']}** commits | tested **{data['tested_capabilities']}**/{data['sessions_total']} sessions | **independently verified {data['objectively_verified']}** | user-visible **{data['user_visible_improvements']}** (completed {data['completed_sessions']}, receipts {data.get('receipts_recorded', 0)})",
    ]
    if org_str or data.get("replans_count"):
        lines.append(f"• Autonomous decisions: {org_str or 'none'} | replans {data.get('replans_count', 0)}")
    ri_txt = f" | open research issues {len(data.get('open_research_issues') or [])}" if data.get("open_research_issues") else ""
    lines.append(
        f"• Collaboration & research: peer reviews {data['peer_reviews']} | new lessons {data['new_lessons']} (recalled {data.get('memory_recalled', 0)}){ri_txt}"
    )
    lines.append(
        f"• Failures & recovery: failed/blocked {data['failed_or_blocked']} | disputed {data['disputed']} | failovers {data['failovers']}"
    )
    cost_line = f"• Model usage & resources: {data['total_duration_s']}s | agents {data['by_agent'] or 'none'}"
    if hr_txt:
        cost_line += f" | {hr_txt}"
    lines.append(cost_line)
    if data.get("dispatch17_snapshot"):
        d17 = ", ".join(f"{k}:{v}" for k, v in sorted(data["dispatch17_snapshot"].items()))
        lines.append(f"  - Runtime task snapshot (`dispatch17`, not double-counted): {d17}")
    if data.get("quota_ledger_path"):
        try:
            import quota_scheduler as qs
            lines.append("• Quota and autonomous scheduling:")
            lines.append(qs.format_quota_summary(Path(data["quota_ledger_path"]), zh=False))
        except Exception:
            lines.append("  - Quota ledger unavailable.")
    if data.get("recent_commits"):
        lines.append("• Recent implemented commits (not yet independently verified):")
        for c in data["recent_commits"][:3]:
            lines.append(f"  - `{c['sha']}` {c['subject']}")
    next_objs = data.get("pending_objectives") or data.get("active_shared_objectives") or []
    if next_objs:
        lines.append(f"• Current & next objectives: {', '.join(next_objs[:4])}")
    if data["blocked_objectives"] or data["host_reasons"]:
        lines.append("• Attention needed:")
        for b in data["blocked_objectives"]:
            lines.append(f"  - Objective blocked/review: `{b}`")
        for r in data["host_reasons"]:
            lines.append(f"  - Host: {r}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--window", choices=("24h", "today", "week"), default="24h")
    ap.add_argument("--en", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--send-discord", action="store_true")
    ap.add_argument("--event-suffix", default="")
    args = ap.parse_args()
    data = collect_activity(args.window)
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
        return
    full_text = format_report(data, zh=not args.en)
    print(full_text)
    if args.send_discord:
        suffix = f"-{args.event_suffix}" if args.event_suffix else ""
        ev_key = f"digest-{args.window}-{datetime.date.today().isoformat()}{suffix}"
        cmd = [
            "/home/augustine/midnight-luna/.venv/bin/python",
            str(Path(__file__).resolve().parent / "discord_notify.py"),
            "--level", "milestone",
            "--event-key", ev_key,
        ]
        if len(full_text) > 1900:
            artifact = _save_full_report_artifact(ev_key, full_text)
            cmd.extend(["--summary", _truncate_discord(full_text), "--artifact", str(artifact)])
        else:
            cmd.extend(["--summary", full_text])
        subprocess.run(cmd, cwd=str(Path(__file__).resolve().parent), timeout=40)


if __name__ == "__main__":
    main()
