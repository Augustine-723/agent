import agent118
"""Adapter between the original Agent queue and durable execution tasks."""
import json
import time
import uuid

import execution11
import progress115
import project116
import research117 as engine
import studio


def active(record):
    return bool(record.get('execution117') and record.get('managed11') and record.get('topic'))


def carry_diagnostics(owner):
    """Recover explicit diagnostic markers in the existing execution records."""
    counted=0
    labels=('診斷','消融','契約探查','diagnostic','ablation','probe')
    for result in reversed(progress115.recent(owner)):
        label=' '.join(str(result.get(key,'')).lower() for key in ('test','limits','level'))
        if result.get('exit')!=0 or result.get('rank',0)==3 and '消融' not in label:
            break
        if not any(marker in label for marker in labels):
            break
        counted+=1
    owner['diagnostic117']=max(owner.get('diagnostic117',0),counted)


def automatic_id(title):
    return 'requirement-'+engine.fingerprint(title)[:18]


def configured(c,topic):
    return c.execute("SELECT 1 FROM agent9 WHERE json_extract(body,'$.topic')=? AND "
                     "json_extract(body,'$.execution117')=1 LIMIT 1",(topic,)).fetchone() is not None


def project(c, topic):
    value=project116.progress(c,topic)
    execution_enabled=configured(c,topic)
    policy=engine.config(studio.ROOT)
    weights=(policy.get('weights') or {}).get(topic,{})
    proofs={key:json.loads(body) for key,body in c.execute('SELECT requirement,body FROM acceptance117 WHERE topic=?',(topic,))}
    for item in value['items']:
        key=(item.get('id') if not item.get('independent') else None) or automatic_id(item['title'])
        item['requirement_id']=key
        proof=proofs.get(key)
        if proof:
            item.update(done=True,verified117=True,manual124=proof.get('source')=='operator',
                        detail=f"驗收證據 {proof['task'][:8]}。{proof['summary']}")
        elif execution_enabled and (item.get('evidence') or item.get('independent') and item['done']):
            item.update(done=False,detail='已有人工註記。正式驗收仍待可核對的執行證據。')
        weight=weights.get(key,weights.get(item['title'],1))
        item['weight']=weight if type(weight) in (int,float) and engine.numeric(weight) and 0<weight<=10000 else 1
    value['completed']=sum(item['done'] for item in value['items'])
    value['next']=next((item['title'] for item in value['items'] if not item['done']),None)
    value['weight_total']=sum(item['weight'] for item in value['items'])
    value['weight_completed']=sum(item['weight'] for item in value['items'] if item['done'])
    value['stopAt']=policy['stagnation_limit']
    return value


def prepare(owner):
    with studio.db() as c:
        value=project(c,owner['topic'])
        if not value['items']:
            title=progress115.brief(owner['goal'],180) or '驗證研究目標'
            project116.change(c,owner['topic'],dict(action='acceptance-add',title=title)) 


