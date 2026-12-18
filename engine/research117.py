"""Execution-first research task registry. The existing agent remains the scheduler."""
import shutil
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import threading
import time
import uuid

import execution11
import workspace11 as ws

TYPES = {'data_preparation', 'code_change', 'unit_test', 'smoke_test', 'training',
         'evaluation', 'paired_comparison', 'independent_acceptance', 'analysis'}
STATES = {'PLANNING','READY','RUNNING','VALIDATING','REVIEWING','ACCEPTED',
          'FAILED','BLOCKED','PAUSED','COMPLETED'}
DEFAULTS = dict(diagnostic_limit=2, stagnation_limit=4, repeat_error_limit=2,
                max_runtime_s=86400, allow_local_at_quota_pause=True,
                max_cpu_jobs=2, max_gpu_jobs=1, max_model_jobs=2)
ERROR_STATES = {'FAILED', 'BLOCKED', 'PAUSED'}
PROGRESS = re.compile(r'^DUO_PROGRESS=(.+)$')


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def config(root):
    path = Path(root)/'execution117.json'
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        value = {}
    if not isinstance(value,dict):
        raise ValueError('execution117.json 必須是 JSON 物件')
    for key in DEFAULTS:
        if key in value and (type(value[key]) is not type(DEFAULTS[key]) or
                            type(value[key]) is int and not 1 <= value[key] <= 86400):
            raise ValueError('研究設定無效：'+key)
    return {**DEFAULTS, **value}


def init(c):
    c.execute('CREATE TABLE IF NOT EXISTS tasks117 (id TEXT PRIMARY KEY, owner TEXT NOT NULL, '
              'topic TEXT NOT NULL, fingerprint TEXT NOT NULL, status TEXT NOT NULL, body TEXT NOT NULL, UNIQUE(topic,fingerprint))')
    c.execute('CREATE INDEX IF NOT EXISTS tasks117_owner ON tasks117(owner)')
    c.execute('CREATE TABLE IF NOT EXISTS hypotheses117 (id TEXT PRIMARY KEY, topic TEXT NOT NULL, body TEXT NOT NULL)')
    c.execute('CREATE INDEX IF NOT EXISTS hypotheses117_topic ON hypotheses117(topic)')
    c.execute('CREATE TABLE IF NOT EXISTS acceptance117 (topic TEXT, requirement TEXT, task TEXT, body TEXT, '
              'PRIMARY KEY(topic,requirement))')
    c.execute('CREATE TABLE IF NOT EXISTS failures117 (topic TEXT, signature TEXT, count INTEGER NOT NULL, '
              'PRIMARY KEY(topic,signature))')
    c.execute('CREATE TABLE IF NOT EXISTS failure_receipts117 (task TEXT, attempt INTEGER, '
              'PRIMARY KEY(task,attempt))')


def text(value, n):
    if not isinstance(value,str) or not 0 < len(value.strip()) <= n:
        raise ValueError('任務缺少有效文字欄位')
    return value.strip()


def string_list(value, limit, validator):
    if not isinstance(value,list) or len(value)>limit:
        raise ValueError('任務清單格式無效')
    return list(dict.fromkeys(validator(item) for item in value))


def relative(name):
    ws.valid_relative(name)
    return name


def output_path(name):
    relative(name)
    if not name.startswith('out/'):
        raise ValueError('產出與 checkpoint 必須寫在 out/')
    return name


def command(argv):
    if isinstance(argv,list) and argv and argv[0]=='tool':
        import tools14
        return tools14.command(argv)
    if (not isinstance(argv,list) or not 2 <= len(argv) <= 25 or argv[0]!='python'
        or any(not isinstance(part,str) or not part or len(part)>500 or '\x00' in part for part in argv)):
        raise ValueError('指令以 Python argv 陣列填寫')
    if argv[1]=='-m':
        if len(argv)<3 or argv[2] not in ('unittest','pytest'):
            raise ValueError('Python 模組入口只支援 unittest 或 pytest')
    elif not relative(argv[1]).endswith('.py'):
        raise ValueError('指令須執行工作區內的 Python 檔案（不支援 python -c 或 shell；請將腳本寫入 changes 的 .py 檔再用 ["python","script.py"]，或用 ["python","-m","unittest",...]）')
    # Generated code stays in the Docker sandbox. The trusted host configuration
    # must explicitly allow an existing native entry; no shell command is used.
    if any(part.startswith('/') or re.match(r'^[A-Za-z]:',part) or '..' in part.replace('\\','/').split('/')
           for part in argv[2:]):
        raise ValueError('指令參數須使用工作區內相對路徑')
    return argv


SCHEMA_TYPES = {'number','integer','string','boolean','array','object'}


def schema_fields(rule):
    required=rule.get('required')
    example='預期 {"required":{"passed":"integer"}}，或以 required 陣列搭配 properties 型別。'
    if isinstance(required,list):
        properties=rule.get('properties')
        if (not isinstance(properties,dict) or not 1<=len(required)<=32 or
            any(not isinstance(name,str) or not name.strip() for name in required) or
            len(set(required))!=len(required)):
            raise ValueError('task.acceptance_criteria.schema.required：'+example)
        if set(rule)-{'artifact','required','properties','type'} or rule.get('type','object')!='object':
            raise ValueError('task.acceptance_criteria.schema：僅支援頂層物件與必要欄位的基本型別。')
        fields={}
        for name in required:
            definition=properties.get(name)
            if not isinstance(definition,dict) or set(definition)!={'type'}:
                raise ValueError('task.acceptance_criteria.schema.properties：每個必要欄位須各自填寫基本 type。'+example)
            fields[name]=definition['type']
        required=fields
    elif set(rule)-{'artifact','required'}:
        raise ValueError('task.acceptance_criteria.schema：請使用 Duo 型別對照表或基本 JSON Schema 格式。')
    if (not isinstance(required,dict) or not 1<=len(required)<=32 or
        any(not isinstance(name,str) or not name.strip() or not isinstance(kind,str)
            or kind not in SCHEMA_TYPES for name,kind in required.items())):
        raise ValueError('task.acceptance_criteria.schema.required：'+example)
    return required


