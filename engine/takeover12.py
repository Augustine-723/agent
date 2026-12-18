"""Durable Intersection enrollment, course verification and first research experiment."""

import progress115
import project116
import argparse
import csv
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import evidence12
import execution11 as execution
import research11
import studio
import workspace11 as ws

TOPIC='intersection-drqn-r2d2'
TITLE='Intersection DRQN + R2D2'
GOAL='提升 DRQN + R2D2 的無碰撞左轉成功率。保留助教的 test_model.py、正式 Agent 介面及原本四幀影像觀測。'
import os
PROJECT=os.environ.get('DUO_INTERSECTION_PROJECT', str(Path.home()/'cloud_computing'/'final_CC'))
PYTHON=os.environ.get('DUO_INTERSECTION_PYTHON', str(Path.home()/'anaconda3'/'envs'/'final_cc'/'bin'/'python'))
EXPECTED={'episodes':30,'crashes':9,'average_reward':35.755,'best_reward':50.0,'worst_reward':14.420,'average_steps':37.3}
COURSE_FILES=('test_model.py','submission/agent.py','submission/models/best_model.keras')


def init():
    with studio.db() as c:
        c.execute('create table if not exists takeover12 (topic text primary key, record text not null)')


def current():
    with studio.db() as c:
        item=c.execute('select record from takeover12 where topic=?',(TOPIC,)).fetchone()
    return json.loads(item[0]) if item else None


def enroll(project=PROJECT,python=PYTHON,*,allow_cpu=False,retry=False,diagnostic_episodes=48):
    import agent9
    with studio.lock:
        existing=current()
        if existing:
            record=agent9.api({'action':'get','id':existing['job']})
            if retry and not (record.get('quotaPause') or record.get('projectPause')) and record['state'] in ('blocked','paused','error'):
                agent9.api({'action':'continue','id':existing['job'],'managed':True})
            return current()
        ws.configure(TOPIC,{'path':str(project),'python':str(python),'backend':'native',
                            'gpu':'auto','trusted':True,'action':'research','timeout':14400})
        record=agent9.start({'topic':TOPIC,'mode':'agent','profile':'standard','managed':True,'goal':GOAL,
                             'prefer':'o','gm':'gemini-4-neon-high'})
        record.update(managed11=True,phase='intersection-verify',profile='intersection',
                      takeover12={'allow_cpu':allow_cpu,'episodes':diagnostic_episodes})
        agent9.event(record,'等待接管 Intersection 工作區','驗收完成後接續配對研究')
        registry={'topic':TOPIC,'title':TITLE,'goal':GOAL,'job':record['id']}
        with studio.db() as c:
            agent9.save(c,record)
            c.execute('insert into takeover12 values(?,?)',(TOPIC,json.dumps(registry,ensure_ascii=False)))
        agent9.wake.set()
        return registry


def adopt_topic(old):
    """Keep jobs from an existing browser topic accessible under the durable ID."""
    import agent9
    if not current():raise ValueError('尚未建立 Intersection 自主研究')
    if not isinstance(old,str) or not old or len(old)>120 or old==TOPIC:return current()
    with studio.db() as c:
        rows=c.execute("select body from agent9 where json_extract(body,'$.topic')=?",(old,)).fetchall()
        for (row,) in rows:
            record=json.loads(row)
            record['topic']=TOPIC
            agent9.save(c,record)
    return current()


def write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def parse_public(log):
    summary={}
    fields={'Test episodes':('episodes',int),'Average reward':('average_reward',float),
            'Best reward':('best_reward',float),'Worst reward':('worst_reward',float),'Average steps':('average_steps',float)}
    for label,(key,func) in fields.items():
        match=re.search(rf'^\s*{label}\s*:\s*(-?\d+(?:\.\d+)?)\s*$',log,re.M)
        if not match:raise ValueError('公開測試缺少統計欄位 '+label)
        summary[key]=func(match[1])
    crashes=re.search(r'^\s*Crash count\s*:\s*(\d+)/(\d+)',log,re.M)
    if not crashes or int(crashes[2])!=summary['episodes']:raise ValueError('公開測試缺少一致的碰撞統計')
    summary['crashes']=int(crashes[1])
    episodes=[dict(seed=999+int(number),reward=float(reward),steps=int(steps),crashed=crashed=='True')
              for number,n,reward,steps,crashed in re.findall(
                  r'Episode\s+(\d+)/(\d+)\s*\|\s*Reward=\s*(-?\d+(?:\.\d+)?)\s*\|\s*Steps=\s*(\d+)\s*\|\s*Crashed=(True|False)',log)]
    if (summary['episodes']!=30 or [r['seed'] for r in episodes]!=list(range(1000,1030))
        or sum(r['crashed'] for r in episodes)!=summary['crashes']):
        raise ValueError('公開測試未留下 30 局一致的逐局結果')
    summary.update(crash_rate=summary['crashes']/30,collision_free_rate=1-summary['crashes']/30,
                   arrival_rate=None,matches_reported={k:summary[k]==v for k,v in EXPECTED.items()})
    return summary,episodes


