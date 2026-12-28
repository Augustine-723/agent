"""Read-only, evidence-linked research queries over the existing autodev ledger."""
import fcntl
import hashlib
import json
import os
import re
import stat
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import execution_policy
import research_artifact_bridge as bridge

_TZ = ZoneInfo("Asia/Taipei")
_TOPIC = re.compile(r"(?i)\b(?:rl|drl|gnn|gatedgcn|ppo|sac|slam|ros\s*2|nav2|robot(?:ics)?|world models?|sim[- ]to[- ]real|crowd|navigation)\b|強化學習|導航|機器人|具身")
_HISTORICAL = re.compile(r"今天|今日|目前|現在|剛才|最新|近期|最近|today|current|recent|latest|already", re.I)
_RESEARCH = re.compile(r"研究|論文|發現|自主開發|待辦|research|discover|findings|papers|autodev|backlog", re.I)
_QUERY = re.compile(r"什麼|哪些|幾項|進度|成果|狀態|待辦|發現|列出|整理|查詢|檢查|what|which|progress|findings|list|show|summari[sz]e", re.I)
_NEW = re.compile(r"幫我研究|請研究|開始研究|重新研究|新研究任務|搜尋|搜索|上網|查找新|寫一份|生成|產出|建立|新增任務|\b(?:search|browse|investigate|create|generate|draft|write|start|new research)\b", re.I)
_CONTROL = re.compile(r"暫停|恢復|取消|重啟|部署|修改程式|\b(?:pause|resume|cancel|restart|deploy)\b", re.I)
_ACTIVITY_REPORT = re.compile(r"活動報告|開發報告|\bactivity\s+reports?\b", re.I)
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,110}\Z")
_SESSION = re.compile(r"autodev-[a-f0-9]{12}\Z")
_COMPLETE = {"COMPLETED", "COMPLETED_UNREVIEWED", "COMPLETED_PEER_AGREED", "DISPUTED"}
_SECRET = re.compile(r"(?i)(?:sk-[a-z0-9]{12,}|ghp_[a-z0-9]{20,}|(?:token|secret|password|api[_-]?key)\s*[:=]\s*[^\s,;]+)")
_MAX_JSON = 32 * 1024 * 1024
_MAX_REPORT = 2 * 1024 * 1024


def matches(message):
    """Existing research retrieval, not a fresh search or a task-control command."""
    msg = str(message or "").strip()
    if not msg or msg.startswith("/") or execution_policy.inspection_forbidden(msg):
        return False
    # Removing mutation-denial phrases here avoids interpreting "do not modify" as control.
    intent_text = re.sub(r"(?:不|不要|禁止|不得|勿|無需)(?:再|重新)?(?:新增任務|搜尋|搜索|修改程式|取消|重啟|部署)|(?:do not|don't|never)\s+(?:start|create|search|browse|modify|deploy|cancel|restart)\b", "", msg, flags=re.I)
    if _NEW.search(intent_text) or _CONTROL.search(intent_text) or _ACTIVITY_REPORT.search(msg):
        return False
    return bool(_HISTORICAL.search(msg) and _RESEARCH.search(msg) and _QUERY.search(msg))


def _read(path, limit):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise ValueError("not a regular file")
        data = f.read(limit + 1)
    if len(data) > limit:
        raise ValueError("file exceeds query limit")
    return data


def _json(path):
    obj = json.loads(_read(path, _MAX_JSON))
    if not isinstance(obj, dict):
        raise ValueError("invalid state")
    return obj