def criteria(value):
    if not isinstance(value,dict):
        raise ValueError('驗收條件必須使用物件')
    result={}
    for key in ('schema','metric','pairing','training','model_load'):
        if key in value and not isinstance(value[key],dict):
            raise ValueError('驗收條件格式無效：'+key)
        if key in value:
            result[key]=value[key]
    result['protect']=string_list(value.get('protect',[]),30,relative)
    for key,rule in result.items():
        if key=='protect':
            continue
        output_path(rule.get('artifact',''))
    if 'schema' in result:
        rule=result['schema']
        result['schema']={'artifact':rule['artifact'],'required':schema_fields(rule)}
    if 'metric' in result:
        rule=result['metric']
        text(rule.get('key'),100)
        if rule.get('op') not in ('>=','<=','==','>','<') or not numeric(rule.get('value')):
            raise ValueError('metric 驗收條件無效')
    if 'pairing' in result:
        for name in ('baseline_model','candidate_model'):
            if name in result['pairing']:
                relative(result['pairing'][name])
    if 'model_load' in result:
        output_path(result['model_load'].get('model',''))
    if 'training' in result:
        output_path(result['training'].get('model',''))
    return result


def make_spec(owner, payload, requirements, policy):
    kind=payload.get('task_type')
    if kind not in TYPES or payload.get('execution_backend') not in ('auto','native','docker'):
        raise ValueError('task_type 或 execution_backend 無效')
    if payload.get('workspace')!='topic':
        raise ValueError('workspace 須指向目前主題（topic）')
    requirement=payload.get('requirement_id')
    if not isinstance(requirement,str) or requirement not in requirements:
        raise ValueError('請選擇已登記的 requirement_id')
    hypothesis=text(payload.get('hypothesis'),900)
    key=fingerprint([owner['topic'], ' '.join(hypothesis.casefold().split())])[:24]
    commands=payload.get('commands')
    if not isinstance(commands,list) or not 1<=len(commands)<=8:
        raise ValueError('每項任務需定義 1 至 8 條指令')
    commands=[command(argv) for argv in commands]
    outputs=string_list(payload.get('expected_artifacts'),24,output_path)
    tool_commands=[argv for argv in commands if argv[0]=='tool']
    if tool_commands:
        import studio,tools14
        bindings=tools14.resolve_commands(studio.ROOT,owner['topic'],commands)
        names=[argv[-1] for argv in tool_commands]
        if len(set(names))!=len(names) or not set(names).issubset(outputs):
            raise ValueError('所有工具輸出須是互異的 expected_artifacts')
        if payload.get('checkpoint') or kind in ('training','paired_comparison','independent_acceptance'):
            raise ValueError('工具任務不可直接宣告訓練、配對或獨立驗收；請用已驗證產出接續')
    else:
        bindings={}
    if not outputs:
        raise ValueError('每項任務需定義可檢查的預期產出（例如 expected_artifacts: ["out/result.json"]，並由程式實際寫入該檔案）')
    rule=criteria(payload.get('acceptance_criteria'))
    consumed={value['artifact'] for value in rule.values() if isinstance(value,dict)}
    consumed.update(rule[key]['model'] for key in ('training','model_load') if key in rule)
    if not consumed.issubset(outputs):
        raise ValueError('驗收使用的檔案必須列為預期產出')
    if kind=='training' and not {'training','model_load'}.issubset(rule):
        raise ValueError('訓練需定義 checkpoint 來源與模型載入測試')
    if 'pairing' in rule and (metric:=rule.get('metric')):
        key,value=metric['key'],metric['value']
        if key in ('candidate_success','baseline_success','delta','candidate_only','baseline_only','count') and value%1:
            raise ValueError('配對局數門檻須為整數。比例請用 candidate_success_rate 或 baseline_success_rate。')
        if key in ('candidate_success_rate','baseline_success_rate') and not 0<=value<=1:
            raise ValueError('成功率門檻須介於 0 與 1，例如 95% 用 0.95。')
    if kind=='paired_comparison' and 'pairing' not in rule:
        raise ValueError('配對比較需定義 seeds 與對照條件的驗證')
    if 'training' in rule and rule['training']['model']!=rule.get('model_load',{}).get('model'):
        raise ValueError('載入測試與訓練須指向同一個模型')
    if kind=='independent_acceptance' and 'metric' not in rule:
        raise ValueError('獨立驗收需定義量化門檻')
    conditions=payload.get('conditions',{})
    if not isinstance(conditions,dict) or len(encode(conditions))>6000:
        raise ValueError('conditions 須描述本次比較條件')
    seeds=conditions.get('seeds',[])
    if not isinstance(seeds,list) or len(seeds)>5000 or any(type(seed) is not int or not 0<=seed<2**32 for seed in seeds):
        raise ValueError('conditions.seeds 須為合法整數種子')
    if len(set(seeds))!=len(seeds):
        raise ValueError('不可使用重複 seeds')
    if (kind=='training' or 'pairing' in rule) and not seeds:
        raise ValueError('訓練與比較需先記錄實驗種子')
    budget=payload.get('resource_budget') or {}
    if not isinstance(budget,dict):
        raise ValueError('resource_budget 必須是物件')
    seconds=budget.get('timeout_s',3600)
    device=budget.get('device','cpu')
    if type(seconds) is not int or not 1<=seconds<=policy['max_runtime_s'] or device not in ('cpu','require','auto'):
        raise ValueError('資源時限或裝置設定無效')
    if tool_commands and len(tool_commands)==len(commands) and device!='cpu':
        raise ValueError('純工具工作使用 CPU')
    if device=='auto':
        text(budget.get('cpu_alternative'),300)
    checkpoint=payload.get('checkpoint')
    if checkpoint:
        if not isinstance(checkpoint,dict) or type(checkpoint.get('resume_args')) is not list:
            raise ValueError('checkpoint 需包含 path 與 resume_args')
        declared=output_path(checkpoint.get('path',''))
        args=checkpoint['resume_args']
        if not any('{checkpoint}' in arg for arg in args if isinstance(arg,str)):
            raise ValueError('resume_args 必須包含 {checkpoint}')
        command(['python','resume.py',*args])
        checkpoint={'path':declared,'resume_args':args}
    if payload.get('hypothesis_id') and payload['hypothesis_id']!=key:
        raise ValueError('hypothesis_id 與已保存描述不一致')
    sources=payload.get('artifact_inputs',{})
    if not isinstance(sources,dict) or len(sources)>20:
        raise ValueError('artifact_inputs 須為檔名與已驗證產出的對應表')
    for alias, source in sources.items():
        if not relative(alias).startswith('prior/') or not isinstance(source,dict):
            raise ValueError('引用的產出須掛在 prior/ 底下')
        if not isinstance(source.get('task'),str) or not re.fullmatch(r'[a-f0-9]{32}',source['task']):
            raise ValueError('引用的產出需要完整 Task ID')
        output_path(source.get('path',''))
    parent=payload.get('parent_hypothesis')
    if parent is not None and (not isinstance(parent,str) or not re.fullmatch(r'[a-f0-9]{24}',parent)):
        raise ValueError('parent_hypothesis 格式無效')
    return dict(task_type=kind, hypothesis_id=key, hypothesis=hypothesis, requirement_id=requirement,
                execution_backend=payload['execution_backend'], workspace='topic',
                commands=commands, **({'tool_bindings':bindings} if bindings else {}),
                prerequisites=string_list(payload.get('prerequisites',[]),48,relative),
                expected_artifacts=outputs, acceptance_criteria=rule, conditions=conditions, artifact_inputs=sources,
                resource_budget={'timeout_s':seconds,'device':device,'cpu_alternative':budget.get('cpu_alternative','')},
                checkpoint=checkpoint, parent_hypothesis=parent,
                reconsideration_condition=str(payload.get('reconsideration_condition') or '')[:400])


