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
    bound = (task.get("status")=="ACCEPTED" and proof.get("valid") is True
             and task.get("revision")==revision and revision.get("sha256"))
    evidence = []
    if task.get("id"):
        evidence.append("Duo 驗收任務 " + task["id"])
    if revision.get("sha256"):
        evidence.append("版本 SHA256 " + revision["sha256"])
    route=(job.get("assistant") or {}).get("model_route") or {}
    terminal=route.get("terminal") or task.get("terminal")
    if terminal:
        evidence.append("Herdr terminal " + terminal)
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