def prompt(owner, *, review_stage=None, inline_plan=False, assistant=False, planning_only=False):
    with studio.db() as c:
        summary=project(c,owner['topic'])
        tasks=engine.list_items(c,owner['topic'],limit=5)
        hypotheses=engine.hypotheses(c,owner['topic'])[:10]
    policy=engine.config(studio.ROOT)
    requirements=[{key:item[key] for key in ('requirement_id','title','done')} for item in summary['items']]
    evidence=[{'task':task['id'],'status':task['status'],'type':task['spec']['task_type'],
               'conditions':task['spec']['conditions'],'evidence':task.get('validation'),
               'note':task.get('note')} for task in tasks]
    workspace=owner.get('workspaceIndex') or {}
    compact=assistant and workspace.get('family','python')=='python' and not workspace.get('models')
    instructions=(
        'task 欄位：task_type（data_preparation/code_change/unit_test/smoke_test/training/evaluation/'
        'paired_comparison/independent_acceptance/analysis）、hypothesis（可否證假設）、requirement_id、'
        'workspace:"topic"、execution_backend（auto/native/docker）、commands（二維 argv，例如 [["python","run.py"]]]）、'
        'prerequisites（工作區相對路徑）、expected_artifacts（out/ 路徑）、acceptance_criteria（驗證規則）、'
        'artifact_inputs 可用 {"prior/name":{"task":"完整 ID","path":"out/檔名"}} 引用同主題驗證過的產出。'
        'conditions（區分資料、方法、控制條件和 seeds）、resource_budget（timeout_s 和 device: cpu/require/auto）。'
        'auto 要寫 cpu_alternative，說明 CPU 時仍有價值的範圍。GPU 必要時用 require。'
        '程式的進度 stdout 使用 DUO_PROGRESS={"metric":"steps","current":1,"total":100}。'
        '驗收範例："acceptance_criteria":{"schema":{"artifact":"out/result.json",'
        '"required":{"passed":"integer","entry_available":"boolean"}}}。'
        'required 優先使用欄位到型別的物件，型別只可用 number、integer、string、boolean、array、object。'
        '若使用 JSON Schema 的 required 陣列，必須提供 properties 中每個必要欄位的 type。'
        'schema.artifact 必須與 expected_artifacts 的路徑一致；metric 填 artifact、key、op、value。'
        '模型產生程式只能用 Docker。native 需要信任的既有入口。'
    )
    if not compact:
        instructions+=(
        'training 必填 training:{artifact,model} 和 model_load:{artifact,model}；訓練 manifest 包含 base_sha256、'
        'checkpoint_sha256、seeds、steps，第二條指令真的載入模型並寫 loaded 與 sha256。'
        '配對比較須填 pairing:{artifact}，其 baseline 和 candidate 都有'
        ' seeds、evaluation、逐局布林 success。配對 metric 的 candidate_success 是局數，'
        'candidate_success_rate 是 0 到 1 的比例，delta_percentage_points 是百分點差。'
        '正式獨立驗收需主機預先設定的驗收規則。若使用 seeds，不可與開發重疊。若前一次已完成非零影像與環境診斷，'
        '把下一輪轉為可執行的小規模訓練與匹配比較，盡量產出 checkpoint；技術硬阻塞則具體說明。'
        )
    if planning_only:
        instructions=('規劃階段只提交 action:plan、clarify 或 read，不附程式碼。'
                      '驗收指令應具體可執行；生成程式用 Docker，native 限已授權的既有入口。')
    elif inline_plan:
        instructions='規劃回覆仍使用 action:plan。只有附 implementation 時，其 task 採用以下欄位。'+instructions
    elif assistant:
        instructions='實作階段僅提交 action:task。'+instructions
    else:
        instructions=('執行優先。找到可行方案就提交 {"action":"task","reason":"原因","changes":{},"task":{...}}。'
                      +instructions+'重大取捨、衝突證據、難以解決的阻塞或高成本實驗可回 action:review，'
                      '以 category 指定 architecture、conflicting_evidence、unresolved 或 high_cost。')
    import tools14,factory14
    instructions+='\n主機 PATH 已發現軟體（僅存在性，未驗證功能與權限）：'+engine.encode([r['name'] for r in factory14.discover() if r['state']=='DISCOVERED'])
    instructions+='\n已註冊工具（只用列出的 argv；輸出須列入 expected_artifacts）：'+engine.encode(tools14.catalogue(studio.ROOT,owner['topic']))[:9000]
    if planning_only:
        instructions+='\n只在確有必要時規劃新工具；實作階段才提供建立及驗證規格。'
    else:
        instructions+='\n工具可讀取工作副本或使用已核准固定 HTTPS JSON 端點。缺工具時可提出 recipe JSON，使用 recipe.validate；核准由使用者在主機 CLI 完成。'
        instructions+='\n若缺少可重用 JSON 資料工具，可生成 factory.json：{id:"factory.name",description,program,cases:[{input,expected},...]}。program 為 Python 標準庫程式，讀取 argv[1] JSON 並僅將 JSON 輸出 stdout。2 至 6 組不同測資，使用 factory.validate 做語法與規格檢查；真正 Docker 測試與核准由操作者執行，未核准不算已安裝。'
    if owner.get('diagnostic117',0)>=policy['diagnostic_limit']:
        instructions+=' 已達純診斷上限，本輪須提交可執行的實驗方案或可查核的阻塞理由。'
    if review_stage in ('diagnose','challenge'):
        instructions='只提供本階段的研究判讀。用結構化證據指出缺口，避免將程序退出碼當作研究結果。'
    elif review_stage=='decide':
        instructions=instructions.replace('"action":"task"', '"action":"continue"',1)
    return '\n'.join([instructions,
        '驗收要求：'+engine.encode(requirements),
        '最近實測 evidence：'+engine.encode(evidence)[:4600],
        '已存假設與會改變結論的條件：'+engine.encode(hypotheses)[:2500],
        '使用者交接：'+str(owner.get('handoff117',''))[:3000]])