def numeric(value):
    return type(value) is int or type(value) is float and math.isfinite(value)


def get(c, task_id):
    row=c.execute('SELECT body FROM tasks117 WHERE id=?',(task_id,)).fetchone()
    return json.loads(row[0]) if row else None


def save(c, task):
    assert task['status'] in STATES
    c.execute('INSERT INTO tasks117 VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status,body=excluded.body',
              (task['id'],task['owner'],task['topic'],task['fingerprint'],task['status'],encode(task)))


def list_items(c, topic, owner=None, limit=30):
    sql='SELECT body FROM tasks117 WHERE topic=?'
    params=(topic,)
    if owner is not None:
        sql+=' AND owner=?'
        params+=(owner,)
    return [json.loads(raw) for (raw,) in c.execute(sql+' ORDER BY rowid DESC LIMIT ?',(*params,limit))]


def hypotheses(c, topic):
    return [json.loads(raw) for (raw,) in c.execute(
        'SELECT body FROM hypotheses117 WHERE topic=? ORDER BY rowid DESC LIMIT 80',(topic,))]


def track_hypothesis(c, task, final=False):
    spec=task['spec']
    row=c.execute('SELECT body FROM hypotheses117 WHERE id=?',(spec['hypothesis_id'],)).fetchone()
    model=json.loads(row[0]) if row else dict(hypothesis_id=spec['hypothesis_id'],description=spec['hypothesis'],
        parent_hypothesis=spec['parent_hypothesis'],supporting_evidence=[],contradictory_evidence=[],
        experiment_ids=[],tested_conditions=[],status='PROPOSED',decision='',
        reconsideration_condition=spec['reconsideration_condition'])
    if task['id'] not in model['experiment_ids']:
        model['experiment_ids'].append(task['id'])
    if final:
        facts=task.get('validation') or {}
        if not any(entry['task']==task['id'] for entry in model['tested_conditions']):
            model['tested_conditions'].append({'task':task['id'],'conditions':spec['conditions']})
            outcome=facts.get('hypothesis_outcome')
            slot={'SUPPORTED':'supporting_evidence','NOT_SUPPORTED':'contradictory_evidence'}.get(outcome)
            if slot:
                model[slot].append(task['id'])
            model['status']=outcome or 'INCONCLUSIVE'
            model['decision']=facts.get('summary',task.get('note',''))
    elif task['status']=='RUNNING':
        model['status']='TESTING'
    c.execute('INSERT INTO hypotheses117 VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body',
              (model['hypothesis_id'],task['topic'],encode(model)))


