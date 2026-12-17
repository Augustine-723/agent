"""Aggregate confirmed project checkpoints across the jobs attached to one topic."""
import json
import uuid

import progress115


FINAL_REQUIREMENT = 'intersection-independent-left'
STALL_LIMIT = 4
STALL_MESSAGE = '深度討論後尚未確認可驗證的下一步。已保存研究結果並暫停。'
REVIEW_STAGES = {'diagnose':'深度討論 · 診斷專案停滯',
                 'challenge':'深度討論 · 獨立交叉審查',
                 'decide':'深度討論 · 判定能否繼續'}


def nonnegative(value):
    return type(value) is int and value >= 0


def metric_group(value, keys):
    if isinstance(value, dict) and all(nonnegative(value.get(key)) for key in keys):
        return {key: value[key] for key in keys}
    return None


def candidate_summary(pair):
    left = metric_group(pair.get('left'), ('pairs', 'baseline_success', 'candidate_success'))
    collisions = metric_group(pair.get('all_routes'), ('baseline_collisions', 'candidate_collisions'))
    if not left or not collisions or left['pairs'] < max(left['baseline_success'],left['candidate_success']):
        return None
    passed = (left['pairs'] >= 8 and left['candidate_success'] > left['baseline_success'] and
              collisions['candidate_collisions'] <= collisions['baseline_collisions'])
    seed_range=(pair.get('seed_start'),pair.get('seed_end'))
    group=seed_range+(pair.get('baseline_sha256'),left['pairs'],left['baseline_success'],collisions['baseline_collisions'])
    comparable=all(nonnegative(value) for value in seed_range) and isinstance(group[2],str) and bool(group[2])
    return {**left, **collisions, 'passed': passed, 'group': list(group) if comparable else None}


def job_evidence(record):
    if record.get('mode') != 'agent':
        return {}
    versions = record.get('versions', [])
    history = record.get('history', [])
    evidence = {}
    data = record.get('takeover12')
    if not data:
        return evidence
    evidence['intersection'] = True
    baseline = data.get('baseline') or {}
    if data.get('verification') and data.get('tests', 0) > 0:
        evidence['ready'] = dict(tests=data['tests'])
    public = data.get('public') or {}
    numbers = metric_group(public, ('episodes','crashes'))
    comparisons = public.get('matches_reported') or {}
    if (numbers and numbers['episodes'] > 0 and numbers['crashes'] <= numbers['episodes'] and
        public.get('exit') == 0 and baseline.get('identity_supported') is True and
        comparisons and all(value is True for value in comparisons.values()) and evidence.get('ready')):
        evidence['baseline'] = numbers
    paired = data.get('paired') or {}
    left = metric_group(paired.get('left'), ('pairs','baseline_success','reset_lstm_success'))
    if left and left['pairs'] > 0 and max(left['baseline_success'],left['reset_lstm_success']) <= left['pairs'] and paired.get('originals_match') is True:
        evidence['diagnosis'] = left
    candidates = []
    for run in history:
        index = run.get('version', 0)
        if run.get('kind') != '候選配對診斷' or type(index) is not int or not 1 <= index <= len(versions):
            continue
        result = versions[index-1].get('result', {})
        if result.get('exit') != 0:
            continue
        comparison = candidate_summary(progress115.parse(result.get('files', {}).get('candidate-paired.json')))
        if comparison:
            candidates.append(comparison)
    if candidates:
        evidence['candidate'] = candidates[-1]
        latest_group=candidates[-1]['group']
        comparable=[candidate for candidate in candidates if latest_group and candidate['group']==latest_group]
        evidence['best']=(max(comparable,key=lambda item:(item['candidate_success'],-item['candidate_collisions']))
                          if comparable else None)
        evidence['improvement'] = next((item for item in reversed(candidates) if item['passed']), None)
    return evidence


def checkpoint(name, attained, achieved, pending):
    return dict(title=name, done=bool(attained), detail=achieved if attained else pending)


def init(connection):
    connection.execute('create table if not exists project_rounds116 (topic text primary key, consecutive integer not null)')
    connection.execute('create table if not exists requirements116 (topic text, id text, title text, '
                       'evidence text not null, primary key(topic,id), unique(topic,title))')


def requirements(connection, topic):
    return [dict(id=key, title=title, evidence=evidence) for key,title,evidence in
            connection.execute('select id,title,evidence from requirements116 where topic=? order by rowid',(topic,))]