def register(owner,data,provider):
    import agent9,implementation113
    if not active(owner):
        raise ValueError('從主題內啟動執行型研究後再派發任務')
    task_spec=data.get('task')
    changes=data.get('changes',{})
    if not isinstance(task_spec,dict) or not isinstance(changes,dict):
        raise ValueError('需要結構化的 task 與 changes')
    assistant=owner.get('assistant118') or {}
    if assistant.get('adaptive') and set(changes)=={'files'} and isinstance(changes['files'],dict):
        # Accept the unambiguous wrapper seen in model output. All entries
        # still go through normal path, size, and plan-scope checks.
        changes=changes['files']
    implementation113.validate(changes)
    if owner.get('takeover12'):
        import takeover12
        if set(changes).intersection(takeover12.COURSE_FILES):
            raise ValueError('課程測試、原版 Agent 與原始權重受保護')
    prepare(owner)
    policy=engine.config(studio.ROOT)
    with studio.db() as c:
        requirements={item['requirement_id'] for item in project(c,owner['topic'])['items'] if owner.get('assistant118') or not item['done']}
    spec=engine.make_spec(owner,task_spec,requirements,policy)
    agent118.check_task(owner,spec,changes)
    if owner.get("ci_repair"):
        import ci14
        ci14.guard_repair(owner,spec,changes)
    if assistant.get('adaptive') and changes and spec['execution_backend']=='native':
        raise ValueError('模型生成的變更只能以 Docker 驗證，請使用 docker 或 auto')
    if (owner.get('diagnostic117',0)>=policy['diagnostic_limit'] and spec['task_type']=='analysis'
        and 'metric' not in spec['acceptance_criteria']):
        raise ValueError('已達純分析上限，請改做有驗收輸出的實際測試或記錄阻塞原因')
    blocked=None
    try:
        inputs=engine.input_identity(owner,spec,changes)
    except (execution11.Blocked,OSError) as error:
        blocked=str(error)
        inputs={}
    with studio.db() as c:
        task=engine.enqueue(c,owner,spec,changes,inputs,policy)
        route=assistant.get('model_route') or {}
        if route.get('provider')==provider and route.get('stage')=='implement':
            task['arena_route']={key:route.get(key) for key in ('provider','model','effort','stage')}
            task['arena_risk']=(assistant.get('plan') or {}).get('risk_profile','standard')
            engine.save(c,task)
        if blocked:
            task['inputs_pending']=True
            engine.transition(task,'BLOCKED',blocked)
            engine.save(c,task)
    owner.update(phase='execution117',task117=task['id'],state='queued')
    owner['experiment117']=display(task)
    agent9.remember_plan(owner,data,data['reason'])
    owner['history'].append(dict(provider=provider,reason=data['reason'][:800],task=task['id'],changed=list(changes)))
    agent9.event(owner,'已建立可執行任務',spec['task_type']+' · '+task['id'][:8])


def display(task):
    result={key:task.get(key) for key in ('id','parent','owner','status','spec','note','events','live','validation','attempt','revision','terminal')}
    result['output_path']=str(engine.task_dir(studio.ROOT,task['id'])/'workspace'/'out')
    return result


def journal(task):
    if task['attempt']:
        run=engine.task_dir(studio.ROOT,task['id'])/f"attempt-{task['attempt']}"
        return run,engine.read_json(run/'live.json',{})
    return None,{}


def continue_task(c,owner):
    if owner['phase']!='execution117':
        return
    task=engine.get(c,owner.get('task117'))
    if not task or task['status'] not in ('PAUSED','BLOCKED'):
        return
    _,last=journal(task)
    if task['attempt'] and last.get('status') in ('RUNNING','VALIDATING'):
        # Adopt an existing live process. A stale lease will be reported while polling.
        engine.transition(task,'RUNNING')
    elif task['status']=='PAUSED' and last.get('checkpoint_sha256'):
        task['resume']=True
        task['checkpoint_sha256']=last['checkpoint_sha256']
        task['completed_steps']=last.get('steps',[])
        engine.transition(task,'READY')
    elif task['status']=='BLOCKED' and (not task['attempt'] or not last.get('program')):
        # Environment/pre-launch blockers can be retried without rerunning a command.
        engine.transition(task,'READY')
    else:
        owner['phase']='think'
    engine.save(c,task)


