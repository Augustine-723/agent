"""Evidence-backed role-specific model observations. No extra model calls."""
import os
import re
import time

MIN_MATCHED_RUNS=5
PROVIDERS=("o","g","c","f")
STAGES=("context","plan","deep_plan","implement","review")
RISK_PROFILES=("standard","durable")


def risk_cohort(task_type, profile="standard"):
    # Keep old evidence readable; the suffix separates new durable tasks.
    if profile not in RISK_PROFILES:
        raise ValueError("invalid Arena risk profile")
    return task_type if profile=="standard" else task_type+"@durable"


def enabled():
    return os.environ.get("DUO_ARENA_ROUTING")=="1"


def init(c):
    c.execute("""CREATE TABLE IF NOT EXISTS arena14 (
        id TEXT PRIMARY KEY, topic TEXT NOT NULL, provider TEXT NOT NULL,
        model TEXT NOT NULL, effort TEXT NOT NULL, stage TEXT NOT NULL,
        kind TEXT NOT NULL, outcome TEXT NOT NULL, task_type TEXT NOT NULL,
        evidence TEXT NOT NULL, at REAL NOT NULL)""")
    c.execute("CREATE INDEX IF NOT EXISTS arena14_topic_stage ON arena14(topic,stage,kind)")


def identity(route):
    if not isinstance(route,dict) or route.get("provider") not in PROVIDERS or route.get("stage") not in STAGES:
        return None
    model=route.get("model") or ""
    effort=route.get("effort") or ""
    # Default aliases can change silently: observe but never rank an unspecified model.
    if not isinstance(model,str) or (model and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}",model)):
        return None
    if effort not in ("","low","medium","high","xhigh"):
        return None
    return route["provider"],model,effort,route["stage"]


def observation(c, ident, topic, route, kind, outcome, task_type="", evidence=""):
    keys=identity(route)
    if not keys or not topic or not ident:
        return False
    allowed={"response":{"valid","invalid","unavailable","quota"},"execution":{"accepted","failed"}}
    if kind not in allowed or outcome not in allowed[kind]:
        raise ValueError("invalid Arena observation")
    init(c)
    return bool(c.execute("INSERT OR IGNORE INTO arena14 VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         (ident,topic,*keys,kind,outcome,task_type,evidence,time.time())).rowcount)


def response(c, record, outcome):
    assistant=record.get("assistant118") or {}
    route=assistant.get("model_route")
    # Only a real invocation tracked by the existing counter, not read/plan calls
    # that were skipped due to queue slots, or user/fixture assertions.
    if not record.get("calls") or not identity(route):
        return False
    return observation(c,f"response:{record['id']}:{record['calls']}",record.get("topic"),
                       route,"response",outcome,evidence=record["id"])


def execution(c, task, live):
    route=task.get("arena_route")
    keys=identity(route)
    if not keys or keys[-1]!="implement" or task.get("status") not in ("ACCEPTED","FAILED"):
        return False
    steps=live.get("steps") or []
    # BLOCKED, missing logs, simulator startup failures with no actual exit:
    # no quality score. No score for drafts or delivery revalidation.
    if (task.get("arena_revalidation") or
        not steps or not any(type(step.get("exit")) is int for step in steps)):
        return False
    proof=task.get("validation") or {}
    if task["status"]=="ACCEPTED" and (proof.get("valid") is not True or any(step.get("exit")!=0 for step in steps)):
        return False
    if task["status"]=="FAILED" and proof.get("valid") is not False:
        # Supervisor exits early on a real nonzero program exit before artifact
        # validation. Exclude Docker startup/command-not-found and signals.
        if not any(type(s.get("exit")) is int and 1<=s["exit"]<=124 for s in steps):
            return False
    return observation(c,"execution:"+task["id"],task["topic"],route,"execution",
                       "accepted" if task["status"]=="ACCEPTED" else "failed",
                       risk_cohort(task["spec"]["task_type"],task.get("arena_risk","standard")),task["id"])


def report(c,topic):
    init(c)
    rows=c.execute("""SELECT provider,model,effort,stage,kind,outcome,task_type,count(*)
                      FROM arena14 WHERE topic=? GROUP BY provider,model,effort,stage,kind,outcome,task_type
                      ORDER BY stage,provider,model,effort,kind,outcome,task_type""",(topic,))
    groups={}
    for p,m,e,s,k,o,t,n in rows:
        key=(p,m,e,s)
        item=groups.setdefault(key,dict(provider=p,model=m or None,effort=e or None,stage=s,
                                         responses={},execution={},task_types={},risk_task_types={}))
        bucket=item["responses"] if k=="response" else item["execution"]
        bucket[o]=bucket.get(o,0)+n
        if k=="execution":
            task_type, _, suffix=t.partition("@")
            profile=suffix or "standard"
            item["risk_task_types"].setdefault(profile,{}).setdefault(task_type,{})[o]=n
            if profile=="standard":
                item["task_types"].setdefault(task_type,{})[o]=n
    for item in groups.values():
        runs=item["execution"]
        n=sum(runs.values())
        item["evidence_count"]=n
        item["acceptance_rate"]=round(runs.get("accepted",0)/n,4) if n else None
        item["format_count"]=sum(item["responses"].get(k,0) for k in ("valid","invalid"))
        item["format_rate"]=(round(item["responses"].get("valid",0)/item["format_count"],4)
                             if item["format_count"] else None)
    return list(groups.values())


def rank(c, topic, stage, routes, *, task_type=None, risk_profile="standard"):
    """Only reorder when every candidate has enough same-topic, same-type evidence.
    Production outcomes are observational, not randomized Arena results.
    """
    if stage!="implement" or not task_type or len(routes)<2:
        return routes
    reports={(i["provider"],i["model"],i["effort"],i["stage"]):i for i in report(c,topic)}
    scores=[]
    for r in routes:
        keys=identity(r)
        if not keys or not keys[1]:
            return routes
        item=reports.get((keys[0],keys[1],keys[2] or None,keys[3]))
        runs=(item or {}).get("risk_task_types",{}).get(risk_profile,{}).get(task_type,{})
        n=sum(runs.values())
        if n<MIN_MATCHED_RUNS:
            return routes
        # Conservative smoothed estimate. No ranking based on self-reported
        # quality, token proxies, or format-valid drafts alone.
        scores.append((runs.get("accepted",0)+1)/(n+2))
    return [r for _,r in sorted(zip(scores,routes),key=lambda pair:pair[0],reverse=True)]


def snapshot_status(snapshot,provider):
    import routing
    if provider=="f":
        return None # Independent Claude Code allowance not supplied by agy.
    rows=list(routing.matching_rows(snapshot,provider))
    # A past reset does not verify replenishment, nor prove current exhaustion.
    now=time.time()*1000
    if any(routing.exhausted(row) and type(row.get("reset")) in (int,float)
           and row["reset"]<=now for row in rows):
        return None
    return routing.available(snapshot,provider)