def enqueue(c, owner, spec, changes, inputs, settings, *, revalidation=None):
    if spec.get('parent_hypothesis') and not c.execute('SELECT 1 FROM hypotheses117 WHERE topic=? AND id=?',
                                                      (owner['topic'],spec['parent_hypothesis'])).fetchone():
        raise ValueError('父假設必須屬於目前主題')
    if spec['task_type']=='independent_acceptance':
        used=set()
        for previous in list_items(c,owner['topic'],limit=10000):
            if previous['spec']['task_type']!='independent_acceptance':
                used.update(previous['spec']['conditions'].get('seeds',[]))
        paired=(owner.get('takeover12') or {}).get('paired') or {}
        first,last=paired.get('seed_start'),paired.get('seed_end')
        if type(first) is int and type(last) is int and 0<=last-first<=5000:
            used.update(range(first,last+1))
        if used.intersection(spec['conditions'].get('seeds',[])):
            raise ValueError('獨立驗收種子與開發實驗重疊')
    condition=fingerprint([spec['hypothesis_id'],spec['task_type'],spec['conditions'],inputs])
    # Source script tweaks alone don't turn an already tested hypothesis into
    # a different experiment with the same inputs and declared conditions.
    if owner.get('assistant118') or spec['task_type'] not in ('training','evaluation','paired_comparison','independent_acceptance'):
        condition=fingerprint([condition,spec['commands'],changes])
    if revalidation:
        condition=fingerprint([condition,revalidation['branch'],revalidation['head']])
    existing=c.execute('SELECT body FROM tasks117 WHERE topic=? AND fingerprint=?',(owner['topic'],condition)).fetchone()
    if existing:
        previous=json.loads(existing[0])
        raise ValueError(f"相同假設與條件已登記（{previous['id'][:8]}），請改用有新證據或明確變因的條件")
    # Identical runtime failures are also checked per failure signature below.
    task=dict(id=uuid.uuid4().hex,owner=owner['id'],topic=owner['topic'],parent=owner.get('task117'),
              fingerprint=condition,status='READY',spec=spec,changes=changes,inputs=inputs,
              created=time.time(),attempt=0,events=[{'state':'PLANNING','at':time.time()},{'state':'READY','at':time.time()}])
    if revalidation:
        task['delivery_base']=revalidation
    save(c,task)
    track_hypothesis(c,task)
    return task


def atomic(path, value):
    temp=path.with_suffix('.'+uuid.uuid4().hex+'.tmp')
    temp.write_text(encode(value), encoding='utf-8')
    os.replace(temp,path)


def read_json(path, default=None):
    try:
        if path.stat().st_size<=4_000_000:
            return json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError,RecursionError):
        pass
    return default


def task_dir(root, task_id):
    if not re.fullmatch('[a-f0-9]{32}',task_id):
        raise ValueError('Task ID 無效')
    return Path(root)/'research117'/task_id


def path_hash(path):
    h=hashlib.sha256()
    with ws.secure_open(path) as source:
        for bit in iter(lambda:source.read(1024*1024),b''):
            h.update(bit)
    return h.hexdigest()


def progress_line(line, previous):
    match=PROGRESS.fullmatch(line.strip())
    if not match:
        return previous
    try:
        value=json.loads(match[1])
        metric=text(value['metric'],32)
        current,total=value['current'],value.get('total')
        if type(current) is not int or current<0 or total is not None and (type(total) is not int or not 0<total>=current):
            return previous
        if previous and previous['metric']==metric and current<previous['current']:
            return previous
        return dict(metric=metric,current=current,total=total)
    except (ValueError,TypeError,KeyError):
        return previous


def transition(task, status, note=''):
    if task['status']!=status and (not task['events'] or task['events'][-1]['state']!=status):
        task['events'].append({'state':status,'at':time.time()})
    task.update(status=status,note=note)


def features(value, fields):
    types={'number':numeric,'integer':lambda x:type(x) is int,'string':lambda x:isinstance(x,str),
           'boolean':lambda x:type(x) is bool,'array':lambda x:isinstance(x,list),'object':lambda x:isinstance(x,dict)}
    return isinstance(value,dict) and all(types[kind](value.get(key)) for key,kind in fields.items())


def validated_path(base,name):
    if not isinstance(name,str):
        return None
    output_path(name)
    candidate=base/name
    if not candidate.is_file() or candidate.is_symlink() or candidate.resolve()!=base.resolve()/name:
        return None
    if not 0<candidate.stat().st_size<=ws.PROJECT_LIMIT:
        return None
    return candidate