def request_pause(c,owner,action):
    if owner['phase']!='execution117':
        return False
    task=engine.get(c,owner.get('task117'))
    if not task or task['status'] not in ('RUNNING','VALIDATING'):
        return False
    run,_=journal(task)
    if run:
        (run/'pause').touch()
        owner.update(request117=action,state='queued',due=0,note='已要求執行器暫停並保存可用 checkpoint')
        return True
    return False


def apply_formal(c, task):
    spec=task['spec']
    if task['status']!='ACCEPTED' or spec['task_type']!='independent_acceptance':
        return
    policies=engine.config(studio.ROOT)
    contract=((policies.get('contracts') or {}).get(task['topic']) or {}).get(spec['requirement_id'])
    if not isinstance(contract,dict):
        return
    if (not contract.get('commands') or contract['commands']!=spec['commands'] or task['changes']
        or contract.get('conditions')!=spec['conditions']
        or contract.get('criteria')!=spec['acceptance_criteria']):
        return
    configured_hash=contract.get('evaluator_sha256')
    if not isinstance(configured_hash,dict) or not configured_hash:
        return
    if any(task['inputs'].get(path)!=digest for path,digest in configured_hash.items()):
        return
    proof=task['validation']
    already=c.execute('SELECT 1 FROM acceptance117 WHERE topic=? AND requirement=?',
                      (task['topic'],spec['requirement_id'])).fetchone()
    c.execute('INSERT OR REPLACE INTO acceptance117 VALUES(?,?,?,?)',
              (task['topic'],spec['requirement_id'],task['id'],
               engine.encode({'task':task['id'],'summary':proof['summary'],'paired':proof.get('paired')})))
    return not already


def verified_task(c, topic, task_id, revision_id):
    import agent9

    task=engine.get(c,task_id)
    if not task or task['topic']!=topic or task['status']!='ACCEPTED':
        raise ValueError('請選擇本主題已通過的執行結果')
    requirement=task['spec']['requirement_id']
    item=next((item for item in project116.requirements(c,topic) if item['id']==requirement),None)
    if not item or requirement==project116.FINAL_REQUIREMENT:
        raise ValueError('此要求需要使用既有的獨立驗收流程')
    owner=agent9.get(c,task['owner'])
    if owner.get('topic')!=topic or owner['state']!='done' or owner.get('task117')!=task['id']:
        raise ValueError('工作尚未完成或這筆執行已被較新版本取代')
    proof=task.get('validation') or {}
    revision=task.get('revision') or {}
    if not proof.get('valid') or proof.get('revision')!=revision or not revision_id or revision.get('sha256')!=revision_id:
        raise ValueError('驗收證據與選擇的版本不符')
    work=engine.task_dir(studio.ROOT,task['id'])/'workspace'
    if not engine.candidate_matches(work,revision):
        raise ValueError('候選程式在審核前已變更')
    for name,details in proof.get('artifacts',{}).items():
        path=engine.validated_path(work,name)
        if not path or engine.path_hash(path)!=details['sha256']:
            raise ValueError('驗收產物已變更：'+name)
    return task, owner


def confirm_verified_task(c, topic, task_id, revision_id):
    task,_=verified_task(c,topic,task_id,revision_id)
    requirement=task['spec']['requirement_id']
    existing=c.execute('SELECT body FROM acceptance117 WHERE topic=? AND requirement=?',
                       (topic,requirement)).fetchone()
    prior=json.loads(existing[0]) if existing else {}
    if prior and prior.get('source')!='operator':
        raise ValueError('此要求已有獨立驗收紀錄')
    if prior.get('task')==task_id and prior.get('revision')==revision_id and prior.get('receipt'):
        return prior['receipt']
    receipt=uuid.uuid4().hex
    c.execute('INSERT OR REPLACE INTO acceptance117 VALUES(?,?,?,?)',
              (topic,requirement,task_id,engine.encode({
                  'task':task_id,'revision':revision_id,'source':'operator','receipt':receipt,
                  'summary':'人工核准已通過的實測版本。'})))
    project116.reset_rounds(c,topic)
    return receipt


def approval_snapshot(c, snapshot):
    # Read directly from the authoritative ledger, not the cached job view.
    task=snapshot.get('experiment') or {}
    revision=(task.get('revision') or {}).get('sha256')
    proof=task.get('validation') or {}
    if (snapshot.get('state')!='done' or task.get('status')!='ACCEPTED' or
        not revision or not proof.get('valid') or proof.get('revision')!=task.get('revision')):
        return None
    row=c.execute('SELECT body FROM acceptance117 WHERE topic=? AND requirement=?',
                  (snapshot.get('topic'),(task.get('spec') or {}).get('requirement_id'))).fetchone()
    item=json.loads(row[0]) if row else {}
    if item.get('source')=='operator' and item.get('task')==task.get('id') and item.get('revision')==revision:
        return {'revision':revision,'receipt':item.get('receipt')}
    return None