def change(connection, topic, payload):
    action = payload['action']
    if action == 'acceptance-final':
        if not any(item.get('intersection') for item in read_evidence(connection,topic)):
            raise ValueError('此專案沒有原版 Intersection 驗收設定')
        numbers=metric_group(payload,('pairs','baseline','candidate'))
        proof=str(payload.get('evidence') or '').strip()
        if (not numbers or not 0 < numbers['pairs'] or not numbers['baseline'] < numbers['candidate'] <= numbers['pairs']
            or payload.get('independent') is not True or not proof or len(proof)>260):
            raise ValueError('需提供正確的配對數、改善的成功數、獨立種子確認與可查核的驗收依據')
        description=f"以獨立種子配對 {numbers['pairs']} 局，原版 {numbers['baseline']} 次成功，候選 {numbers['candidate']} 次成功。你登記的依據：{proof}"
        connection.execute('insert or replace into requirements116 values(?,?,?,?)',
                          (topic,FINAL_REQUIREMENT,'提升無碰撞左轉成功率',description))
        reset_rounds(connection,topic)
        return
    if action == 'acceptance-add':
        title = str(payload.get('title') or '').strip()
        if not title or len(title) > 180:
            raise ValueError('請輸入 180 字內的專案要求')
        if len(requirements(connection,topic)) >= 30:
            raise ValueError('每個專案最多 30 項自訂驗收要求')
        connection.execute('insert or ignore into requirements116 values(?,?,?,?)',
                           (topic,uuid.uuid4().hex,title,''))
        return
    key = payload.get('requirement')
    row = connection.execute('select evidence from requirements116 where topic=? and id=?',(topic,key)).fetchone()
    if row is None:
        raise ValueError('找不到專案要求，請重新整理')
    if action == 'acceptance-remove':
        connection.execute('delete from requirements116 where topic=? and id=?',(topic,key))
        return
    evidence = str(payload.get('evidence') or '').strip()
    if key == FINAL_REQUIREMENT and evidence:
        raise ValueError('請使用獨立配對驗收表單登記')
    if len(evidence) > 360:
        raise ValueError('驗收依據限 360 字')
    connection.execute('update requirements116 set evidence=? where topic=? and id=?',(evidence,topic,key))
    if evidence and not row[0]:
        reset_rounds(connection,topic)


def intersection_requirements(evidence, independent):
    baseline = next((data['baseline'] for data in evidence if data.get('baseline')), {})
    diagnosed = next((data['diagnosis'] for data in evidence if data.get('diagnosis')), {})
    improved = next((data['improvement'] for data in evidence if data.get('improvement')), {})
    candidate = next((data['candidate'] for data in evidence if data.get('candidate')), {})
    if improved:
        pending_outcome=(f"開發集有候選達標，左轉成功由 {improved['baseline_success']}/{improved['pairs']} "
                         f"提升至 {improved['candidate_success']}/{improved['pairs']}。獨立種子仍待驗收。")
    elif candidate:
        pending_outcome=(f"最近的候選配對共 {candidate['pairs']} 對左轉，候選成功 {candidate['candidate_success']} 次、"
                         f"原版 {candidate['baseline_success']} 次。候選尚未通過開發集門檻。")
    else:
        pending_outcome='仍在尋找改善方案。達標需用未參與選案的種子與原版做同條件比較。'
    return [
        checkpoint('保留助教的 test_model.py', baseline,
                   f"沿用原檔重現公開測試 {baseline.get('episodes')} 局，碰撞 {baseline.get('crashes')} 局。",
                   '等待原版助教測試與凍結檔案的驗證。'),
        checkpoint('保留正式 Agent 介面', diagnosed,
                   f"凍結的原版 Agent 完成 {diagnosed.get('pairs')} 對左轉對照，介面檢查通過。",
                   '等待同種子對照確認 Agent 介面。'),
        checkpoint('保留原本四幀影像觀測', diagnosed,
                   '配對驗證通過原本的 4 × 64 × 64 影像輸入檢查。',
                   '等待原版影像輸入形狀與配對對照的實測。'),
        {**checkpoint('提升無碰撞左轉成功率', independent, independent, pending_outcome),
         'independent':True,'id':FINAL_REQUIREMENT if independent else None},
    ]


def summarize(records, custom=()):
    intersection = any(data.get('intersection') for data in records)
    independent=next((row['evidence'] for row in custom if row['id']==FINAL_REQUIREMENT),'')
    items = intersection_requirements(records,independent) if intersection else []
    for saved in custom:
        if saved['id']==FINAL_REQUIREMENT:
            continue
        proof=saved['evidence']
        row=checkpoint(saved['title'], proof, proof, '待確認。可記下測試結果、檔案或其他驗收依據。')
        items.append({**row,'id':saved['id'],'evidence':proof})
    completed=sum(item['done'] for item in items)
    current=next((item['title'] for item in items if not item['done']),None)
    return dict(completed=completed,total=len(items),items=items,next=current)

