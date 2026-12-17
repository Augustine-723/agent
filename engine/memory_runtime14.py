"""Opt-in shared-memory runtime adapter. Reuses the existing scheduler and notices."""
import os
from shared_memory14 import Vault, _text


def configured():
    root=os.environ.get("DUO_MEMORY_ROOT")
    return Vault(root) if root else None


def status(topic):
    vault=configured()
    if not vault or not topic:
        return {"status":"DISABLED"}
    try:
        state=vault.resume(topic)
        return {"status":state["status"],"sync":last_sync,"heads":[e["ref"] for e in state["heads"]],
                "pending":sum(len(m["decisions"]["pending"]) for m in (state["personal"],state["project"])),
                "conflicts":sum(len(m["decisions"]["conflicts"]) for m in (state["personal"],state["project"])),
                "git_conflict":state["git_conflict"],"integrity":len(state["missing_parents"])+sum(len(m["decisions"]["integrity_issues"]) for m in (state["personal"],state["project"]))}
    except (ValueError,OSError,TypeError,KeyError):
        return {"status":"NEEDS_USER","error":"Shared memory could not be read; inspect local vault."}


def gate(record):
    """Gate new model decisions, never poll/interrupt a running local job."""
    if not record.get("topic") or record.get("collection14"):
        return None
    state=status(record["topic"])
    if state["status"]=="NEEDS_USER":
        return "共享記憶有未結案決策、交接衝突或讀取問題。請先在記憶管理處確認後續跑。"
    return None


def milestone(record):
    """Save concise, idempotent event; never claim that agent text is evidence."""
    vault=configured()
    topic=record.get("topic")
    if not vault or not topic or record["state"] not in ("done","blocked","paused","error","stopped","waiting_user"):
        return None
    key="job-"+record["id"]+"-"+record["state"]
    try:
        evidence=record.get("experiment117") or {}
        validation=evidence.get("validation") or {}
        text=f"Job: {record['id']}\nState: {record['state']}\n"
        if evidence.get("id"):
            text+=f"Evidence task reference: {evidence['id']}\n"
        if validation.get("valid") is True and evidence.get("status")=="ACCEPTED":
            text+="Recorded validation: ACCEPTED (see task record for evidence).\n"
        note=record.get("note") or record.get("report")
        if isinstance(note,str) and note.strip():
            try:
                text+="\nReported summary (not independent proof):\n"+_text(note[:1800])
            except ValueError:
                text+="\nSummary omitted by credential filter."
        text=text.strip()
        if any(e.get("key")==key and e["text"]==text for e in vault.entries(topic)):
            return "saved"
        # Append-only progress separate from external agent handoff heads.
        vault._append(topic,"progress",text,key=key)
        return "saved"
    except (ValueError,OSError,TypeError,KeyError):
        return "memory-write-failed"


def sync_worker(stop=None, interval=60):
    """Independent I/O loop: never holds SQLite locks or stalls research workers."""
    import threading
    stop=stop or threading.Event()
    while not stop.is_set():
        vault=configured()
        if not vault or os.environ.get("DUO_MEMORY_AUTOSYNC")!="1":
            return
        from memory_sync14 import autosync
        result=autosync(vault)
        # Only a short status; no remote URLs, stderr, or note text in diagnostics.
        global last_sync
        last_sync=result["status"]
        stop.wait(interval)


last_sync="not-run"