def revoke_task_approval(c, topic, requirement):
    c.execute("DELETE FROM acceptance117 WHERE topic=? AND requirement=? AND json_extract(body,'$.source')='operator'",
              (topic,requirement))


def take_result(owner,task,live):
    import agent9
    status=task['status']
    root=engine.task_dir(studio.ROOT,task['id'])
    proof=task.get('validation') or {}
    elapsed=sum(item.get('elapsed_s',0) for item in live.get('steps',[]))
    actual=live.get('steps',[])[-1] if live.get('steps') else live.get('interrupted') or {}
    if actual:
        body={'exit':actual.get('exit'),'log':live.get('log','')[-3500:],'backend':actual.get('backend'),
              'elapsed_s':elapsed,'files':{'execution-evidence.json':engine.encode({'task':task['id'],'validation':proof,
                                                                                  'hypothesis':task['spec']['hypothesis'],
                                                                                  'steps':live.get('steps',[]),'interrupted':live.get('interrupted')})}}
        owner['versions'].append(dict(changes=task['changes'],hash=task['fingerprint'],result=body))
        owner['history'].append(dict(version=len(owner['versions']),exit=actual.get('exit'),kind=task['spec']['task_type'],
                                     summary=task['note'],execution117=task['id']))
        owner['runPath11']=str(root)
    requested=owner.pop('request117',None)
    if owner.get('collection14') and status=='FAILED':
        owner.update(state='blocked',blockCode='collection-failed',note=task['note'])
        return
    if owner.get('collection14') and status=='ACCEPTED':
        import collection14
        task={**task,'note':collection14.summarize(owner,task)}
    assistant_review=agent118.record_evidence(owner,task,live)
    if requested=='stop':
        owner['state']='stopped'
    elif requested=='pause' and (status=='ACCEPTED' or assistant_review):
        owner.update(phase='think',state='paused',note=task['note'])
    elif status=='BLOCKED':
        owner.update(state='blocked',blockCode='execution117',note=task['note'])
    elif status=='PAUSED':
        owner.update(state='paused',note=task['note'])
    else:
        owner.update(phase='think',report=task['note'])
        if owner['state'] not in ('done','blocked'):
            owner['state']='queued'
        owner['conclusion']={'summary':task['note']}
        if status=='FAILED' and not assistant_review:
            import re
            lines=(live.get('log') or task['note']).strip().splitlines()
            detail=re.sub(r'0x[0-9a-f]+|[0-9a-f]{32}|attempt-\d+','_',lines[-1] if lines else '')
            signature=engine.fingerprint([task['spec']['task_type'],actual.get('exit'),detail])
            with studio.db() as c:
                # Retrying the owner's save after a restart is not another failed run.
                inserted=c.execute('INSERT OR IGNORE INTO failure_receipts117 VALUES(?,?)',
                                   (task['id'],task['attempt'])).rowcount
                if inserted:
                    c.execute('INSERT INTO failures117 VALUES(?,?,1) ON CONFLICT(topic,signature) DO UPDATE SET count=count+1',
                              (task['topic'],signature))
                failures=c.execute('SELECT count FROM failures117 WHERE topic=? AND signature=?',(task['topic'],signature)).fetchone()[0]
            if failures>engine.config(studio.ROOT)['repeat_error_limit']:
                owner.update(state='blocked',blockCode='repeat-error',
                             note='相同執行錯誤已達重試上限。'+task['note'])
        diagnostic=task['spec']['task_type']=='analysis' and 'metric' not in task['spec']['acceptance_criteria']
        owner['diagnostic117']=owner.get('diagnostic117',0)+1 if diagnostic else 0
    agent9.event(owner,'研究任務 '+status,task['note'])