def validate_evidence(work, run, spec, steps, originals, input_hashes, measured):
    proof={'checks':{},'artifacts':{},'details':{},'hypothesis_outcome':'INCONCLUSIVE'}
    checks=proof['checks']
    checks['processes']=len(steps)==len(spec['commands']) and all(
        s.get('pid',0)>0 and s.get('exit')==0 and s.get('argv') and
        0<s.get('started_at',0)<=s.get('ended_at',0) and
        all((run/s['logs'][k]).is_file() for k in ('stdout','stderr'))
        for s in steps)
    if originals:
        checks['originals_unchanged']=all(Path(path).is_file() and path_hash(Path(path))==digest
                                          for path,digest in originals.items())
    for name in spec['expected_artifacts']:
        path=validated_path(work,name)
        if path:
            proof['artifacts'][name]={'sha256':path_hash(path),'bytes':path.stat().st_size}
    checks['artifacts']=len(proof['artifacts'])==len(spec['expected_artifacts'])
    if spec.get('tool_bindings'):
        import tools14
        receipts=[]
        for i,argv in enumerate(spec['commands']):
            if argv[0]!='tool':
                continue
            expected=proof['artifacts'].get(argv[-1],{}).get('sha256')
            observed=None
            if 'factory' in spec['tool_bindings'][argv[1]]:
                observed=read_json(run/f'step-{i+1}.factory.json')
            elif i<len(steps):
                log=run/steps[i]['logs']['stdout']
                for line in log.read_text(encoding='utf-8',errors='replace').splitlines():
                    if line.startswith('DUO_TOOL_RESULT='):
                        try: observed=json.loads(line.split('=',1)[1])
                        except ValueError: pass
            valid=bool(expected and observed=={'tool':argv[1],'output':argv[-1],'sha256':expected,
                       'config_sha256':tools14.digest(spec['tool_bindings'][argv[1]])})
            receipts.append({'step':i+1,'tool':argv[1],'valid':valid,'receipt':observed})
        checks['tool_receipts']=bool(receipts) and all(item['valid'] for item in receipts)
        proof['tool_receipts']=receipts

    def json_at(name):
        return read_json(work/name,{}) if name in proof['artifacts'] else {}
    rules=spec['acceptance_criteria']
    if rule:=rules.get('schema'):
        checks['schema']=features(json_at(rule['artifact']),rule['required'])
    if rule:=rules.get('pairing'):
        report=json_at(rule['artifact'])
        sides=[report.get(name,{}) for name in ('baseline','candidate')] if isinstance(report,dict) else [{},{}]
        expected=spec['conditions']['seeds']
        def valid_side(side):
            return (isinstance(side,dict) and side.get('seeds')==expected
                    and isinstance(side.get('evaluation'),dict) and bool(side['evaluation'])
                    and isinstance(side.get('success'),list) and len(side['success'])==len(expected)
                    and all(type(item) is bool for item in side['success']))
        checks['pairing']=all(valid_side(side) for side in sides) and sides[0]['evaluation']==sides[1]['evaluation']
        if not checks['pairing']:
            proof['details']['pairing']='兩組報告的 seeds、評估設定或逐局成功紀錄不符合配對契約。'
        if checks['pairing']:
            evaluation=spec['conditions'].get('evaluation')
            if evaluation is not None:
                checks['pairing']=sides[0]['evaluation']==evaluation
                if not checks['pairing']:
                    proof['details']['pairing']='實際評估設定與任務登記的設定不一致。'
            for name, side in zip(('baseline_model','candidate_model'),sides):
                if name in rule:
                    model=rule[name]
                    expected_hash=input_hashes.get(model) or proof['artifacts'].get(model,{}).get('sha256')
                    matches=bool(expected_hash and side.get('model_sha256')==expected_hash)
                    checks['pairing'] &= matches
                    if not matches:
                        proof['details']['pairing']='配對報告中的模型雜湊與實際資產不符。'
        if checks['pairing']:
            baseline,candidate=[sum(side['success']) for side in sides]
            proof['paired']={'baseline_success':baseline,'candidate_success':candidate,'count':len(expected),
                             'delta':candidate-baseline,
                             'baseline_success_rate':baseline/len(expected),
                             'candidate_success_rate':candidate/len(expected),
                             'delta_percentage_points':(candidate-baseline)*100/len(expected),
                             'candidate_only':sum(new and not old for old,new in zip(sides[0]['success'],sides[1]['success'])),
                             'baseline_only':sum(old and not new for old,new in zip(sides[0]['success'],sides[1]['success']))}
    if rule:=rules.get('model_load'):
        report=json_at(rule['artifact'])
        model=proof['artifacts'].get(rule['model'])
        checks['model_load']=bool(model and isinstance(report,dict) and report.get('loaded') is True and
                                  report.get('sha256')==model['sha256'] and len(steps)>=2)
    if rule:=rules.get('training'):
        report=json_at(rule['artifact'])
        model=proof['artifacts'].get(rule['model'])
        base_hash=report.get('base_sha256') if isinstance(report,dict) else None
        steps_count=report.get('steps') if isinstance(report,dict) else None
        lineage={
            '候選模型檔案':bool(model),
            '初始權重雜湊':base_hash in input_hashes.values(),
            '候選雜湊與訓練紀錄':bool(model and isinstance(report,dict) and
                model['sha256'] not in input_hashes.values() and report.get('checkpoint_sha256')==model['sha256']),
            '訓練 seeds':isinstance(report,dict) and report.get('seeds')==spec['conditions']['seeds'],
            '紀錄及程序回報的訓練進度':bool(type(steps_count) is int and steps_count>0 and measured
                and measured['metric'] in ('steps','epochs','episodes') and measured['current']>0),
        }
        checks['training_lineage']=all(lineage.values())
        if not checks['training_lineage']:
            proof['details']['training_lineage']='未確認項目：'+'、'.join(key for key,ok in lineage.items() if not ok)+'。'
    method_verified=all(checks.values())
    if rule:=rules.get('metric'):
        import operator
        compare={'>=':operator.ge,'<=':operator.le,'==':operator.eq,'>':operator.gt,'<':operator.lt}[rule['op']]
        data=json_at(rule['artifact'])
        value=data.get(rule['key']) if isinstance(data,dict) else None
        if rules.get('pairing'):
            value=(proof.get('paired') or {}).get(rule['key'])
        paired_count=rules.get('pairing') and rule['key'] in (
            'candidate_success','baseline_success','delta','candidate_only','baseline_only','count')
        fractional_count=paired_count and rule['value']%1
        checks['metric']=not fractional_count and numeric(value) and compare(value,rule['value'])
        if fractional_count:
            proof['details']['metric']='舊任務以局數比小數門檻，請改用成功率欄位重新驗證。'
        if not numeric(value):
            proof['details']['metric']=('配對驗證未通過，無法計算可信的比較指標。'
                if rules.get('pairing') and not checks['pairing'] else '驗證資料缺少指定的數值欄位。')
        if numeric(value):
            proof['metric']={'key':rule['key'],'actual':value,'threshold':rule['value'],'op':rule['op']}
            if method_verified:
                proof['hypothesis_outcome']='SUPPORTED' if checks['metric'] else 'NOT_SUPPORTED'
    proof['valid']=all(checks.values())
    proof['summary']='實測證據符合本輪任務條件' if proof['valid'] else '未通過：'+ '、'.join(k for k,v in checks.items() if not v)
    return proof


def file_identity(entries, names):
    return {name:path_hash(entries[name]) for name in names}