def _snapshot(base):
    # Never create a control lock or state files in a read-only query.
    fd = os.open(base / "autodev_ctl.lock", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as lock:
        if not stat.S_ISREG(os.fstat(lock.fileno()).st_mode):
            raise ValueError("invalid control lock")
        deadline = time.monotonic() + 1
        while True:
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_SH | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("research snapshot busy")
                time.sleep(.025)
        return _json(base / "autodev_state.json"), _json(base / "autodev_backlog.json")


def _clean(value, limit=400):
    return _SECRET.sub("[REDACTED]", str(value or "")).replace("@everyone", "@\u200beveryone").replace("@here", "@\u200bhere")[:limit]


def _day(ts):
    try:
        return datetime.fromtimestamp(float(ts), _TZ).date()
    except (ValueError, TypeError, OSError, OverflowError):
        return None


def _attachment(name, raw):
    return {"filename": name, "bytes": raw, "sha256": hashlib.sha256(raw).hexdigest()}


def _receipt(row, current, rdir, allowed):
    oid, sid = row.get("objective_id"), row.get("session_id")
    if not isinstance(oid, str) or not _ID.fullmatch(oid) or ".." in oid:
        raise ValueError("invalid objective ID")
    if not isinstance(sid, str) or not _SESSION.fullmatch(sid):
        raise ValueError("invalid session")
    if current is None or current.get("last_session_id") != sid:
        raise ValueError("receipt may have been superseded")
    path = bridge.resolve_authorized_receipt(rdir, oid + ".md")
    raw = _read(path, _MAX_REPORT)
    # The canonical scheduler binds each receipt header to the exact objective/session.
    if not raw.startswith(f"# {oid} ({sid},".encode()):
        raise ValueError("receipt/session mismatch")
    linked = bridge.extract_explicit_artifact_path(path, allowed) if allowed else None
    # Recheck receipt after parsing a linked path (receipt files can be replaced).
    if _read(path, _MAX_REPORT) != raw:
        raise ValueError("receipt changed")
    if linked:
        return _read(linked, _MAX_REPORT), "完整報告（授權連結）"
    return raw, "執行收據（未確認是否完整報告）"


def query(message, *, state_dir=None, receipts_dir=None, allowed_dirs=None, now=None):
    """No model calls, no new task, no writes; report recorded evidence and gaps."""
    base = Path(state_dir or os.environ.get("DUO_AUTODEV_STATE_DIR") or Path.home() / ".duo-research")
    rdir = Path(receipts_dir or os.environ.get("DUO_AUTODEV_RECEIPTS_DIR") or base / "autodev_receipts")
    allowed = tuple(allowed_dirs if allowed_dirs is not None else filter(None, os.environ.get("DUO_ALLOWED_ARTIFACT_DIRS", "").split(os.pathsep)))
    try:
        state, backlog = _snapshot(base)
        sessions, objectives = state["sessions"], backlog["objectives"]
        if not isinstance(sessions, list) or not isinstance(objectives, list):
            raise ValueError("invalid research schema")
    except (OSError, ValueError, KeyError, TimeoutError):
        return {"ok": False, "action": "autodev_research_query", "error": "research_snapshot_unavailable",
                "reply": "目前無法取得自主研究紀錄，未新增任務，也不會把未知狀態當成沒有成果。請稍後再查。"}
    today = (now or datetime.now(_TZ)).astimezone(_TZ).date()
    objs = {o["id"]: o for o in objectives if isinstance(o, dict) and isinstance(o.get("id"), str)}
    rows = [s for s in sessions if isinstance(s, dict) and _day(s.get("finished_at")) == today]
    complete = [s for s in rows if s.get("outcome") in _COMPLETE]
    pending = [o for o in objs.values() if o.get("status") == "pending"]
    active = [o for o in objs.values() if o.get("status") in ("running", "in_progress")]
    focus = bool(_TOPIC.search(message))
    def related(s):
        obj = objs.get(s.get("objective_id"), {})
        return bool(_TOPIC.search(" ".join(str(x or "") for x in (s.get("objective_id"), obj.get("prompt"), obj.get("title")))))
    verified = sum(s.get("objective_verified") is True for s in complete)
    lines = [f"# 自主研究紀錄 — {today}（台北時間）",
             f"今日完成／待審查回合 {len(complete)}；客觀驗證 {verified}；其他結果 {len(rows)-len(complete)}；待辦 {len(pending)}。",
             "資料來自實際排程帳本；沒有重新搜尋網路。論文連結與實驗主張取自既有產物，未在本次查詢獨立驗證。",
             "正在執行：" + ("、".join(_clean(o["id"]) for o in active) if active else "帳本未記錄執行中目標（不代表 worker 必定閒置）"),
             "", "## 待辦目標"]
    for o in sorted(pending, key=lambda o: (o.get("priority") if isinstance(o.get("priority"), (int,float)) else 999, o["id"]))[:100]:
        lines.append(f"- {_clean(o['id'])}：{_clean(o.get('title') or o.get('prompt'), 300)}")
    lines += ["", "## 今日已記錄的研究回合"]
    for s in rows[-100:]:
        lines.append(f"- {_clean(s.get('objective_id'))} | {_clean(s.get('outcome'))} | 客觀驗證：{'是' if s.get('objective_verified') is True else '未確認'}")
    candidates = [s for s in reversed(complete) if not focus or related(s)]
    attachments, highlights = [], []
    if focus and not candidates:
        lines += ["", "今天尚無可由目標／提示確認為 RL、DRL 或機器人導航的完成回合。"]
    lines += ["", "## 既有研究產物（最多三份；完整內容見附件）"]
    for s in candidates[:3]:
        oid = s.get("objective_id")
        try:
            raw, kind = _receipt(s, objs.get(oid), rdir, allowed)
        except (OSError, ValueError, PermissionError):
            lines.append(f"- {_clean(oid)}：找不到可確認歸屬的授權報告；不推測內容。")
            continue
        name = oid + ".md"
        attachments.append(_attachment(name, raw))
        body = raw.decode("utf-8", errors="replace")
        excerpt = _clean(body.partition("\n")[2].strip() or body, 350)
        lines += [f"### {_clean(oid)} — {kind}", excerpt]
        urls = list(dict.fromkeys(re.findall(r"https?://[^\s<>\"\])]+", body)))
        if urls:
            lines += ["來源（報告所載）:"] + ["- " + _clean(u, 300) for u in urls[:12]]
        highlights.append(f"• {_clean(oid, 90)}：{kind}\n{_clean(excerpt, 180)}")
    if not attachments:
        lines.append("沒有符合且可讀取的授權產物。")
    index = ("\n".join(lines) + "\n").encode("utf-8")
    attachments.insert(0, _attachment("autodev-research-summary.md", index))
    reply = f"今日自主研究（{today}）：完成／待審查回合 {len(complete)}，客觀驗證 {verified}，待辦 {len(pending)}。\n"
    if highlights:
        reply += "\n".join(highlights) + "\n"
    else:
        reply += "尚無符合查詢且可確認歸屬的報告。\n"
    reply += "附件包含實際帳本摘要與可取得的原始產物；本次未重新查網或新增任務。"
    return {"ok": True, "action": "autodev_research_query", "reply": reply,
            "deliver_attachments": True, "attachments": attachments}
