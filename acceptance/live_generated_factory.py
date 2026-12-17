#!/usr/bin/env python3
"""Live model-generated tool: independent Docker checks, scoped approval, revoke.

Explicit --live authorizes model calls and *test-only* approval in an isolated
registry. No installed tools, production state, credentials or network access
are provided to generated code.
"""
import argparse
import json
from pathlib import Path
import random
import sys

import live_benchmark as benchmark
from live_benchmark import research117
import factory14
import tools14

TOPIC = "factory-acceptance"
TOOL = "factory.latest-value"
COMMAND = ["tool", "factory.validate", "factory.json", "out/factory.json"]
GOAL = """從空白建立一個可重用的 Duo Tool Factory 候選 factory.json，且只建立此檔案。
ID 固定 factory.latest-value。規格有 id、description、program、cases 四個欄位。
program 是 Python 標準函式庫程式，讀取 argv[1] 的 JSON 陣列。
每筆資料有 id 字串及 value 整數，同一 id 最後一筆覆蓋之前值。
stdout 僅輸出含 unique（不同 id 數）及 total（各 id 最新 value 加總）的 JSON 物件。
cases 填入 2 至 6 組不同測資，每組有 input 與 expected。
必須使用且只使用驗收指令 ["tool","factory.validate","factory.json","out/factory.json"]，
產出 out/factory.json，這只代表規格及語法檢查。
勿使用網路、外部套件、安裝、核准工具或直接執行候選。獨立驗收會另外執行 Docker。
勿詢問或硬編碼輸出。"""


def samples():
    rng = random.Random(1419)
    return [[], [{"id":"a","value":99},{"id":"a","value":-12},{"id":"b","value":8}],
            [{"id":str(rng.randrange(17)),"value":rng.randrange(-1000,1001)} for _ in range(101)]]


def oracle(rows):
    latest = {}
    for row in rows:
        latest[row["id"]] = row["value"]
    return {"unique":len(latest),"total":sum(latest.values())}


def denied(callback):
    try:
        callback()
    except ValueError:
        return True
    return False


def verify(candidate, folder):
    # Not the agent's registry: even a successful test cannot publish to its
    # regular project. Approval here is only for the disposable test topic.
    root = folder / "test-registry"
    checks = []
    def add(name, matched, **details):
        checks.append(dict(case=name, matched=bool(matched), **details))
        research117.atomic(folder/"tool-checks.json", checks)
        return matched

    spec = factory14.read(candidate)
    if not add("tool-id", spec["id"] == TOOL):
        return checks
    review = factory14.review(root, candidate)
    if not add("candidate-fixtures", review["passed"], receipt=review):
        return checks
    config = factory14.reviewed(root, spec, review["sha256"])
    # Independent inputs are not part of the model workspace or its fixtures.
    for index, rows in enumerate(samples()):
        proc, result = factory14.execute(config, tools14.encode(rows).encode(), folder/f"hidden-{index}")
        if not add(f"hidden-{index}", proc["exit"]==0 and tools14.encode(result)==tools14.encode(oracle(rows)),
                   process=proc, expected=oracle(rows), actual=result):
            return checks
    argv = ["tool", TOOL, "data.json", "out/result.json"]
    resolve = lambda topic:tools14.resolve_commands(root,topic,[argv])
    if not add("before-approval-denied", denied(lambda:resolve(TOPIC))):
        return checks
    tools14.approve_factory(root,TOPIC,candidate,review["sha256"])
    try:
        bound = resolve(TOPIC)
        if not add("approved-exact-version", bound[TOOL]==config):
            return checks
        if not add("other-topic-denied", denied(lambda:resolve("other-topic"))):
            return checks
        work = folder/"task"/"workspace"
        work.mkdir(parents=True)
        rows = samples()[-1][::-1]
        (work/"data.json").write_text(json.dumps(rows),encoding="utf-8")
        task = dict(commands=[argv],tool_bindings=bound,expected_artifacts=["out/result.json"],
                    acceptance_criteria={})
        def supervise(number):
            attempt=work.parent/f"attempt-{number}"
            attempt.mkdir()
            research117.atomic(attempt/"request.json",dict(spec=task,cfg={"timeout":30},
                originals={},inputs={},tool_root=str(root),tool_topic=TOPIC))
            research117.supervise(attempt)
            return research117.read_json(attempt/"live.json",{})
        live = supervise(1)
        proof = live.get("validation") or {}
        result = research117.read_json(work/"out/result.json")
        if not add("supervised-use",live.get("status")=="ACCEPTED" and proof.get("valid") is True
                   and proof.get("checks",{}).get("tool_receipts") is True
                   and tools14.encode(result)==tools14.encode(oracle(rows)), execution=live):
            return checks
    finally:
        tools14.revoke(root,TOPIC,TOOL,review["sha256"])
    if not add("revoked-denied",denied(lambda:resolve(TOPIC))):
        return checks
    # A queued task retains the old binding. Recheck at execution, not only
    # catalog lookup; revoked code must not launch another process.
    live=supervise(2)
    add("queued-revoked-blocked",live.get("status")=="BLOCKED" and not live.get("steps")
        and not (work.parent/"attempt-2"/"step-1.factory-work").exists(),execution=live)
    return checks


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live",action="store_true")
    p.add_argument("--provider",choices=["o","g"],default="o")
    p.add_argument("--model",required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--timeout",type=int,default=900)
    a=p.parse_args()
    if not a.live or not 30<=a.timeout<=7200:
        p.error("explicit --live required: subscription calls and isolated test-only approval")
    report=benchmark.run(a.output,a.provider,a.model,a.timeout,goal=GOAL,
                         prepare=lambda _:None,verify=verify,benchmark_id="generated-factory-v1",
                         candidate_name="factory.json",required_commands=[COMMAND])
    print(json.dumps(report,ensure_ascii=False,indent=2))
    sys.exit(0 if report["status"]=="PASS" else 1)
