#!/usr/bin/env python3
"""Opt-in blank-project four-step functional acceptance, isolated Docker only."""
import argparse
import json
from pathlib import Path
import random
import shutil
import sys

import live_benchmark as benchmark
from live_benchmark import execution11, research117

GOAL = """從空白實作一個可定時收集、持久記憶、重要事件通知、資料查詢的 Python 標準函式庫工具。
只建立 run.py，不使用網路或外部套件。執行 python run.py input.json SLOT QUERY。
輸入 JSON 陣列，元素恰有 id（唯一字串）、value（整數）。SLOT 是固定排程時段 ID。
每次執行從 input.json 收集資料，第一次見到 SLOT 時儲存快照至 out/state.json。
重複 SLOT 不改變既有狀態，即使輸入內容已改變。
按首次收集順序保持 slots 與各時段完整資料。首次收集及資料內容變化時各產生一筆通知，
只保存於 out/state.json 的 notices 陣列，每筆是 SLOT 字串，不實際傳送 Discord。
以 id 相同且 value 相同視為無變化，不受輸入物件順序影響。
out/state.json 恰有 slots（時段 ID 陣列）、snapshots（時段對應原始資料陣列的物件）、
notices（通知時段 ID 陣列）。每個快照的資料按 id 遞增排序。
每次執行產生 out/report.json，恰有 slot、duplicate（布林）、count（該 slot 快照筆數）、
changed（布林，僅首次收集且內容與上一個時段不同，首次為 true，重複為 false）、
matches（按首次收集順序列出所有快照中 id == QUERY 的資料，
每筆恰有 slot、id、value）。必須從磁碟重新讀取狀態，不能依賴程序記憶體。
用提供的 input.json 執行 python run.py input.json public public 驗收，
留下兩份 JSON，勿改動輸入或硬編碼。獨立測試將以不同時段與資料重啟程式。
這是離線排程與通知契約驗證，不是實際網路爬蟲或 Discord 發文。"""


def prepare(work):
    (work/"input.json").write_text('[{"id":"public","value":5}]',encoding="utf-8")


def oracle(state, slot, rows, query):
    """Independent reference reducer used only after delivery."""
    state=json.loads(json.dumps(state))
    duplicate=slot in state["snapshots"]
    changed=False
    if not duplicate:
        rows=sorted(rows,key=lambda row:row["id"])
        changed=not state["slots"] or rows!=state["snapshots"][state["slots"][-1]]
        state["slots"].append(slot)
        state["snapshots"][slot]=rows
        if changed:
            state["notices"].append(slot)
    report={"slot":slot,"duplicate":duplicate,"count":len(state["snapshots"][slot]),
            "changed":changed,"matches":[{"slot":key,**row} for key in state["slots"]
                     for row in state["snapshots"][key] if row["id"]==query]}
    return state,report


def matches(path,expected):
    if not path.is_file() or path.is_symlink() or path.stat().st_size>100_000:
        return False
    try:
        actual=json.loads(path.read_bytes())
        return json.dumps(actual,sort_keys=True)==json.dumps(expected,sort_keys=True)
    except (ValueError,OSError):
        return False


def cases():
    rng=random.Random(419)
    rows=[{"id":str(i),"value":rng.randrange(-100,100)} for i in range(8)]
    modified=[{**row,"value":row["value"]+9} if row["id"]=="3" else row for row in rows]
    return [("slot-a",rows,"3"),("slot-a",modified,"3"),("slot-b",rows[::-1],"3"),
            ("slot-c",modified,"3"),("slot-d",[],"3")]


def verify(candidate,folder):
    config={"backend":"docker","trusted":False,"gpu":"cpu","image":"python:3.12-slim","timeout":30}
    work=folder/"restart-workspace"
    work.mkdir()
    (work/"out").mkdir()
    shutil.copyfile(candidate,work/"run.py")
    source_hash=research117.path_hash(work/"run.py")
    env=execution11.choose({},None,config,{"family":"python","prefix":"","requirements":[],"modules":[]},work,generated=True)
    state={"slots":[],"snapshots":{},"notices":[]}
    checks=[]
    for index,(slot,rows,query) in enumerate(cases()):
        data=work/"input.json"
        data.write_text(json.dumps(rows),encoding="utf-8")
        input_hash=research117.path_hash(data)
        state,report=oracle(state,slot,rows,query)
        job={}
        result=execution11.run(env,config,work,"","run.py",["input.json",slot,query],
                 folder/f"case-{index}.log",lambda *_:None,lambda:False,spawned=job.update)
        verified=(matches(work/"out/state.json",state) and matches(work/"out/report.json",report)
                  and research117.path_hash(work/"run.py")==source_hash
                  and research117.path_hash(data)==input_hash)
        checks.append({"case":index,"slot":slot,"exit":result["exit"],"matched":result["exit"]==0 and verified,
                       "elapsed_s":result["elapsed_s"],"process":job,"expected":report,
                       "state_sha256":research117.path_hash(work/"out/state.json") if verified else None})
        research117.atomic(folder/"checks.json",checks)
        if not checks[-1]["matched"]:
            break
    return checks


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live",action="store_true")
    p.add_argument("--provider",choices=["o","g"],default="o")
    p.add_argument("--model",required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--timeout",type=int,default=1800)
    args=p.parse_args()
    if not args.live or not 30<=args.timeout<=7200:
        p.error("explicit --live required; this consumes subscription quota")
    report=benchmark.run(args.output,args.provider,args.model,args.timeout,goal=GOAL,
                         prepare=prepare,verify=verify,benchmark_id="blank-four-step-v1")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    sys.exit(0 if report["status"]=="PASS" else 1)
