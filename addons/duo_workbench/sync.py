"""Map one Odoo task to one Duo work item and an auditable result."""

def new_job(key, goal, topic=None, parent=None):
    job = {"action":"new", "integration_key":key, "topic":topic or "odoo-"+key, "goal":goal,
           "managed":True, "adaptive":True, "workflow":"duo-agent", "prefer":"o", "gm":"gemini-4-neon-high"}
    if parent:
        job["parent"] = parent
    return job


def result_fields(job):
    state = job.get("state")
    question = (job.get("assistant") or {}).get("question") or {}
    task = job.get("experiment") or {}
    proof = task.get("validation") or {}
    revision = proof.get("revision") or {}
    bound = (state=="done" and task.get("status")=="ACCEPTED" and proof.get("valid") is True
             and task.get("revision")==revision and revision.get("sha256"))
    evidence = []
    if job.get("sharedMemorySave")=="memory-write-failed":
        evidence.append("共享記憶未保存：請檢查筆記工作區；原始任務紀錄仍保留。")
    if task.get("id"):
        evidence.append("Duo 驗收任務 " + task["id"])
    if revision.get("sha256"):
        evidence.append("版本 SHA256 " + revision["sha256"])
    ci=job.get("ci") or {}
    if ci.get("status"):
        evidence.append("GitHub CI · "+ci["status"]+" · PR "+str(ci.get("pr"))+"（快照，非合併核准）")
    route=(job.get("assistant") or {}).get("model_route") or {}
    terminal=route.get("terminal") or task.get("terminal")
    if terminal:
        evidence.append(("Orca" if route.get("transport")=="orca" else "Herdr")+" terminal " + terminal)
    if proof.get("summary"):
        evidence.append(proof["summary"])
    for path,item in list((proof.get("artifacts") or {}).items())[:20]:
        if item.get("sha256"):
            evidence.append(path + " · SHA256 " + item["sha256"])
    stage = {
        "waiting_user":"decision", "blocked":"blocked", "paused":"blocked",
        "error":"blocked", "done":"done", "stopped":"stopped",
    }.get(state,"active")
    summary = job.get("report") if stage == "done" else job.get("note")
    return {
        "duo_stage":stage,
        "duo_job_id":job["id"],
        "duo_question_id":question.get("id") if stage=="decision" else 0,
        "duo_question":question.get("text") if stage=="decision" else "",
        "duo_result": (summary or job.get("note") or job.get("report") or "")[:5000],
        "duo_evidence":"\n".join(evidence)[:6000],
        "duo_revision":bound or False,
    }


def approval_fields(values, approval, previous_receipt=None, previous_approver=False):
    """Project Duo's ledger; retain local attribution only for the same receipt."""
    approval = approval or {}
    revision = approval.get("revision")
    receipt = approval.get("receipt") or False
    if not revision or values.get("duo_revision") != revision:
        return {"duo_approved_revision":False,"duo_approved_by":False,"duo_approval_receipt":False}
    return {"duo_approved_revision":revision,"duo_approval_receipt":receipt,
            "duo_approved_by":previous_approver if receipt and receipt==previous_receipt else False}
