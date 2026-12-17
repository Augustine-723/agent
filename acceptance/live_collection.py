#!/usr/bin/env python3
"""Run two real scheduled collections in isolated state; no model consumption."""
import argparse
import json
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'engine'))
import Duo
import agent9
import research117
import studio
import tools14
import workspace11


def run(output,recipe_path,sha256):
    output=Path(output).resolve()
    output.mkdir(parents=True,exist_ok=False)
    studio.ROOT=output/'state'
    report={'status':'BLOCKED','model_calls':0,'slots':[]}
    try:
        Duo.initialize_runtime()
        work=output/'blank'
        work.mkdir()
        workspace11.configure('collection',{'path':str(work)})
        recipe=tools14.approve(studio.ROOT,'collection',recipe_path,sha256)
        for slot in ('first','second'):
            args={'action':'collect14','topic':'collection','tool':recipe['id'],'slot':slot}
            job=agent9.api(args)
            if agent9.api(args)['id']!=job['id']:
                raise ValueError('同一時段未去重')
            deadline=time.monotonic()+180
            while time.monotonic()<deadline:
                agent9.tick(job['id'])
                state=agent9.api({'action':'get','id':job['id']})
                if state['state'] in ('done','blocked','error','paused','stopped'):
                    break
                time.sleep(.5)
            with studio.db() as c:
                owner=agent9.get(c,job['id'])
                task=research117.get(c,owner['task117'])
            report['model_calls']+=state['calls']
            result=owner.get('collection_result')
            report['slots'].append({'id':job['id'],'state':state['state'],'note':state.get('note'),
                                    'task':task['id'],'validation':task.get('validation'),'result':result})
            if state['state']!='done' or not result or not (task.get('validation') or {}).get('valid'):
                return report
        first,second=[item['result'] for item in report['slots']]
        checks=report['checks']={'distinct_slots':first['task']!=second['task'],
                'linked':second['previous_task']==first['task'],
                'change_detection':second['changed']==(first['records_sha256']!=second['records_sha256']),
                'zero_model_calls':report['model_calls']==0}
        report['status']='PASS' if all(checks.values()) else 'FAIL'
        return report
    except (OSError,ValueError,KeyError) as exc:
        report['note']=str(exc)[:1000]
        return report
    finally:
        research117.atomic(output/'report.json',report)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--live',action='store_true')
    p.add_argument('--recipe',type=Path,required=True)
    p.add_argument('--sha256',required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    if not args.live:
        p.error('explicit --live required for two requests to the approved URL')
    result=run(args.output,args.recipe,args.sha256)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    sys.exit(0 if result['status']=='PASS' else 1)
