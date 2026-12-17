"""Idempotent, no-model data collection submitted to the existing Duo job queue."""
import re

import agent9
import agent118
import controller117
import project116
import research117
import studio
import sync114
import tools14


def enqueue(topic, tool, slot):
    if not isinstance(topic,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,119}',topic):
        raise ValueError('主題識別碼無效')
    if not isinstance(tool,str) or not tools14.RECIPE_ID.fullmatch(tool):
        raise ValueError('只允許已核准 fetch recipe')
    if not isinstance(slot,str) or not re.fullmatch(r'[0-9A-Za-z_-]{1,40}',slot):
        raise ValueError('slot 需使用固定週期 ID，如 20261217T19')
    key=research117.fingerprint([topic,tool,slot])
    with studio.db() as c:
        c.execute('BEGIN IMMEDIATE')
        existing=c.execute("SELECT body FROM agent9 WHERE json_extract(body,'$.collection14')=?",(key,)).fetchone()
        if existing:
            import json
            return agent9.view(json.loads(existing[0]))
        if tool not in tools14.approved(studio.ROOT,topic):
            raise ValueError('此主題沒有已核准的資料來源')
        active=c.execute("SELECT 1 FROM agent9 WHERE json_extract(body,'$.topic')=? AND state IN ('queued','busy','waiting','waiting_user','pausing','stopping') LIMIT 1",(topic,)).fetchone()
        if active:
            raise ValueError('主題已有工作，請待完成再收集')
        goal='定時收集 '+tool+' · '+slot
        record=agent9.start({'topic':topic,'goal':goal,'mode':'agent','profile':'standard','managed':True,'prefer':'o'})
        record.update(managed11=True,general112=True,execution117=True,profile='auto',
                      collection14=key,assistant118=agent118.start(True))
        title='定時收集 '+tool
        requirement=next((item for item in controller117.project(c,topic)['items'] if item['title']==title),None)
        if not requirement:
            project116.change(c,topic,{'action':'acceptance-add','title':title})
            requirement=next(item for item in controller117.project(c,topic)['items'] if item['title']==title)
        commands=[['tool',tool,'out/data.json']]
        plan={'action':'plan','reason':'固定已核准唯讀端點','instructions':'固定端點收集 JSON',
              'verify':'實測 JSON 收據與筆數','target_files':[],'verify_commands':commands}
        agent118.decision(record,plan,plan['reason'])
        payload={'task_type':'data_preparation','hypothesis':title,'requirement_id':requirement['requirement_id'],
                 'workspace':'topic','execution_backend':'auto','commands':commands,'prerequisites':[],
                 'expected_artifacts':['out/data.json'],
                 'acceptance_criteria':{'schema':{'artifact':'out/data.json','required':{'count':'integer','records':'array','source':'string','body_sha256':'string'}}},
                 'conditions':{'slot':slot},'resource_budget':{'timeout_s':60,'device':'cpu'}}
        spec=research117.make_spec(record,payload,{requirement['requirement_id']},research117.config(studio.ROOT))
        task=research117.enqueue(c,record,spec,{}, {},research117.config(studio.ROOT))
        record.update(phase='execution117',task117=task['id'],state='queued',experiment117=controller117.display(task))
        sync114.seed(c,topic,goal,title)
        agent9.event(record,'已排入定時收集','不需要模型呼叫 · '+task['id'][:8])
        agent9.save(c,record)
    agent9.wake.set()
    return agent9.view(record)


def summarize(owner,task):
    """Compare actual validated snapshots, not model-written conclusions."""
    proof=task['validation']['artifacts']['out/data.json']
    path=research117.validated_path(research117.task_dir(studio.ROOT,task['id'])/'workspace','out/data.json')
    if not path or research117.path_hash(path)!=proof['sha256']:
        raise ValueError('已驗證資料檔案遺失或改變')
    data=research117.read_json(path)
    if not isinstance(data,dict) or not isinstance(data.get('records'),list) or data.get('count')!=len(data['records']):
        raise ValueError('資料陣列及筆數不一致')
    key=task['spec']['commands'][0][1]
    current=research117.fingerprint(data['records'])
    with studio.db() as c:
        rows=c.execute("""SELECT body FROM agent9 WHERE json_extract(body,'$.topic')=?
                      AND json_extract(body,'$.collection_result.tool')=? AND state='done'
                      AND id<>? ORDER BY rowid DESC LIMIT 1""",(owner['topic'],key,owner['id'])).fetchone()
        import json
        previous=json.loads(rows[0])['collection_result'] if rows else None
    changed=not previous or previous['records_sha256']!=current
    result={'tool':key,'count':data['count'],'records_sha256':current,'changed':changed,
            'previous_count':previous['count'] if previous else None,'previous_task':previous['task'] if previous else None,
            'task':task['id']}
    owner['collection_result']=result
    return ('已收集 '+str(result['count'])+' 筆；'+('首次存檔' if not previous else '內容有變化' if changed else '內容無變化'))