def poll(owner):
    import routing
    quota=None
    policy=engine.config(studio.ROOT)
    if not owner.get('collection14') and not policy['allow_local_at_quota_pause'] and time.time()>=owner.get('quotaCheck117',0):
        _,quota=routing.choose(owner['config'],owner['prefer'],owner['blocked'],studio.paused())
        owner['quotaCheck117']=time.time()+60
    with studio.db() as c:
        task=engine.get(c,owner.get('task117'))
        if not task:
            raise execution11.Blocked('找不到已登記的執行任務','task')
        if isinstance(quota,routing.FiveHourPause):
            owner['quotaPause']={'resets':quota.resets}
            if task['status']=='READY':
                owner.update(state='paused',note=routing.FIVE_HOUR_PAUSE,due=0)
                return
            if task['status']=='RUNNING':
                request_pause(c,owner,'pause')
        if task['status']=='READY':
            device=task['spec']['resource_budget']['device']
            lane='cpu' if device=='cpu' else 'gpu'
            count=c.execute("SELECT count(*) FROM tasks117 WHERE status IN ('RUNNING','VALIDATING') "
                            "AND (CASE WHEN json_extract(body,'$.spec.resource_budget.device')='cpu' THEN 'cpu' ELSE 'gpu' END)=?",(lane,)).fetchone()[0]
            if count>=policy['max_'+lane+'_jobs']:
                owner.update(state='queued',due=time.time()+3,note='等待 '+lane.upper()+' 可用執行資源')
                owner['experiment117']=display(task)
                return
            try:
                if task.get('inputs_pending'):
                    task['inputs']=engine.input_identity(owner,task['spec'],task['changes'])
                    task.pop('inputs_pending')
                engine.launch(studio.ROOT,owner,task)
            except (execution11.Blocked,OSError,ValueError) as error:
                engine.transition(task,'BLOCKED',str(error))
            engine.save(c,task)
            engine.track_hypothesis(c,task)
        _,live=journal(task)
        observed=live.get('status')
        if observed=='ACCEPTED' and task.get('revision'):
            proof=live.get('validation') or {}
            if not proof.get('valid') or proof.get('revision')!=task['revision']:
                observed='FAILED'
                live={**live,'note':'執行證據與本次候選版本不符',
                      'validation':{**proof,'valid':False,'summary':'執行證據與本次候選版本不符'}}
        known={(event['state'],event['at']) for event in task['events']}
        for event in live.get('events',[]):
            if (event['state'],event['at']) not in known:
                task['events'].append(event)
        if observed in ('VALIDATING','ACCEPTED','FAILED','PAUSED','BLOCKED'):
            engine.transition(task,observed,live.get('note',''))
        elif task['status']=='RUNNING' and time.time()-live.get('heartbeat',task.get('launched_at',0))>180:
            engine.transition(task,'BLOCKED','執行器 heartbeat 中斷。請核對原程序或容器，避免重複啟動。')
        task['live']={key:live.get(key) for key in ('heartbeat','stage','program','step','experiment','backend','gpu','elapsed')}
        if live.get('validation'):
            task['validation']=live['validation']
        engine.save(c,task)
        final=task['status'] in engine.ERROR_STATES|{'ACCEPTED'}
        if final:
            import arena14
            arena14.execution(c,task,live)
            engine.track_hypothesis(c,task,final=True)
            if apply_formal(c,task):owner['resetProjectRounds116']=True
    owner['experiment117']=display(task)
    if task['status'] in ('RUNNING','VALIDATING'):
        owner.update(due=time.time()+1,state='queued')
        return
    if (task['status']=='ACCEPTED' and owner.get('takeover12') and not owner.get('request117') and
        task['spec']['task_type']=='training' and "out/candidate.keras" in task['spec']['expected_artifacts']):
        paired_course(owner,task,live)
    else:
        take_result(owner,task,live)


def paired_course(owner,task,live):
    """Bridge the original course-specific verifier without changing the task engine."""
    import research11,takeover12
    root=engine.task_dir(studio.ROOT,task['id'])
    work=root/'workspace'
    marker=root/'course-review.started'
    try:
        marker.mkdir()
    except FileExistsError:
        raise execution11.Blocked('已啟動過課程配對。請查核課程評估輸出，以免重複執行。','course-review')
    cfg,entries,mount,spec=research11.workspace_source(owner)
    env=live.get('environment') or {}
    take_result(owner,task,live)
    owner['experiment117']['status']='REVIEWING'
    import agent9
    if agent9.publish(owner,'驗證候選 checkpoint','使用原始評估器進行配對評估。'):
        verdict=takeover12.candidate_run(owner,env,cfg,work,work/'out',entries,{**spec,'prefix':''},mount,root)
        if verdict:
            owner['conclusion']={'summary':verdict}
    owner['experiment117']['status']='COMPLETED'