def append_result(record,kind,logs,files,result):
    outputs={**result,'files':files}
    record['versions'].append(dict(changes={},hash=evidence12.sha(logs) if logs.exists() else '',
                                   result=outputs,progress115=progress115.collect(outputs,kind)))
    record['history'].append(dict(version=len(record['versions']),exit=result['exit'],
                                  summary=kind,log=result.get('log','')[-1800:],kind=kind))


def run_step(record,env,cfg,snapshot,name,entry,args,folder):
    import agent9
    if research11.cancelled(record):raise InterruptedError('本研究已暫停')
    record['runPath11']=str(folder)
    if not agent9.publish(record,name,env['backend']+' · '+('GPU' if env.get('gpu') else 'CPU')):
        raise InterruptedError('本研究已暫停')
    dest=folder/(name+'.log')
    result=execution.run(env,cfg,snapshot,'',entry,args,dest,
                         lambda text,sec:research11.update_live(record,text,sec),
                         lambda:research11.cancelled(record))
    return dest,result


def native_environment(record,entries,cfg,mount):
    path=Path(cfg.get('python','')).expanduser()
    if not path.is_absolute() or not path.is_file():
        raise execution.Blocked('指定的 final_cc Python 不存在：'+str(path),'interpreter')
    if cfg.get('backend')!='native' or not cfg.get('trusted'):
        raise execution.Blocked('請使用已信任的本機 final_CC 專案和指定的 Python 環境','environment')
    if not mount:raise execution.Blocked('沒有綁定 final_CC 本機工作區','files')
    for name in COURSE_FILES:
        if name not in entries:raise execution.Blocked('缺少課程檔案：'+name,'files')
    spec=execution.identify(entries,cfg)
    if spec['family']!='intersection' or spec['prefix']:
        raise execution.Blocked('請將工作區指向包含原版 test_model.py 的 final_CC 根目錄','environment')
    with tempfile.TemporaryDirectory(prefix='duo12-environment-') as temp:
        try:env=execution.choose(entries,mount,cfg,spec,Path(temp))
        except execution.Blocked as e:
            raise execution.Blocked(f'final_cc 套件檢查失敗。解譯器 {path}。{e}','environment') from e
    record['profile']='intersection'
    record['environment11']=env
    return env


