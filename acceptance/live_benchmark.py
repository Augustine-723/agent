#!/usr/bin/env python3
"""Opt-in real-model/real-Docker benchmark. Never touches production Duo state."""
import argparse
import json
import os
from pathlib import Path
import random
import shutil
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'engine'))
import Duo
import agent9
import execution11
import research117
import studio
import workspace11

GOAL="""從空白開發一個可重用的 Python 3 資料摘要工具 run.py，只用標準函式庫。
執行 python run.py input.json out/result.json。
input.json 是由含 id 字串與 value 整數的物件組成的陣列。
同一 id 最後出現的 value 覆蓋之前值。寫出 JSON 物件，
恰好包含 count（原始筆數）、unique（不同 id 數）、total（各 ID 最新 value 加總）。
先用已提供的 input.json 實際執行驗收，保留 out/result.json。
只實作 run.py，正式驗收另用未公開測資；勿修改輸入或硬編碼結果。
不需網路、模型權重或詢問。"""


def expected(records):
    latest={}
    for item in records:
        latest[item['id']]=item['value']
    return {'count':len(records),'unique':len(latest),'total':sum(latest.values())}


def score(path,records):
    if not path.is_file() or path.is_symlink() or path.stat().st_size>100_000:
        return False
    try:
        actual=json.loads(path.read_bytes())
    except (ValueError,OSError):
        return False
    return (isinstance(actual,dict) and set(actual)=={'count','unique','total'}
            and all(type(value) is int for value in actual.values()) and actual==expected(records))


def hidden_cases():
    # Deterministic and held outside the model workspace until after candidate delivery.
    rng=random.Random(8331)
    return [[],[{'id':'a','value':9},{'id':'a','value':-4},{'id':'b','value':2}],
            [{'id':str(rng.randrange(13)),'value':rng.randrange(-500,500)} for _ in range(103)]]


def independent(candidate,folder):
    config={'backend':'docker','trusted':False,'gpu':'cpu','image':'python:3.12-slim','timeout':30}
    checks=[]
    for i,records in enumerate(hidden_cases()):
        case=folder/f'case-{i}'
        case.mkdir()
        (case/'out').mkdir()
        shutil.copyfile(candidate,case/'run.py')
        (case/'input.json').write_text(json.dumps(records))
        src_hash=research117.path_hash(case/'run.py')
        input_hash=research117.path_hash(case/'input.json')
        log=folder/f'case-{i}.log'
        env=execution11.choose({},None,config,{'family':'python','prefix':'','requirements':[],'modules':[]},case,generated=True)
        result=execution11.run(env,config,case,'','run.py',['input.json','out/result.json'],log,
                               lambda *_:None,lambda:False)
        checks.append({'case':i,'exit':result['exit'],'matched':result['exit']==0
                       and score(case/'out/result.json',records)
                       and research117.path_hash(case/'run.py')==src_hash
                       and research117.path_hash(case/'input.json')==input_hash,
                       'expected':expected(records),'elapsed_s':result['elapsed_s']})
    return checks


def run(output,provider,model,timeout, *, goal=GOAL, prepare=None, verify=independent,
        benchmark_id="blank-project-independent-v1", candidate_name="run.py", required_commands=None):
    output=Path(output).resolve()
    output.mkdir(parents=True,exist_ok=False)
    report={'status':'BLOCKED','provider':provider,'model':model,'model_calls':0,
            'benchmark':benchmark_id,'started':time.time()}
    # State and workspace are isolated from the production server.
    try:
        studio.configure_development(output/'state',18749)
        if os.environ.get('DUO_NATIVE_EDIT')=='1' or os.environ.get('DUO_RUNTIME','local')!='local':
            raise ValueError('基準測試採 local runtime；請另測 Herdr/Orca，避免混合比較')
        execution11.local_docker()
        Duo.initialize_runtime()
        work=output/'blank'
        work.mkdir()
        if prepare:
            prepare(work)
        else:
            (work/'input.json').write_text(json.dumps([{'id':'public','value':5},{'id':'public','value':3}]))
        workspace11.configure('benchmark',{'path':str(work),'backend':'docker','gpu':'cpu',
                                          'image':'python:3.12-slim','model_scope':provider})
        options={'om':model} if provider=='o' else {'gm':model}
        job=agent9.api({'action':'new','topic':'benchmark','goal':goal,'managed':True,'adaptive':True,
                       'workflow':'duo-agent','prefer':provider,**options})
        key=job['id']
        report.update(job=key,status='RUNNING',job_state=job['state'],note='已建立隔離工作，等待模型規劃。')
        research117.atomic(output/'report.json',report)
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            agent9.tick(key)
            state=agent9.api({'action':'get','id':key})
            report.update(model_calls=state['calls'],job_state=state['state'],note=state.get('note'),
                          block_code=state.get('blockCode'))
            route=(state.get('assistant') or {}).get('model_route') or {}
            report['model_request']={name:route[name] for name in
                ('provider','model','effort','stage','prompt_bytes','status','elapsed_s') if name in route}
            research117.atomic(output/'report.json',report)
            if state['state'] in ('done','blocked','error','waiting_user','paused','stopped'):
                break
            time.sleep(.5)
        if report['job_state']!='done':
            report['status']='BLOCKED'
            report['note']=report.get('note') or '模型任務未完成或已達基準時間；保留隔離資料夾。'
            return report
        with studio.db() as c:
            owner=agent9.get(c,key)
            task=research117.get(c,owner.get('task117'))
        if not task or task['status']!='ACCEPTED' or not task['validation']['valid']:
            report['status']='FAIL'
            report['note']='未取得已驗證候選程式'
            return report
        if required_commands is not None and task['spec']['commands']!=required_commands:
            report.update(status='FAIL',note='候選沒有遵守指定的驗收指令')
            return report
        candidate=research117.task_dir(studio.ROOT,task['id'])/'workspace'/candidate_name
        if (not candidate.is_file() or candidate.is_symlink() or
            task['revision']['candidate_files'].get(candidate_name)!=research117.path_hash(candidate)):
            report['status']='FAIL'
            report['note']='候選 '+candidate_name+' 不存在或指紋不符'
            return report
        report['candidate_sha256']=research117.path_hash(candidate)
        report['task']=task['id']
        independent_dir=output/'independent'
        independent_dir.mkdir()
        report['independent']=verify(candidate,independent_dir)
        unchanged=research117.path_hash(candidate)==report['candidate_sha256']
        report['candidate_unchanged']=unchanged
        report['status']='PASS' if unchanged and report['independent'] and all(item['matched'] for item in report['independent']) else 'FAIL'
        return report
    except (OSError,ValueError,KeyError,execution11.Blocked,TimeoutError) as exc:
        report['status']='BLOCKED'
        report['note']=str(exc)[:1000]
        return report
    finally:
        if report['status']=='RUNNING':
            report.update(status='BLOCKED',note='驗收尚未完成；請核對終端與任務紀錄。')
        report['elapsed_s']=round(time.time()-report['started'],3)
        research117.atomic(output/'report.json',report)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--live',action='store_true',help='explicitly allow subscription CLI usage')
    p.add_argument('--provider',choices=['o','g'],default='o')
    p.add_argument('--model',required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--timeout',type=int,default=1800)
    args=p.parse_args()
    if not args.live or not 30<=args.timeout<=7200:
        p.error('explicit --live and timeout 30..7200 required')
    result=run(args.output,args.provider,args.model,args.timeout)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    sys.exit(0 if result['status']=='PASS' else 1)