def input_identity(owner,spec,changes=None):
    _,entries,_=task_entries(owner,spec)
    generated=set(changes or {})
    protected=set(spec['acceptance_criteria']['protect'])
    if protected.intersection(generated):
        raise ValueError('不可變更受保護原始檔案：'+'、'.join(sorted(protected.intersection(generated))))
    # A generated prerequisite is materialized in the isolated snapshot.
    # Keep hashing the original when the candidate replaces an existing file.
    raw_prereqs=set(spec['prerequisites']).difference(generated.difference(entries))
    names=set()
    for item in raw_prereqs:
        clean = item.rstrip('/')
        if clean in entries:
            names.add(clean)
        else:
            prefix_dir = clean + '/'
            matched = [k for k in entries if k.startswith(prefix_dir)]
            if matched:
                names.update(matched)
            else:
                names.add(item)
    if any(argv[0]=='python' for argv in spec['commands']):
        names.update(name for name in entries if ws.kind(name)=='model')
    names.update(argv[1] for argv in spec['commands'] if argv[0]=='python' and argv[1]!='-m' and argv[1] in entries)
    names.update(argv[2] for argv in spec['commands'] if argv[0]=='tool' and len(argv)==4 and not argv[2].startswith('out/') and argv[2] not in generated.difference(entries))
    names.update(protected)
    assistant=owner.get('assistant118') or {}
    if assistant.get('adaptive'):
        unknown={argv[1] for argv in spec['commands'] if argv[0]=='python' and argv[1]!='-m'}.difference(entries,generated)
        if unknown:
            raise ValueError('驗證入口需要工作區原檔或 changes 中的候選檔：'+'、'.join(sorted(unknown)))
    if missing:=names.difference(entries):
        raise execution11.Blocked('工作區缺少必要檔案：'+ '、'.join(sorted(missing)),'prerequisites')
    return file_identity(entries,sorted(names))


def workspace(owner):
    import research11
    cfg=research11.config_for(owner)
    entries,_,mount=ws.collect(owner['topic'],cfg)
    return cfg,entries,mount


def task_entries(owner,spec):
    import studio
    cfg,entries,mount=workspace(owner)
    with studio.db() as c:
        for alias, source in spec.get('artifact_inputs',{}).items():
            parent=get(c,source['task'])
            name=source['path']
            proof=(parent.get('validation') or {}).get('artifacts',{}).get(name) if parent else None
            if alias in entries or not parent or parent['topic']!=owner['topic'] or parent['status']!='ACCEPTED' or not proof:
                raise execution11.Blocked('找不到同主題已驗證的產出：'+alias,'artifact')
            path=validated_path(task_dir(studio.ROOT,parent['id'])/'workspace',name)
            if not path or path_hash(path)!=proof['sha256']:
                raise execution11.Blocked('產出已變更或遺失：'+alias,'artifact')
            entries[alias]=path
    return cfg,entries,mount


def stage_snapshot(root, owner, task):
    spec=task['spec']
    cfg,entries,mount=task_entries(owner,spec)
    if cfg['action']=='analysis' and spec['task_type']!='analysis':
        raise execution11.Blocked('目前工作區設定為唯讀分析','analysis_only')
    generated=bool(task['changes'])
    tools_only=all(argv[0]=='tool' for argv in spec['commands'])
    if spec.get('tool_bindings'):
        import tools14
        if tools14.resolve_commands(root,owner['topic'],spec['commands'])!=spec['tool_bindings']:
            raise execution11.Blocked('工具註冊版本已變更，請重新規劃','tool-version')
    if tools_only and not generated:
        entries={name:path for name,path in entries.items() if name in task['inputs']}
    if tools_only and any(not name.endswith('.json') for name in task['changes']):
        raise execution11.Blocked('純工具任務只能生成 JSON 資料，程式變更需要 Docker 實測','tool-scope')
    assistant=owner.get('assistant118') or {}
    if generated and assistant.get('adaptive') and 'delivery_base' not in task:
        import delivery120

        delivery120.capture(task,cfg,mount)
    if task.get('delivery_base',{}).get('head'):
        import delivery120

        if cfg.get('delivery_branch')!=task['delivery_base']['branch']:
            raise ValueError('交付分支的授權設定已更新')
        delivery120.verify_base(task,mount)
        _,entries,_=task_entries(owner,spec)
    if generated and spec['execution_backend']=='native':
        raise execution11.Blocked('模型產生或修改的程式需要隔離 Docker','backend')
    cfg=dict(cfg)
    if generated:
        cfg['backend']='docker'
    elif spec['execution_backend']=='native' or cfg['backend']=='native' and spec['execution_backend']=='auto':
        if not cfg.get('trusted') or not mount:
            raise execution11.Blocked('本機 Python 需要使用者信任的已存在專案','trust')
        cfg['backend']='native'
    else:
        # An automatic model plan cannot elevate itself to native execution.
        cfg['backend']='docker'
    cfg['timeout']=min(cfg['timeout'],spec['resource_budget']['timeout_s'])
    cfg['gpu']=spec['resource_budget']['device']
    folder=task_dir(root,task['id'])
    work=folder/'workspace'
    folder.mkdir(parents=True,mode=0o700,exist_ok=True)
    manifest=folder/'inputs.json'
    reused=work.exists()
    if reused and not manifest.is_file():
        raise execution11.Blocked('上次建立的工作副本不完整，請檢查工作副本後重提新方案','snapshot')
    if not reused:
        fingerprints=ws.make_snapshot(entries,work)
        if any(fingerprints.get(n)!=digest for n,digest in task['inputs'].items()):
            raise execution11.Blocked('登記後輸入檔案已變更，請重新規劃','provenance')
        for name in task['changes']:
            if name in spec['acceptance_criteria']['protect'] or name in task['inputs'] and ws.kind(name)=='model':
                raise execution11.Blocked('任務變更受保護原始檔：'+name,'provenance')
        diff=[]
        for name,body in task['changes'].items():
            target=work/name
            if owner.get('assistant118'):
                from difflib import unified_diff
                old=ws.read_text(target,12000) if target.is_file() else ''
                diff.extend(list(unified_diff(old.splitlines(True),body[:12000].splitlines(True),name,name))[:150])
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text(body,encoding='utf-8',newline='')
        if owner.get('assistant118'):
            atomic(folder/'review-diff.json',''.join(diff)[:12000])
        atomic(manifest,fingerprints)
    fingerprints=read_json(manifest,{})
    protection={str(entries[n]):task['inputs'][n] for n in task['inputs']
                if n in entries and (ws.kind(n)=='model' or n in spec['acceptance_criteria']['protect'])}
    project_entries={n:work/n for n in fingerprints if (work/n).is_file()}
    project_entries.update({n:work/n for n in task['changes']})
    py_entries = {argv[1] for argv in spec['commands'] if argv[0]=='python' and argv[1]!='-m'}
    uses_test_runner = any(argv[0]=='python' and argv[1]=='-m' for argv in spec['commands'])
    task_scope = (py_entries | set(task['changes'])) if (py_entries and not uses_test_runner) else None
    profile=(execution11.identify(project_entries,{**cfg,'entry':''},scope=task_scope) if project_entries else
             dict(prefix='',family='python',requirements=[],modules=[]))
    for argv in spec['commands']:
        if argv[0]=='tool' or argv[1]=='-m':
            continue
        name=argv[1]
        if name not in project_entries:
            raise execution11.Blocked('找不到可執行入口：'+name,'entry')
        if cfg['backend']=='native' and (name not in entries or not entries[name].is_relative_to(mount)):
            raise execution11.Blocked('本機執行入口須來自信任的專案目錄','trust')
    (work/'out').mkdir(exist_ok=True)
    if task.get('delivery_base',{}).get('head'):
        import delivery120

        delivery120.verify_base(task,mount)
    revision={
        'task':task['id'],
        'base_commit':task.get('delivery_base',{}).get('head'),
        'base_branch':task.get('delivery_base',{}).get('branch'),
        'inputs_sha256':fingerprint(fingerprints),
        'spec_sha256':fingerprint(spec),
        'candidate_files':{name:hashlib.sha256(body.encode('utf-8')).hexdigest()
                           for name,body in task['changes'].items()},
    }
    revision['sha256']=fingerprint(revision)
    if task.get('revision') and task['revision']!=revision:
        raise execution11.Blocked('執行副本的版本已變更，需要建立新驗收','provenance')
    if reused:
        verify_snapshot(work,fingerprints,revision,spec)
    task['revision']=revision
    return dict(cfg=cfg,profile=profile,generated=generated,originals=protection,
                inputs=fingerprints,mount=str(mount) if mount else None,revision=revision,
                tool_root=str(Path(root).resolve()),tool_topic=owner['topic'])


