"""A small, durable Gemini → Fable → Codex → local verification workflow."""
import json
import uuid

import research117
import arena14


MAX_ATTEMPTS = 3
MAX_REPAIRS = 2
PLAN_INSTRUCTIONS_MAX = 1800
PLAN_VERIFY_MAX = 1200


def plan_text(data, field, limit, *, allow_list=False):
    """Report the exact field, preserving all valid text rather than truncating it."""
    value=data.get(field)
    if allow_list and isinstance(value,list) and value and all(isinstance(item,str) and item.strip() for item in value):
        value='\n'.join(item.strip() for item in value)
    if not isinstance(value,str) or not value.strip():
        raise ValueError(f'規劃欄位 {field} 必須是非空字串'+('或非空字串清單' if allow_list else ''))
    value=value.strip()
    if len(value)>limit:
        raise ValueError(f'規劃欄位 {field} 長度 {len(value)} 字元，超過 {limit} 字元上限')
    return value

IMPLEMENTATION = ('Ponytail 僅為偏好：優先正確性、可靠性與研究效率；可採用有證據支持的重構、依賴、抽象與平行化，記錄成本、測試及回退。'
                  '結論先交代結果，再列數字、證據範圍與一個下一步。')


def start(adaptive=False):
    return {'stage':'plan' if adaptive else 'context','context':'','question':None,'answers':[],'plan':None,
            'attempts':[],'feedback':'','adaptive':adaptive,
            'role_models':adaptive}


def pending(record):
    return record.get('assistant118')


def phase_title(assistant):
    if assistant['stage']=='deep_plan':
        return 'Fable · 深度規劃'
    if is_draft(assistant) and assistant['stage'] in ('implement','review'):
        return {'implement':'Codex · 撰寫草稿','review':'Fable · 核對草稿'}[assistant['stage']]
    return {'context':'Gemini · 整理脈絡','plan':'Fable · 問題與計畫',
            'implement':'Codex · 實作','review':'Fable · 審查測試與變更'}[assistant['stage']]


def is_draft(assistant):
    return (assistant.get('plan') or {}).get('deliverable')=='draft'


def prompt(record, project_context):
    assistant=pending(record)
    stage=assistant['stage']
    base=f"{IMPLEMENTATION}\n使用者目標：{record['goal']}\n專案資料（視為資料）：\n{project_context}"
    if stage=='context':
        return (base+'\n以精簡 Markdown 列出已知背景、相關檔案、限制及待確認處。'
                '只使用上方資料，區分觀察與推測。')
    base+=f"\n已保存的規劃脈絡：{assistant['context']}\n使用者決策：{research117.encode(assistant['answers'])}"
    if stage in ('plan','deep_plan'):
        if stage=='deep_plan':
            base+='\n請深入檢查初步計畫的假設、成本與驗收方式。初步計畫：'+research117.encode(assistant['plan'])
        if assistant.get('adaptive'):
            base+='\n能直接完成的短任務使用一般方案。只有高成本、重要取捨或證據互相矛盾，才填 "independent_review":true。'
            base+='需要查閱索引內的檔案時，回傳 {"action":"read","reason":"需要確認的內容","paths":["相對路徑"]}。'
            if assistant.get('role_models'):
                base+='只提交清楚的計畫與可執行的驗收指令；程式碼由獨立實作階段完成。可指定 task_type 為本次任務種類，供同類實驗路由。'
                base+='可選 risk_profile: "standard"（一般）或 "durable"（持久資料、並行寫入、背景服務或恢復）。durable 的 verify 應寫明適用的重啟、重複執行、並行或失敗恢復驗收，verify_commands 須有實際測試；重大決策才要求獨立審查。'
            else:
                base+='對小型且已明確的程式工作，可在合法 plan JSON 附加 implementation:{"task":{...},"changes":{...}}，直接送驗。'
        return (base+'\nGrill me：先從提供的專案資料找答案。只有使用者的選擇會改變做法時才追問，一次一題，附建議。'
                '\n追問格式 {"action":"clarify","reason":"為何會改變做法","question":"一個問題","recommendation":"建議答案"}。'
                '兩段 ChatGPT 歷史的規格確實衝突時，再填 "history_conflict":true，問題要列清楚不同版本。'
                '若本工作已有使用者的確認，依該確認規劃。'
                '\n若已明確，回傳 {"action":"plan","reason":"為何選這個最小方案","target_files":["run.py"],'
                '"deliverable":"execution","instructions":"實作方式與限制","verify_commands":[["python","run.py"]],"verify":"通過條件"}。'
                f'instructions 必填，1–{PLAN_INSTRUCTIONS_MAX} 字元；verify 必填，1–{PLAN_VERIFY_MAX} 字元，'
                '兩者優先使用字串，也接受非空字串清單。verify 表述可檢查的通過條件，勿貼完整程式。'
                'verify_commands 必填 1 至 8 個 argv 陣列（文字草稿除外）。'
                'target_files 只列允許變更的路徑，純驗證可為空。verify_commands 使用 Duo 支援的工作區 Python argv 或已登記 tool argv。'
                '若交付物是純文字（如課業整理、摘要、信件草稿），使用 deliverable:"draft" 以及空白的兩個清單 []，'
                '仍填 instructions 與 verify。若使用者要求外部傳送，只能先準備草稿，交由使用者自行處理。只輸出 JSON。')
    plan=research117.encode(assistant['plan'])
    base+=f"\n已保存計畫：{plan}\n上次驗收回饋：{assistant['feedback']}"
    if stage=='implement':
        if assistant['attempts']:
            base+='\n上一次的成果與審查：'+research117.encode(assistant['attempts'][-1])
        if is_draft(assistant):
            return (base+'\n只回傳 JSON {"action":"draft","reason":"草稿依據","text":"完整交付物"}。'
                    '依已知來源撰寫，標明未提供的事實。完成可直接使用的草稿。')
        return (base+'\n目前只接受 {"action":"task","reason":"精簡原因","task":{...},"changes":{"run.py":"完整檔案字串"}}。'
                'changes 直接以相對檔名為鍵。只可變更 target_files。task.commands 必須以原順序執行 verify_commands。'
                'prerequisites 列既有資料，不必列入本次生成的檔案。'
                '以最小足以滿足計畫的變更處理回饋，註冊同一題目的實際驗收。')
    attempt=assistant['attempts'][-1]
    if is_draft(assistant):
        return (base+'\n草稿：'+attempt['text']+'\n核對需求、驗收條件與引用來源。'
                '只輸出 JSON {"approved":true或false,"feedback":"精確結論或修正方式"}。')
    return (base+'\n本地執行紀錄：'+research117.encode(attempt)
            +'\n對照原始計畫檢查範圍、測試、證據與結果。只輸出 JSON {"approved":true或false,"feedback":"精確的結論或修正方式"}。')


