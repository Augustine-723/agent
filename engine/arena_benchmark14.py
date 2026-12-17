"""Explicit same-prompt, deterministic benchmark. No automatic model calls.
Tests are task fixtures, not a general intelligence or code quality ranking.
"""
import argparse
import json
from pathlib import Path
import re
import time

import accounts
import studio
import subprocess

CASES=(
    {"id":"data-dedup","prompt":"Given rows A:2, A:2 (duplicate), B:5, C:0, return JSON only with unique (number of distinct keys) and total (sum after deduplication).",
     "expected":{"unique":3,"total":7}},
    {"id":"plan-minimal","prompt":"A Python project has parser.py and tests/test_parser.py. Existing test suite uses unittest. Fix a parser bug, no new dependencies or unrelated edits. Return JSON only with target_files (two exact paths sorted), verify_commands (one argv for python -m unittest discover -s tests), new_dependencies (empty list).",
     "expected":{"target_files":["parser.py","tests/test_parser.py"],"verify_commands":[["python","-m","unittest","discover","-s","tests"]],"new_dependencies":[]}},
    {"id":"paired-evidence","prompt":"On paired seeds, baseline successes [true,false,true,false], candidate [true,true,false,true]. Return JSON only with baseline_success, candidate_success, candidate_only, baseline_only, all integers. Do not claim significance.",
     "expected":{"baseline_success":2,"candidate_success":3,"candidate_only":2,"baseline_only":1}},
)


def equal(a,b):
    if type(a)!=type(b):return False
    if isinstance(b,list):return len(a)==len(b) and all(equal(x,y) for x,y in zip(a,b))
    if isinstance(b,dict):return a.keys()==b.keys() and all(equal(a[k],v) for k,v in b.items())
    return a==b


def grade(case, answer):
    try:
        value=json.loads(answer)
    except (TypeError,ValueError):
        return {"format":False,"matches":0,"total":len(case["expected"]),"extra_fields":None}
    if not isinstance(value,dict):
        return {"format":False,"matches":0,"total":len(case["expected"]),"extra_fields":None}
    expected=case["expected"]
    return {"format":True,"matches":sum(k in value and equal(value[k],v) for k,v in expected.items()),
            "total":len(expected),"extra_fields":len(value.keys()-expected.keys())}


def parse_candidate(value):
    parts=value.split(":")
    if len(parts) not in (2,3) or parts[0] not in ("o","g","c","f") or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}",parts[1]):
        raise ValueError("candidate format provider:model[:effort]")
    p,m=parts[:2]
    effort=parts[2] if len(parts)==3 else None
    if effort and (p!="o" or effort not in ("low","medium","high","xhigh")):
        raise ValueError("invalid candidate effort")
    return p,m,effort


def run(candidates, output):
    candidates=[parse_candidate(c) for c in candidates]
    if not 2<=len(candidates)<=4 or len(set(candidates))!=len(candidates):
        raise ValueError("choose 2–4 distinct candidates")
    if any(p=="o" for p,_,_ in candidates) and studio.paused():
        raise ValueError("Codex is manually disabled")
    path=Path(output)
    # New JSONL only, preserve every case even if the CLI fails. No overwrite.
    with path.open("x",encoding="utf-8") as stream:
        exhausted=set()
        for case in CASES:
            for p,m,effort in candidates:
                start=time.monotonic()
                row=dict(case=case["id"],provider=p,model=m,effort=effort)
                if p in exhausted:
                    row.update(status="quota-skipped",grade=None,elapsed_s=0)
                    stream.write(json.dumps(row,ensure_ascii=False)+"\n");stream.flush()
                    continue
                try:
                    answer=accounts.invoke_fable(m,case["prompt"]) if p=="f" else accounts.invoke(p,m,case["prompt"],effort=effort)
                    row.update(status="completed",grade=grade(case,answer),answer=answer[:4000])
                except accounts.Exhausted:
                    exhausted.add(p)
                    row.update(status="quota",grade=None)
                except (ValueError,OSError,TimeoutError,subprocess.SubprocessError):
                    row.update(status="unavailable",grade=None)
                row["elapsed_s"]=round(time.monotonic()-start,3)
                stream.write(json.dumps(row,ensure_ascii=False)+"\n")
                stream.flush()
    return str(path)


if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--candidate",action="append",required=True)
    p.add_argument("--output",required=True);p.add_argument("--run",action="store_true")
    a=p.parse_args()
    if not a.run:p.error("No calls made. Explicit --run required; consumes subscription quota.")
    print(run(a.candidate,a.output))