def launch(root, owner, task):
    folder=task_dir(root,task['id'])
    next_attempt=task['attempt']+1
    run=folder/f"attempt-{next_attempt}"
    if run.is_dir():
        task['attempt']=next_attempt
        live=read_json(run/'live.json',{})
        request=read_json(run/'request.json',{})
        if request.get('revision'):
            task['revision']=request['revision']
        if request.get('transport') in ('herdr','orca'):
            task['terminal']='duo-r-'+task['id'][:18]+'-'+str(next_attempt)
        task['launched_at']=live.get('heartbeat',0)
        transition(task,'RUNNING','接回已保留的執行紀錄')
        return
    import herdr14
    external=herdr14.enabled()
    transport=os.environ.get('DUO_RUNTIME','local')
    workspace=None
    if external:
        ready=herdr14.runtime_ready()
        if transport=='orca':
            _,workspace=ready
    bundle=stage_snapshot(root,owner,task)
    bundle['transport']=transport
    if workspace:
        bundle['transport_workspace']=workspace
    task['attempt']=next_attempt
    run.mkdir(mode=0o700)
    atomic(run/'request.json',{**bundle,'spec':task['spec'],'attempt':task['attempt'],
                               'previous_steps':task.get('completed_steps',[]),'resume':task.get('resume',False),
                               'checkpoint_sha256':task.get('checkpoint_sha256')})
    # Logs and state are outside the snapshot mounted into Docker. A lease is
    # written before spawn, so a crash cannot blindly launch the same attempt.
    transition(task,'RUNNING')
    task['launched_at']=time.time()
    atomic(run/'live.json',{'status':'RUNNING','heartbeat':time.time(),'stage':'starting'})
    if external:
        name='duo-r-'+task['id'][:18]+'-'+str(next_attempt)
        task['terminal']=name
        herdr14.start_once(run,name,[sys.executable,str(Path(__file__).resolve()),str(run.resolve())],
                           transport=transport,workspace=workspace)
        return
    options=({'creationflags':subprocess.CREATE_NEW_PROCESS_GROUP|subprocess.DETACHED_PROCESS}
             if os.name=='nt' else {'start_new_session':True})
    with (run/'supervisor.log').open('ab') as log:
        try:
            process=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),str(run.resolve())],
                                     stdin=subprocess.DEVNULL,stdout=log,stderr=log,**options)
        except OSError as error:
            transition(task,'BLOCKED',f'啟動本機執行器失敗：{error}')
            atomic(run/'live.json',{'status':'BLOCKED','heartbeat':time.time(),'note':task['note']})
            return
    task['supervisor_pid']=process.pid
    threading.Thread(target=process.wait,daemon=True).start()