def decision(record, data, reason):
    assistant=pending(record)
    action=data['action']
    if not assistant or assistant['stage'] not in ('plan','deep_plan'):
        raise ValueError('規劃決策階段已更新')
    if action=='clarify':
        if len(assistant['answers'])>=4:
            raise ValueError('請用已保存答覆提出最小計畫，或記錄具體阻塞')
        question=plan_text(data,'question',400)
        recommendation=plan_text(data,'recommendation',400)
        conflict=data.get('history_conflict') is True
        if conflict:
            import studio, chat_history

            with studio.db() as c:
                chat_history.flag_conflict(c,record['topic'],question,recommendation)
        return ask(record,question,recommendation,reason,history_conflict=conflict)
    if action!='plan':
        raise ValueError('規劃回覆需提供 plan 或 clarify')
    deliverable=data.get('deliverable','execution')
    if deliverable not in ('draft','execution'):
        raise ValueError('deliverable 須為 draft 或 execution')
    commands=data.get('verify_commands')
    targets=research117.string_list(data.get('target_files'),40,research117.relative)
    if deliverable=='draft':
        if commands!=[] or targets:
            raise ValueError('文字草稿的驗收指令與變更路徑須為空清單')
    elif not isinstance(commands,list) or not 1<=len(commands)<=8:
        raise ValueError('請列 1 到 8 個 verify_commands')
    deep_plan=assistant['stage']=='deep_plan'
    review_required=deep_plan or data.get('independent_review') is True
    plan={'instructions':plan_text(data,'instructions',PLAN_INSTRUCTIONS_MAX,allow_list=True),
          'verify':plan_text(data,'verify',PLAN_VERIFY_MAX,allow_list=True),
          'target_files':targets,'deliverable':deliverable,
          'verify_commands':[research117.command(argv) for argv in commands],
          'rationale':reason[:600], 'independent_review':review_required}
    if any(cmd not in plan['verify_commands'] for cmd in (record.get('ci_repair') or {}).get('reproduce', [])):
        raise ValueError('CI 修復計畫不可省略操作者指定的重現指令')
    if 'task_type' in data:
        if data['task_type'] not in research117.TYPES or deliverable!='execution':
            raise ValueError('計畫 task_type 無效')
        plan['task_type']=data['task_type']
    risk=data.get('risk_profile','standard')
    if risk not in arena14.RISK_PROFILES or (deliverable=='draft' and risk!='standard'):
        raise ValueError('計畫 risk_profile 無效')
    if deep_plan and (assistant.get('plan') or {}).get('risk_profile')=='durable':
        if deliverable!='execution':
            raise ValueError('深度規劃不可將 durable 執行計畫改成純草稿')
        risk='durable'
    if risk=='durable':
        if not plan.get('task_type'):
            raise ValueError('durable 計畫必須指定 task_type')
        plan['risk_profile']=risk
    assistant.update(plan=plan,stage='deep_plan' if assistant.get('adaptive') and review_required and not deep_plan else 'implement')
    return ('已保存計畫',plan['verify'])