def read_evidence(connection, topic):
    rows=connection.execute('select project116.body from project116 join agent9 using(id) '
                            'where project116.topic=? order by agent9.rowid desc',(topic,))
    return [json.loads(body) for (body,) in rows]


def rounds(connection, topic):
    row=connection.execute('select consecutive from project_rounds116 where topic=?',(topic,)).fetchone()
    return row[0] if row else 0


def set_rounds(connection, topic, consecutive):
    connection.execute('insert or replace into project_rounds116 values(?,?)',(topic,consecutive))


def reset_rounds(connection, topic):
    set_rounds(connection,topic,0)


def progress(connection, topic):
    summary=summarize(read_evidence(connection,topic),requirements(connection,topic))
    summary['noUpdateRounds']=rounds(connection,topic)
    summary['stopAt']=STALL_LIMIT
    return summary


def improved_candidate(before, current):
    if not current:
        return False
    if not any(row.get('candidate') for row in before):
        return True
    if current['passed'] and not any(row.get('improvement') for row in before):
        return True
    if current['group'] is None:
        return False
    comparable=[row['best'] for row in before
                if row.get('best') and row['best'].get('group')==current['group']]
    if not comparable:
        return False
    best=max(comparable,key=lambda item:(item['candidate_success'],-item['candidate_collisions']))
    if current['candidate_success'] < best['candidate_success'] or current['candidate_collisions'] > best['candidate_collisions']:
        return False
    return (current['candidate_success'],current['candidate_collisions']) != (best['candidate_success'],best['candidate_collisions'])


def record_round(connection, topic, before, current):
    requirements_now=requirements(connection,topic)
    prior=summarize(before,requirements_now)
    after=summarize([current,*before],requirements_now)
    if not after['total']:
        # There is no project-level target against which to judge a stalled round.
        return 0
    progress_made=after['completed']>prior['completed'] or improved_candidate(before,current.get('candidate'))
    consecutive=0 if progress_made else rounds(connection,topic)+1
    set_rounds(connection,topic,consecutive)
    return consecutive

def project_context(summary):
    return '\n'.join(('已驗收 ' if item['done'] else '待驗收 ')+item['title']+' · '+item['detail']
                     for item in summary['items'])[:4200]


def review_prompt(record, summary, review):
    parts = [
        f"專案連續 {review.get('consecutive',STALL_LIMIT)} 輪沒有更新驗收證據。只按下列專案要求與紀錄判斷，使用繁體中文。",
        '專案要求：\n'+project_context(summary),
        progress115.evidence_context(record),
        '最近嘗試：\n'+json.dumps(record.get('history',[])[-8:],ensure_ascii=False)[-3000:],
    ]
    if review.get('diagnosis'):
        parts.append('前一位模型診斷（只作參考）：'+review['diagnosis'])
    if review.get('challenge'):
        parts.append('交叉審查（只作參考）：'+review['challenge'])
    plans = record.get('projectReviewPlans',[])
    if plans:
        parts.append('曾在停滯討論後採用的方案，請避免重複：\n'+
                     '\n'.join(entry['plan'] for entry in plans[-4:]))
    instruction = {
        'diagnose': '指出停滯最可能的原因、已失效的方向，以及能推進未完成驗收項目的最小替代方案。限 600 字。',
        'challenge': '找反例、檢查樣本和比較是否可核對。若建議再做實驗，提出與近期嘗試真正不同的關鍵變因。限 600 字。',
        'decide': ('只回傳 JSON。可繼續時提供 {"action":"continue","reason":"為何有證據支持",'
                   '"target":"逐字使用某一待驗收要求的標題","plan":"不同於既有嘗試的具體步驟",'
                   '"verify":"對照與可以驗證的通過條件"}。'
                   '找不到可驗證的新步驟時回 {"action":"pause","reason":"說明缺少的證據或可行性"}。'),
    }
    parts.append(instruction[review['stage']])
    return '\n\n'.join(parts)


def next_plan(data, summary, previous):
    target=progress115.brief(data.get('target'),180)
    plan=progress115.brief(data.get('plan'),800)
    verify=progress115.brief(data.get('verify'),500)
    pending=next((item['title'] for item in summary['items']
                  if not item['done'] and progress115.brief(item['title'],180)==target),None)
    if not target or not pending:
        raise ValueError('下一步沒有對應尚未驗收的專案要求')
    if len(plan)<10 or len(verify)<8:
        raise ValueError('下一步缺少具體步驟或驗證方式')
    normalized=''.join(plan.split())
    if any(''.join(entry['plan'].split())==normalized for entry in previous):
        raise ValueError('已在先前的深度討論採用相同方案')
    return dict(target=pending,plan=plan,verify=verify,reason=progress115.brief(data.get('reason'),400))