def supervise(run):
    request=read_json(run/'request.json')
    work=run.parent/'workspace'
    try:
        (run/'claimed').mkdir()  # An attempt may be picked up by at most one process.
    except FileExistsError:
        return
    spec=request['spec']
    state={'status':'RUNNING','heartbeat':time.time(),'stage':'preflight','supervisor_pid':os.getpid()}
    state['events']=[]
    completed=[]
    prior=request.get('previous_steps',[])
    # Command evidence belongs in the same run directory for validation.
    if prior:
        for item in prior:
            for name in item['logs'].values():
                shutil.copyfile(run.parent/item['attempt_dir']/name,run/name)
        completed=list(prior)
    measured=None
    state_lock=threading.Lock()
    done=threading.Event()
    def update(**fields):
        with state_lock:
            now=time.time()
            status=fields.get('status')
            if status and status!=state['status']:
                state['events'].append({'state':status,'at':now})
            state.update(heartbeat=now,**fields)
            atomic(run/'live.json',state)
    def pulse():
        while not done.wait(5):
            update()
    threading.Thread(target=pulse,daemon=True).start()
    def observe(line):
        nonlocal measured
        measured=progress_line(line,measured)
        if request.get('transport') in ('herdr','orca'):
            print(str(line)[:4000],flush=True)
    def final(status,note='',**fields):
        update(status=status,stage='finished',note=note,steps=completed,experiment=measured,**fields)
    try:
        update()
        revision=request.get('revision')
        if revision:
            verify_snapshot(work,request['inputs'],revision,spec)
        cfg=request['cfg']
        has_python=any(argv[0]=='python' for argv in spec['commands'])
        env=(execution11.choose({},Path(request['mount']) if request.get('mount') else None,cfg,request['profile'],work,generated=request['generated'])
             if has_python else {'backend':'tool','gpu':False})
        update(backend=env['backend'],gpu=env['gpu'],environment=env,stage='executing')
        deadline=time.monotonic()+cfg['timeout']
        for index in range(len(completed),len(spec['commands'])):
            if (run/'pause').exists():
                raise InterruptedError('使用者暫停')
            seconds=math.ceil(deadline-time.monotonic())
            if seconds<=0:
                raise TimeoutError('用完本次任務的執行時間預算')
            argv=list(spec['commands'][index])
            if request.get('resume') and index==len(prior):
                checkpoint=spec['checkpoint']
                checkpoint_file=validated_path(work,checkpoint['path'])
                if not checkpoint_file or path_hash(checkpoint_file)!=request.get('checkpoint_sha256'):
                    raise execution11.Blocked('checkpoint 缺少或內容已變更','checkpoint')
                argv.extend(arg.replace('{checkpoint}',checkpoint['path']) for arg in checkpoint['resume_args'])
            logfile=run/f"step-{index+1}.log"
            step_env=env
            entry,args=argv[1],argv[2:]
            bound=None
            if argv[0]=='tool':
                import tools14
                bindings=tools14.resolve_commands(request['tool_root'],request['tool_topic'],spec['commands'])
                if bindings!=spec['tool_bindings']:
                    raise execution11.Blocked('工具核准已變更，停止執行','tool-version')
                bound=bindings[argv[1]]
                step_env={'backend':'tool','python':sys.executable,'gpu':False}
                entry=str(Path(tools14.__file__).resolve())
                args=[tools14.encode(bound),*argv]
            publish=lambda line,elapsed:update(log=line,elapsed=elapsed,experiment=measured)
            cancel=lambda:(run/'pause').exists()
            spawned=lambda meta:update(program=meta,step=index+1)
            if bound and 'factory' in bound:
                import factory14
                source=tools14.safe_input(work,argv[2])
                if source.stat().st_size>factory14.MAX_INPUT:
                    raise ValueError('工具輸入超過 2 MiB')
                isolated=run/f'step-{index+1}.factory-work'
                update(backend='factory',gpu=False,stage='executing')
                proc,result=factory14.execute(bound,source.read_bytes(),isolated,seconds,
                    publish=publish,cancel=cancel,observe=observe,spawned=spawned)
                for channel,name in list(proc['logs'].items()):
                    suffix={'combined':'.log','stdout':'.stdout.log','stderr':'.stderr.log'}[channel]
                    dest=f'step-{index+1}'+suffix
                    shutil.copyfile(isolated/name,run/dest)
                    proc['logs'][channel]=dest
                if proc['exit']==0:
                    sha=tools14.write_output(work,argv[-1],result)
                    atomic(run/f'step-{index+1}.factory.json',
                           {'tool':argv[1],'output':argv[-1],'sha256':sha,'config_sha256':tools14.digest(bound)})
            else:
                proc=execution11.run(step_env,{**cfg,'timeout':seconds},work,'',entry,args,logfile,
                    publish,cancel,observe=observe,spawned=spawned)
            completed.append({**proc,'attempt_dir':run.name})
            if proc['exit']!=0:
                final('FAILED','程式執行失敗，已保留 stdout、stderr 與退出碼')
                return
        update(status='VALIDATING',stage='validation')
        proof=validate_evidence(work,run,spec,completed,request['originals'],request['inputs'],measured)
        if revision:
            proof['revision']=revision
            proof['checks']['candidate_unchanged']=candidate_matches(work,revision)
            if not proof['checks']['candidate_unchanged']:
                proof.update(valid=False,summary='候選程式在驗收過程中變更，結果失效')
        final('ACCEPTED' if proof['valid'] else 'FAILED',proof['summary'],validation=proof)
    except (execution11.Blocked,InterruptedError,TimeoutError,OSError,ValueError) as error:
        kind='PAUSED' if isinstance(error,InterruptedError) else 'BLOCKED'
        interrupted=read_json(run/f"step-{len(completed)+1}.execution.json")
        checkpoint_file=validated_path(work,spec['checkpoint']['path']) if spec.get('checkpoint') else None
        final(kind,str(error),interrupted=interrupted,
              checkpoint_sha256=path_hash(checkpoint_file) if checkpoint_file else None)
    except Exception as error:
        final('FAILED',f'執行器錯誤：{type(error).__name__} · {error}')
    finally:
        done.set()


def changed_snapshot_path(work, expected):
    root=work.resolve()
    for name,digest in expected.items():
        path=root/name
        if not path.is_file() or path.is_symlink() or path.resolve()!=path or path_hash(path)!=digest:
            return name
    return None


def verify_snapshot(work, inputs, revision, spec):
    if fingerprint(inputs)!=revision['inputs_sha256'] or fingerprint(spec)!=revision['spec_sha256']:
        raise execution11.Blocked('驗收規格或輸入清單已變更，需要建立新驗收','provenance')
    if changed:=changed_snapshot_path(work,{**inputs,**revision['candidate_files']}):
        raise execution11.Blocked('驗收副本的檔案已變更：'+changed+'。需要建立新驗收。','provenance')


def candidate_matches(work, revision):
    return changed_snapshot_path(work,revision['candidate_files']) is None


if __name__=='__main__':
    supervise(Path(sys.argv[1]))
