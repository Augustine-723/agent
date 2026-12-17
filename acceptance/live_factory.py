#!/usr/bin/env python3
"""No-model real Docker tool factory acceptance; isolates registry and state."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'engine'))
import factory14
import research117
import tools14


def run(folder):
    folder=Path(folder).resolve()
    folder.mkdir(parents=True,exist_ok=False)
    report={'status':'BLOCKED','model_calls':0}
    try:
        root=folder/'state'
        fixture=Path(__file__).with_name('factory.example.json')
        review=factory14.review(root,fixture)
        report['review']=review
        if not review['passed']:
            report['status']='FAIL'
            return report
        tools14.approve_factory(root,'benchmark',fixture,review['sha256'])
        work=folder/'task'/'workspace'
        attempt=work.parent/'attempt-1'
        work.mkdir(parents=True)
        attempt.mkdir()
        # Independent new input, not in candidate package's fixtures.
        raw=[{'id':'a','value':99},{'id':'a','value':-12},{'id':'b','value':8},{'id':'c','value':2}]
        (work/'data.json').write_text(json.dumps(raw))
        argv=['tool','factory.latest-value','data.json','out/result.json']
        spec={'commands':[argv],'tool_bindings':tools14.resolve_commands(root,'benchmark',[argv]),
              'expected_artifacts':['out/result.json'],'acceptance_criteria':{}}
        research117.atomic(attempt/'request.json',{'spec':spec,'cfg':{'timeout':30},'originals':{},
            'inputs':{},'tool_root':str(root),'tool_topic':'benchmark'})
        research117.supervise(attempt)
        live=research117.read_json(attempt/'live.json',{})
        report['execution']=live
        output=research117.read_json(work/'out/result.json')
        report['independent_matched']=output=={'unique':3,'total':-2}
        if live.get('status')=='ACCEPTED':
            report['status']='PASS' if report['independent_matched'] else 'FAIL'
        elif live.get('status')=='FAILED':
            report['status']='FAIL'
        return report
    except (OSError,ValueError,TimeoutError,KeyError) as error:
        report['reason']=str(error)
        return report
    finally:
        research117.atomic(folder/'report.json',report)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--output',required=True)
    args=parser.parse_args()
    if not args.live:parser.error('明確指定 --live 才會啟動真實 Docker')
    report=run(args.output)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    sys.exit(0 if report['status']=='PASS' else 1)