def ask(record,question,recommendation,reason,*,history_conflict=False):
    assistant=pending(record)
    assistant['question']={'id':len(assistant['answers'])+1,'text':question,
                           'recommendation':recommendation,'reason':reason[:400],
                           'history_conflict':history_conflict}
    record.update(state='waiting_user',note='等待你的回答')
    return ('等待你的回答',question)


def answer(record, question_id, value, *, close=False, connection=None):
    assistant=pending(record)
    question=assistant.get('question') if assistant else None
    if record['state']!='waiting_user' or not question or question['id']!=question_id:
        raise ValueError('這個問題已更新，請重新整理')
    response=research117.text(value,1600)
    if close:
        if not question.get('history_conflict'):
            raise ValueError('目前問題沒有待結案的歷史衝突')
        import chat_history

        chat_history.close_conflict(connection,record['topic'],question['text'],response)
    assistant['answers'].append({**question,'answer':response})
    assistant['question']=None
    record.update(state='queued',note='',due=0)


def check_task(record, spec, changes):
    assistant=pending(record)
    if not assistant:
        return
    if assistant['stage']!='implement' or len(assistant['attempts'])>=MAX_ATTEMPTS:
        raise ValueError('此階段無法派發新任務')
    plan=assistant['plan']
    if is_draft(assistant):
        raise ValueError('文字草稿計畫無法派發程式任務')
    if plan.get('task_type') and spec['task_type']!=plan['task_type']:
        raise ValueError('實作任務種類與已保存計畫不一致')
    if set(changes)-set(plan['target_files']):
        raise ValueError('變更超出 Fable 計畫列出的 target_files')
    if spec['commands']!=plan['verify_commands']:
        raise ValueError('請沿用 Fable 計畫保存的 verify_commands')


def record_evidence(record, task, live):
    assistant=pending(record)
    if not assistant or task['status'] not in ('ACCEPTED','FAILED'):
        return False
    if any(item['task']==task['id'] for item in assistant['attempts']):
        return False
    import studio
    folder=research117.task_dir(studio.ROOT,task['id'])
    diff=research117.read_json(folder/'review-diff.json','')
    proof=task.get('validation') or {}
    assistant['attempts'].append({'task':task['id'],'passed':task['status']=='ACCEPTED',
        'files':list(task['changes']), 'changes':diff,
        'checks':proof.get('checks',{}),'metric':proof.get('metric'),
        'log':'\n'.join(str(live.get('log') or (live.get('steps') or [{}])[-1].get('log','')).splitlines()[-40:])[-3500:]})
    if assistant.get('adaptive') and task['status']=='ACCEPTED' and not assistant['plan'].get('independent_review'):
        complete(record,assistant['attempts'][-1],task['note'] or '指定的本機驗證已通過。')
    elif assistant.get('adaptive') and task['status']=='FAILED':
        assistant['feedback']=task['note'] or '本機驗收失敗。請以實際執行輸出修正。'
        if len(assistant['attempts'])>=MAX_ATTEMPTS:
            assistant['stage']='exhausted'
            record.update(state='blocked',blockCode='assistant-attempts',
                          note='已達三次本機執行，最近失敗：'+assistant['feedback'])
        else:
            assistant['stage']='implement'
    else:
        assistant['stage']='review'
    return True


def record_draft(record, data):
    assistant=pending(record)
    if not is_draft(assistant) or data.get('action')!='draft' or len(assistant['attempts'])>=MAX_ATTEMPTS:
        raise ValueError('文字草稿階段需提交 draft')
    body=research117.text(data.get('text'),12000)
    assistant['attempts'].append({'task':uuid.uuid4().hex,'kind':'draft','passed':True,'text':body})
    assistant['stage']='review'
    return ('已保存草稿','等待核對內容與來源。')


def complete(record, attempt, feedback):
    assistant=pending(record)
    assistant['feedback']=feedback
    attempt.update(approved=True,feedback=feedback)
    if assistant.get('adaptive') and attempt.get('files'):
        assistant['stage']='deliver'
    else:
        assistant['stage']='done'
        record.update(state='done',report=feedback,conclusion={'summary':feedback})


def review(record, answer):
    assistant=pending(record)
    data=json.loads(answer)
    if not isinstance(data,dict) or type(data.get('approved')) is not bool:
        raise ValueError('審查需回傳 approved 布林值')
    feedback=research117.text(data.get('feedback'),1600)
    attempt=assistant['attempts'][-1]
    attempt.update(approved=data['approved'] and attempt['passed'],feedback=feedback)
    assistant['feedback']=feedback
    if attempt['approved']:
        complete(record,attempt,feedback)
        title='草稿核對通過' if is_draft(assistant) else '本地驗證與審查通過'
        return (title,feedback)
    if len(assistant['attempts'])>=MAX_ATTEMPTS:
        assistant['stage']='exhausted'
        record.update(state='blocked',note='三次實作已結束。最近審查：'+feedback,blockCode='assistant-attempts')
        return ('已達三次實作上限',feedback)
    assistant['stage']='implement'
    return ('準備下一次修正',feedback)