def verify_run(record):
    import agent9
    cfg=research11.config_for(record)
    try:entries,_,mount=ws.collect(record['topic'],cfg)
    except (OSError,ValueError) as e:raise execution.Blocked(str(e),'files') from e
    env=native_environment(record,entries,cfg,mount)
    checks=evidence12.catalog(entries)
    record['preflight']={'files':len(entries),'keras':len(checks['model_sha256']),'archives':len(checks['archives']),
                         'directories':{n:(mount/n).is_dir() for n in ('submission/models','research_versions','evidence','research_archive')},
                         'interpreter':env['python'],'python':env['probe']['python'],'versions':env['probe']['modules']}
    folder=research11.staged_root(record,mount,record['topic'])
    snapshot=folder/'project'
    original_hashes=ws.make_snapshot(entries,snapshot)
    if original_hashes.get(COURSE_FILES[2])!=checks['baseline']['sha256']:
        raise execution.Blocked('基準模型在建立快照時已變更','provenance')
    for name,sha in checks['model_sha256'].items():
        if original_hashes.get(name)!=sha:raise execution.Blocked('模型在建立快照時已變更：'+name,'provenance')
    write(folder/'evidence-index.json',checks)
    write(folder/'inventory.json',{**record['preflight'],'source':str(mount),'environment':env,'sha256':original_hashes})
    helper='duo_intersection12_'+record['id'][:8]+'.py'
    shutil.copyfile(Path(__file__).with_name('intersection12_eval.py'),snapshot/helper)
    gpu_file=folder/'gpu-probe.json'
    log,proc=run_step(record,env,cfg,snapshot,'gpu-probe',helper,['gpu',str(gpu_file)],folder)
    if proc['exit']!=0 or not gpu_file.exists():
        raise execution.Blocked('TensorFlow 運算檢查失敗，請查看 GPU 診斷日誌','gpu')
    gpu=json.loads(gpu_file.read_text(encoding='utf-8'))
    env['gpu']=gpu['gpu_verified']
    record['environment11']=env
    record['takeover12']['gpu']=gpu
    append_result(record,'TensorFlow 張量運算',log,{'gpu-probe.json':gpu_file.read_text(encoding='utf-8')},proc)
    test_paths=[name for name in entries if name.startswith('tests/') and is_unit_test(name)]
    if not test_paths:
        raise execution.Blocked('工作區沒有可執行的 tests/test*.py，已保存環境和模型證據','unit_tests')
    dest,proc=run_step(record,env,cfg,snapshot,'unit-tests','-m',['unittest','discover','-s','tests','-v'],folder)
    stdout=folder/'unit-tests.stdout.log'
    stderr=folder/'unit-tests.stderr.log'
    test_text=stdout.read_text(encoding='utf-8',errors='replace')+'\n'+stderr.read_text(encoding='utf-8',errors='replace')
    match=re.search(r'Ran (\d+) tests? in ',test_text)
    skipped=re.search(r'OK \(skipped=(\d+)\)',test_text)
    tests=int(match[1]) if match else 0
    passed=bool(proc['exit']==0 and tests>(int(skipped[1]) if skipped else 0) and re.search(r'(?m)^OK(?: \(|$)',test_text))
    write(folder/'unit-tests.json',{'executed':tests,'passed':passed,'exit':proc['exit'],'elapsed_s':proc['elapsed_s']})
    append_result(record,'專案單元測試',dest,{'unit-tests.json':(folder/'unit-tests.json').read_text()},proc)
    if not passed:raise execution.Blocked('專案單元測試失敗，或沒有實際測試被執行','unit_tests')
    if not gpu['gpu_verified'] and not record['takeover12']['allow_cpu']:
        smoke='duo_smoke_'+record['id'][:8]+'.py'
        shutil.copyfile(Path(__file__).with_name('intersection11.py'),snapshot/smoke)
        dest,proc=run_step(record,env,cfg,snapshot,'cpu-smoke',smoke,['--seed','1000'],folder)
        smoke_file=snapshot/'out'/'smoke.json'
        append_result(record,'CPU smoke test',dest,{'smoke.json':smoke_file.read_text(encoding='utf-8')} if smoke_file.is_file() else {},proc)
        raise execution.Blocked('TensorFlow 未驗證 GPU 放置，只完成 CPU 檢查。請核對 gpu-probe.json 與 stderr 後續跑。','gpu')
    dest,proc=run_step(record,env,cfg,snapshot,'course-public','test_model.py',[],folder)
    public_stdout=(folder/'course-public.stdout.log').read_text(encoding='utf-8',errors='replace')
    if proc['exit']!=0:
        append_result(record,'助教公開測試',dest,{},proc)
        raise execution.Blocked('原版 test_model.py 未成功結束，請查看 stdout/stderr','public_test')
    try:metrics,episodes=parse_public(public_stdout)
    except ValueError as e:raise execution.Blocked(str(e),'public_test') from e
    metrics.update(backend=env['backend'],device=gpu.get('device'),checkpoint_sha256=checks['baseline']['sha256'],
                   exit=proc['exit'],elapsed_s=proc['elapsed_s'])
    write(folder/'course-public.json',metrics)
    with (folder/'course-public-episodes.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(episodes[0]))
        writer.writeheader()
        writer.writerows(episodes)
    preserved=all(evidence12.sha(entries[n])==original_hashes[n] for n in (*COURSE_FILES,*checks['model_sha256']))
    write(folder/'preservation.json',{'originals_match':preserved,'submission_hash':checks['baseline']['sha256']})
    append_result(record,'助教公開測試',dest,{
        n:(folder/n).read_text(encoding='utf-8') for n in ('course-public.json','course-public-episodes.csv','preservation.json')
    },proc)
    if not preserved:raise execution.Blocked('在執行期間偵測到原始檔案被修改，已保存雜湊與日誌','provenance')
    record['takeover12'].update(verification=str(folder),public=metrics,baseline=checks['baseline'],
                                tests=tests,comparisons=checks['paired_comparisons'][:20])
    record['conclusion']={'summary':f"原版公開測試重現 {metrics['episodes']} 局，碰撞 {metrics['crashes']} 局。單元測試 {tests} 項。"}
    if not checks['baseline']['identity_supported']:
        raise execution.Blocked('已重現公開測試，但本機權重 SHA256 尚無可核對的凍結版本證據','provenance')
    if not all(metrics['matches_reported'].values()):
        raise execution.Blocked('公開測試已跑完，但數值與使用者提供的基準不同。已保存逐局結果，請核對權重和環境。','provenance')
    record.update(state='queued',phase='intersection-paired',note='')
    agent9.event(record,'公開測試已重現','下一步執行同種子 LSTM 狀態消融。')


def is_unit_test(name):
    return name.rsplit('/',1)[-1].startswith('test') and name.endswith('.py')


def paired_run(record):
    import agent9
    cfg=research11.config_for(record)
    entries,_,mount=ws.collect(record['topic'],cfg)
    previous=record['takeover12']
    env=record['environment11']
    folder=research11.staged_root(record,mount,record['topic'])
    snapshot=folder/'project'
    hashes=ws.make_snapshot(entries,snapshot)
    inventory=json.loads((Path(previous['verification'])/'inventory.json').read_text(encoding='utf-8'))
    if any(hashes.get(name)!=inventory['sha256'].get(name) for name in COURSE_FILES):
        raise execution.Blocked('工作區課程程式或模型自驗收後有變更，請重新建立驗收','provenance')
    helper='duo_intersection12_'+record['id'][:8]+'.py'
    shutil.copyfile(Path(__file__).with_name('intersection12_eval.py'),snapshot/helper)
    dest=folder/'lstm-paired.json'
    log,proc=run_step(record,env,cfg,snapshot,'lstm-paired',helper,
                     ['paired',str(dest),'--episodes',str(previous['episodes'])],folder)
    if proc['exit'] or not dest.exists():
        append_result(record,'LSTM 配對消融',log,{},proc)
        raise execution.Blocked('LSTM 配對診斷未完成，請查看日誌','research_execution')
    paired=json.loads(dest.read_text(encoding='utf-8'))
    paired.update(checkpoint_sha256=hashes[COURSE_FILES[2]],device=previous['gpu'].get('device'),
                  originals_match=all(evidence12.sha(entries[n])==hashes[n] for n in COURSE_FILES),elapsed_s=proc['elapsed_s'])
    write(dest,paired)
    if not paired['originals_match']:raise execution.Blocked('配對執行期間原始模型或程式發生變動','provenance')
    append_result(record,'LSTM 配對消融',log,{
        'lstm-paired.json':dest.read_text(encoding='utf-8'),'lstm-paired.csv':dest.with_suffix('.csv').read_text(encoding='utf-8')
    },proc)
    left=paired['left']
    if left['pairs']<8:
        decision='下一輪先增加左轉配對樣本，左轉資料不足以選擇訓練法。'
    elif left['lost_when_reset']>left['gained_when_reset']:
        decision='優先驗證 LSTM 歷史是否編碼衝突車相對速度。只在訓練使用相對速度輔助標籤，保持影像推論。'
    else:
        decision='目前消融未顯示左轉依賴記憶的正向證據。優先針對既有碰撞案例做人為可檢查的相對速度和時間到碰撞標註，再決定是否訓練輔助頭。'
    previous.update(paired=paired,decision=decision,paired_path=str(folder))
    write(folder/'next-decision.json',{'decision':decision,'baseline_sha256':paired['checkpoint_sha256'],
          'evaluation_policy':'同一批開發 seeds 做配對診斷，未參與選擇的獨立左轉 seeds 留給最終驗證。'})
    record['conclusion']={'summary':f"同種子左轉 {left['pairs']} 對，正常記憶 {left['baseline_success']} 成功，逐步清空 LSTM {left['reset_lstm_success']} 成功。",
                          'next':decision,'limitations':'這輪是診斷消融，沒有訓練新權重。'}
    record['report']=record['conclusion']['summary']
    record.update(state='queued',phase='think',note='')
    agent9.event(record,'配對診斷完成',decision)


def candidate_run(record,env,cfg,generated_root,output_root,entries,spec,mount,training_folder):
    """Evaluate a generated checkpoint in a clean copy with a trusted harness."""
    import agent9
    if env['backend']!='docker':raise execution.Blocked('候選模型只能在隔離 Docker 驗證','research_execution')
    candidate=generated_root/spec['prefix']/'out'/'candidate.keras'
    if not candidate.exists():return None
    if candidate.is_symlink() or not candidate.is_file() or candidate.stat().st_size>256*1024**2:
        raise execution.Blocked('候選模型路徑或大小無效','research_execution')
    hashes=json.loads((Path(record['takeover12']['verification'])/'inventory.json').read_text(encoding='utf-8'))['sha256']
    folder=research11.staged_root(record,mount,record['topic'])
    snapshot=folder/'project'
    actual=ws.make_snapshot(entries,snapshot)
    if any(actual.get(name)!=hashes.get(name) for name in COURSE_FILES):
        raise execution.Blocked('正式程式或原始模型已變更，候選比較已暫停','provenance')
    with ws.secure_open(candidate) as src:
        ws.copy_bounded(src,snapshot/'duo_candidate.keras',candidate.stat().st_size)
    helper='duo_eval_'+record['id'][:8]+'.py'
    shutil.copyfile(Path(__file__).with_name('intersection12_eval.py'),snapshot/helper)
    args=['paired','duo_candidate_results.json','--candidate','duo_candidate.keras','--seed',
          str(record['takeover12']['paired']['seed_start']),'--episodes',str(record['takeover12']['episodes'])]
    log,result=run_step(record,env,cfg,snapshot,'candidate-paired',helper,args,folder)
    dest=snapshot/'duo_candidate_results.json'
    if result['exit'] or not dest.exists():
        append_result(record,'候選配對診斷',log,{},result)
        raise execution.Blocked('候選模型無法用原版 Agent 與相同 seeds 測試','research_execution')
    pair=json.loads(dest.read_text(encoding='utf-8'))
    pair.update(candidate_sha256=evidence12.sha(snapshot/'duo_candidate.keras'),
                baseline_sha256=actual[COURSE_FILES[2]],training_path=str(training_folder))
    write(folder/'candidate-paired.json',pair)
    summary=project116.candidate_summary(pair)
    verdict=('可列為待獨立驗證候選' if summary and summary['passed']
             else '保留目前基準，候選未通過開發集門檻')
    write(folder/'next-decision.json',{'decision':verdict,'scope':'不會自動替換正式模型。'})
    append_result(record,'候選配對診斷',log,{
        'candidate-paired.json':(folder/'candidate-paired.json').read_text(encoding='utf-8'),
        'candidate-paired.csv':dest.with_suffix('.csv').read_text(encoding='utf-8'),
        'next-decision.json':(folder/'next-decision.json').read_text(encoding='utf-8'),
    },result)
    record['takeover12']['candidate']=pair
    record['takeover12']['decision']=verdict
    record['runPath11']=str(folder)
    return verdict


def context(record):
    info=record['takeover12']
    report={k:info[k] for k in ('public','baseline','tests','decision','paired','candidate') if k in info}
    report['historical_pairs']=[{k:v for k,v in pair.items() if k in ('candidate','baseline','overall','left')}
                               for pair in info.get('comparisons',[])][:9]
    return '\n'.join([
        '已凍結課程測試與原始權重。只用四張原始灰階影像及合法記憶推論。模擬器資料只可作訓練標註及評估。',
        '公開 30 局無碰撞比例不是成功到達率。已做過的策略不要換名字重跑。',
        '新實驗須保存固定 seeds、原始與候選 SHA、差異、訓練日誌、逐局資料和下一步決策。',
        json.dumps(report,ensure_ascii=False)[:7700],
    ])


if __name__=='__main__':
    import agent9
    parser=argparse.ArgumentParser()
    parser.add_argument('--project',default=PROJECT)
    parser.add_argument('--python',default=PYTHON)
    parser.add_argument('--state-dir',type=Path,default=None)
    parser.add_argument('--allow-cpu-validation',action='store_true',help='只用於明確允許 CPU 公開測試與小規模配對時')
    parser.add_argument('--diagnostic-episodes',type=int,choices=range(1,129),default=48,metavar='1..128')
    parser.add_argument('--resume',action='store_true')
    parser.add_argument('--verify-now',action='store_true',help='在此程序執行自主驗收和配對診斷，到下一次模型決策為止')
    opts=parser.parse_args()
    if opts.state_dir:studio.ROOT=opts.state_dir
    studio.init()
    agent9.init()
    init()
    data=enroll(opts.project,opts.python,allow_cpu=opts.allow_cpu_validation,
                retry=opts.resume,diagnostic_episodes=opts.diagnostic_episodes)
    if opts.verify_now:
        for _ in range(3):
            r=agent9.api({'action':'get','id':data['job']})
            if r['state']!='queued' or not r['phase'].startswith('intersection-'):break
            agent9.tick(data['job'])
    r=agent9.api({'action':'get','id':data['job']})
    print(json.dumps(dict(**data,state=r['state'],phase=r['phase'],note=r['note'],run_path=r['runPath']),
                     ensure_ascii=False,indent=2),flush=True)
