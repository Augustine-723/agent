#!/usr/bin/env python3
"""Controlled canary. Never calls real providers or installs/enables live units.

Default: transient user-manager service+timer, with measured wake times and
cleanup in finally. --portable: subprocess-only fallback, NOT systemd evidence.
All writable state is in a new private temp directory. stdout identifies it.
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

REPO = Path(__file__).resolve().parents[1]
SCRIPT = Path(__file__).resolve()
sys.path.insert(0, str(REPO / "engine"))

def atomic(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2))
    tmp.replace(path)

def fixture_tick(root):
    # One outer lock covers scenario state, tick, and receipt.
    with (root / ".fixture.lock").open("a") as fd:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        _fixture_tick_locked(root)

def _fixture_tick_locked(root):
    import autonomous_dev_loop as adl
    import quota_scheduler as qs
    from test_quota_scheduler import _make_quota
    if Path.home().resolve() != root.resolve() or os.environ.get("DUO_DISABLE_DISCORD_NOTIFY") != "1":
        raise SystemExit("controlled HOME and notification suppression required")
    p = root / ".duo-research"
    state, backlog, ledger = p/"autodev_state.json", p/"autodev_backlog.json", p/"autodev_quota_ledger.json"
    chronology = p/"chronology.jsonl"
    seen = len(chronology.read_text().splitlines()) if chronology.exists() else 0
    if seen >= 4:
        return  # hard upper bound, even if a manager retries
    st = json.loads(state.read_text())
    bl = json.loads(backlog.read_text())
    # Control the scheduling decision without pretending this measures real quota.
    if seen == 1:
        # New owner objective bypasses an existing cooldown.
        bl["objectives"].append({"id":"owner-fixture","status":"pending","category":"user_task","agent":"agy","prompt":"Controlled owner task"})
        atomic(backlog, bl)
    elif seen == 2:
        st["paused"] = True
        atomic(state, st)
    elif seen == 3:
        st["paused"] = False
        atomic(state, st)
        # Force the controlled cooldown to expire, explicitly recorded below.
        ld=json.loads(ledger.read_text())
        ld["last_decision"]["next_tick_at"]=time.time()-1
        atomic(ledger,ld)
    run, reason = qs.should_run_now(ledger, bl["objectives"], paused=st["paused"])
    calls=[]
    def fake_runner(agent, prompt, repo_root, timeout_s):
        calls.append(agent)
        return 0, "CONTROLLED fixture output, not real completion", ""
    start=time.time()
    if run:
        r=adl.tick(repo_root=root, state_path=state, backlog_path=backlog, lock_path=p/"autodev.lock",
                   receipts_dir=p/"receipts", memory_db_path=p/"memory.sqlite", quota_ledger_path=ledger,
                   check_git=False, enable_replan=False, available_providers=["agy","codex"],
                   owner_active=seen==1, quota_provider=lambda: _make_quota(now_s=time.time()),
                   agent_runner=fake_runner, cli_leases_dir=p/"cli-leases", notify_fn=lambda *a: None)
    else:
        r={"status":"skipped_wake","llm_invoked":False}
    ev={"seq":seen,"started_at":start,"finished_at":time.time(),"wake_reason":reason,
        "forced_cooldown_expiry":seen==3,"status":r["status"],"controlled_calls":calls}
    with chronology.open("a") as f:
        f.write(json.dumps(ev)+"\n")

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--portable",action="store_true")
    ap.add_argument("--interval",type=int,default=3,help="systemd one-shot wake spacing, 1..900 seconds")
    ap.add_argument("--fixture-tick",type=Path,help=argparse.SUPPRESS)
    args=ap.parse_args()
    if args.fixture_tick:
        fixture_tick(args.fixture_tick)
        return
    if not 1 <= args.interval <= 900:
        ap.error("interval must be 1..900 seconds")
    root=Path(tempfile.mkdtemp(prefix="duo-autodev-controlled-"))
    p=root/".duo-research"; p.mkdir(mode=0o700)
    atomic(p/"autodev_state.json",{"paused":False,"sessions":[],"replans":[]})
    # Import approved definitions without pretending synthetic output evaluates real tasks.
    seed=json.loads((REPO/"deploy/approved_research_backlog_seed.json").read_text())
    atomic(p/"approved_backlog.json",seed)
    atomic(p/"autodev_backlog.json",{"objectives":[
        {"id":"rel-fixture","status":"pending","category":"reliability","agent":"agy","prompt":"Controlled reliability fixture"},
        {"id":"res-fixture","status":"pending","category":"research","agent":"agy","prompt":"Controlled research fixture"}]})
    env={**os.environ,"HOME":str(root),"DUO_AUTODEV_STATE_DIR":str(p),"DUO_AUTODEV_ROOT":str(root),
         "DUO_DISABLE_DISCORD_NOTIFY":"1","PYTHONDONTWRITEBYTECODE":"1"}
    cmd=[sys.executable,str(SCRIPT),"--fixture-tick",str(root)]
    unit="duo-controlled-canary-"+uuid.uuid4().hex[:10]
    chron=p/"chronology.jsonl"
    print("Controlled artifacts:",root,flush=True)
    cleanup=[]
    if args.portable:
        for i in range(4):
            subprocess.run(cmd,env=env,check=True,timeout=10)
            if i<3: time.sleep(1.0)
    else:
        # Real user-manager timer, not a unit-file syntax check. Never install or enable.
        proc=subprocess.run(["systemctl","--user","show-environment"],capture_output=True,text=True)
        if proc.returncode:
            atomic(p/"result.json",{"systemd_verified":False,"blocker":"user_manager_unavailable"})
            raise SystemExit("SYSTEMD BLOCKED: "+proc.stderr.strip())
        names=[]
        try:
            # Four finite one-shot timers, not a recurring timer that survives a dead controller.
            for i in range(4):
                name=f"{unit}-{i}"
                names.append(name)
                subprocess.run(["systemd-run","--user","--unit="+name,
                     "--on-active="+str(1+i*args.interval)+"s",
                     "--timer-property=AccuracySec=100ms","--timer-property=RemainAfterElapse=no",
                     "--property=Type=oneshot","--property=TimeoutStartSec=10s",
                     "--property=KillMode=control-group",
                     *["--setenv="+k+"="+env[k] for k in ("HOME","DUO_AUTODEV_STATE_DIR","DUO_AUTODEV_ROOT","DUO_DISABLE_DISCORD_NOTIFY","PYTHONDONTWRITEBYTECODE")],
                     *cmd],check=True,timeout=10)
            deadline=time.monotonic()+30+3*args.interval
            while time.monotonic()<deadline:
                if chron.exists() and len(chron.read_text().splitlines())>=4: break
                time.sleep(.2)
        finally:
            for name in names:
                for suffix in (".timer",".service"):
                    u=name+suffix
                    # A finished transient one-shot may have been garbage-collected.
                    subprocess.run(["systemctl","--user","stop",u],capture_output=True,text=True,timeout=10)
                    r=subprocess.run(["systemctl","--user","is-active",u],capture_output=True,text=True,timeout=10)
                    inactive=r.stdout.strip() in ("inactive","failed","unknown") and r.returncode!=0
                    cleanup.append({"unit":u,"inactive":inactive,"state":r.stdout.strip()})
    evs=[json.loads(line) for line in chron.read_text().splitlines()]
    checks=[len(evs)==4,evs[0]["status"]=="completed",evs[1]["wake_reason"]=="tier1_user_task_immediate",
            evs[2]["status"]=="skipped_wake" and not evs[2]["controlled_calls"],evs[3]["status"]=="completed",
            all(evs[i]["finished_at"]<=evs[i+1]["started_at"] for i in range(len(evs)-1))]
    result={"mode":"portable_subprocess" if args.portable else "transient_systemd_user",
            "systemd_verified":not args.portable and all(checks) and all(c["inactive"] for c in cleanup),
            "all_checks_passed":all(checks),"controlled_model_calls":sum(len(e["controlled_calls"]) for e in evs),
            "external_model_calls":0,"wake_intervals_s":[round(evs[i+1]["started_at"]-evs[i]["started_at"],3) for i in range(len(evs)-1)],
            "cleanup":cleanup,"events":evs,"approved_seed_count":len(seed["objectives"])}
    atomic(p/"result.json",result)
    print(json.dumps(result,indent=2))
    if not all(checks) or (not args.portable and not result["systemd_verified"]):
        raise SystemExit(1)
if __name__=="__main__":
    main()
