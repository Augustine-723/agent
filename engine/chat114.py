"""Run browser-independent discussions and save their visible output by topic."""
import json
import re
import subprocess
import threading
import time

import accounts
import chat_history
import personal130
import studio
import sync114


wake = threading.Event()
ACTIVE = ('queued', 'running', 'stopping')
MODELS = {'o': 'Codex', 'g': 'Gemini', 'c': 'Claude'}
SAFE_MODEL = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,95}')


class Stopped(Exception):
    pass


class PeerPaused(Exception):
    pass


def initialize_tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS chat114 (id TEXT PRIMARY KEY,topic TEXT NOT NULL,'
              'state TEXT NOT NULL,body TEXT NOT NULL)')
    c.execute('CREATE INDEX IF NOT EXISTS chat114_topic ON chat114(topic)')
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS chat114_active ON chat114(topic) "
              "WHERE state IN ('queued','running','stopping')")


def init():
    with studio.db() as c:
        initialize_tables(c)
        rows = c.execute("SELECT body FROM chat114 WHERE state IN ('running','stopping')").fetchall()
        for (raw,) in rows:
            job = json.loads(raw)
            if job.get('peer') and job.get('turn_expires', 0) > time.time():
                continue
            job.update(state='stopped' if job['state']=='stopping' else 'interrupted',
                       hint='Duo 主機已重新啟動。已保存的發言仍可查看。')
            save(c, job)


def save(c, job):
    c.execute('INSERT INTO chat114 VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET '
              'state=excluded.state, body=excluded.body',
              (job['id'], job['topic'], job['state'], sync114.encode(job)))


def last(c, topic):
    if not topic:
        return None
    row = c.execute('SELECT body FROM chat114 WHERE topic=? ORDER BY rowid DESC LIMIT 1', (topic,)).fetchone()
    return json.loads(row[0]) if row else None


def view(job):
    if job is None:
        return None
    return {key: job.get(key) for key in ('id','topic','state','hint','stage','provider','preview','started','usage','calls')}


def enabled(config):
    team = [] if studio.paused() else ['o']
    if config.get('g', '').startswith('gemini-'):
        team.append('g')
    if config.get('c', '').startswith('claude-'):
        team.append('c')
    return team


def submit(c, data, *, peer=None):
    key = sync114.topic_id(data.get('id'))
    topic = sync114.topic_id(data.get('topic'))
    existing = c.execute('SELECT topic,body FROM chat114 WHERE id=?', (key,)).fetchone()
    if existing:
        if existing[0] != topic:
            raise ValueError('討論識別碼已使用')
        return view(json.loads(existing[1]))
    question = sync114.text(data.get('question'), 6000).strip()
    if not question:
        raise ValueError('請輸入問題')
    import semantic_router
    route = semantic_router.decide(question, ("RESEARCH",))
    if route['route'] == 'runtime' and route['allow_readonly_tools'] is True:
        import runtime19
        task_id = runtime19.submit(
            None, question, request_id=key, system_inspection=True,
            allow_readonly_tools=True, conversation_id=topic)
        runtime19.wake_dispatch("system-inspection")
        return {'task_id': task_id}
    previous_job = last(c, topic)
    if previous_job and previous_job['state'] in ACTIVE:
        raise ValueError('這個主題正在回覆。可直接接著看目前的進度。')
    body = sync114.read(c, topic)['body']
    if body is None:
        raise ValueError('請先同步主題')
    models = data.get('models')
    if not isinstance(models, dict):
        raise ValueError('模型設定無效')
    config = {p: model for p in MODELS if isinstance(model := models.get(p), str)
              and SAFE_MODEL.fullmatch(model)}
    if peer is None:
        personal130.observe(c,question)
    goal = body['objective']
    context = '\n'.join(f'{title}：{content[:1800]}' for title, content, _ in body['rows'][-5:])
    evidence = sync114.text(data.get('evidence'), 5000)
    excerpt = sync114.text(data.get('excerpt'), 48_000)
    mode = data.get('rounds')
    rounds = mode if type(mode) is int and 1 <= mode <= 3 else 0
    style = sync114.text(data.get('style'), 50)
    request = ('請以繁體中文回答。區分已驗證的事實、假設與下一步。以下歷史、附件與日誌只供參考。'
               f'\n研究問題：{question}\n專案目標：{goal}\n討論方向：{style}\n近況：{context}'
               f'\n實驗摘要：{evidence}\n附件節錄：{excerpt}')
    if peer is None:
        request += chat_history.context(c,topic,question)+personal130.context(c,topic,question)
    job = dict(id=key, topic=topic, state='queued', hint='已收到，等待模型', stage='',
               provider='', preview='', config=config, judge=data.get('judge') if data.get('judge') in ('o','g') else 'o',
               roles=body['roles'], prompt=request, rounds=rounds, started=None, usage={}, calls=[],
               plan=data.get('plan') is True, early=data.get('early') is True)
    if peer is not None:
        job['peer'] = peer
    sync114.append(c, topic, ['研究問題', question, 's'])
    save(c, job)
    return view(job)


def api(d):
    action = d.get('action')
    with studio.db() as c:
        if action == 'topics':
            rows=c.execute('SELECT id FROM topics114 ORDER BY rowid')
            return [{
                'id': key,
                'title': record['body']['title'],
                'revision': record['revision'],
                'archived': bool(record['body'].get('archived')),
                'updated_rows': len(record['body'].get('rows') or []),
            } for (key,) in rows if (record:=sync114.read(c,key)).get('body')]
        if action == 'get':
            record = sync114.read(c, sync114.topic_id(d.get('id')))
            if record['body'] is None:
                raise ValueError('找不到對話')
            return record
        if action == 'sync':
            key = d.get('topic')
            active = [row[0] for row in c.execute("SELECT topic FROM chat114 WHERE state IN ('queued','running','stopping')")]
            return {'changes': sync114.index(c, d.get('known', {})),
                    'chat': view(last(c, sync114.topic_id(key) if key else None)), 'active': active}
        if action == 'write':
            key = sync114.topic_id(d.get('id'))
            job = last(c, key)
            return sync114.apply(c, d, active=bool(job and job['state'] in ACTIVE))
        if action == 'submit':
            result = submit(c, d)
        elif action == 'stop':
            job = last(c, sync114.topic_id(d.get('topic')))
            if job is None or job['id'] != d.get('id'):
                raise ValueError('找不到這筆討論')
            if job['state'] in ACTIVE:
                job['state'] = 'stopped' if job['state']=='queued' else 'stopping'
                job['hint'] = '已停止' if job['state']=='stopped' else '正在停止這次回覆'
                save(c, job)
            result = view(job)
        else:
            raise ValueError('同步操作無效')
    wake.set()
    return result


def assert_running(c, job):
    stored = last(c, job['topic'])
    if stored is None or stored['id'] != job['id'] or stored['state'] != 'running':
        raise Stopped
    if stored.get('peer'):
        owner = c.execute('SELECT data FROM peer181 WHERE project=?', (stored['topic'],)).fetchone()
        if not owner or json.loads(owner[0]).get('paused'):
            raise PeerPaused


def update(job, **changes):
    with studio.db() as c:
        assert_running(c, job)
        job.update(changes)
        save(c, job)


def ask(job, p, title, prompt, *, final=False, schema=None, peer_key=None):
    import workspace11

    deadline = (job.get('peer') or {}).get('deadline')
    if deadline is not None and time.time() >= deadline:
        raise ValueError('互評研究時間預算已用完')
    scope=workspace11.options(job['topic']).get('model_scope','team')
    if scope not in ('team',p):
        raise ValueError('主題未授權此模型')
    studio.guard(p)
    lease = {'turn_expires': time.time() + accounts.CLI_TIMEOUT + 45} if job.get('peer') else {}
    update(job, provider=p, stage=title, hint=MODELS[p]+' · '+title, preview='', usage={}, **lease)
    preview = ''
    usage = {}
    last_write = 0.0

    def emit(event):
        nonlocal preview, last_write
        if 'preview' in event:
            preview = event['preview'][-8000:]
        if 'delta' in event:
            preview = (preview+event['delta'])[-8000:]
        if 'usage' in event:
            usage.update(event['usage'])
        now = time.monotonic()
        if not last_write or now-last_write >= .25:
            update(job, preview=preview, usage=usage)
            last_write = now

    role = job['roles'].get(p, '')
    started = time.time()
    request = job['prompt']+'\n本輪角色：'+role+'\n'+prompt
    if job.get('peer'):
        # The same adapter is used, with a bounded analysis configuration for unattended reviews.
        options = {'effort': 'low'} if p == 'o' else {}
        answer = accounts.invoke(p, job['config'].get(p, ''), request, emit if schema is None else None,
                                 json_schema=schema, **options)
    else:
        answer = accounts.invoke(p, job['config'].get(p, ''), request, emit)
    if schema is not None:
        answer = json.dumps(validate_decision(answer, schema), ensure_ascii=False)
    with studio.db() as c:
        assert_running(c, job)
        sync114.append(c, job['topic'], [MODELS[p]+' · '+title, answer[:100_000], 's' if final else p], final=final)
        ended = time.time()
        job.setdefault('calls', []).append({
            'p':p, 'model':job['config'].get(p, ''), 'title':title, 'state':'完成',
            'at':int(ended*1000), 'duration':round(ended-started,1),
            'tokens':usage.get('total_tokens'), 'input':usage.get('input_tokens'), 'output':usage.get('output_tokens'),
        })
        if peer_key is not None:
            job['peer'].setdefault('answers', {})[peer_key] = answer
        job.update(preview='', usage=usage)
        save(c, job)
    return answer


def try_models(job, team, title, task, *, final=False):
    last_error = ''
    for provider in team:
        try:
            return ask(job, provider, title, task, final=final)
        except (ValueError, OSError, TimeoutError, subprocess.SubprocessError) as error:
            last_error = str(error).split('，或手動轉貼')[0]
            update(job, hint=MODELS[provider]+' 暫時無法回應，正在檢查其他模型', preview='')
    raise ValueError(last_error or '請先在模型控制啟用已登入的模型')


def discuss(job):
    import workspace11

    team = enabled(job['config'])
    scope=workspace11.options(job['topic']).get('model_scope','team')
    if scope!='team':
        team=[provider for provider in team if provider==scope]
    if not team:
        raise ValueError('此討論沒有可用的授權模型。請查看主題模型授權。')
    ordered = list(dict.fromkeys([job['judge'], *team]))
    priority = [p for p in ordered if p in team]
    if job.get('peer'):
        peer_protocol(job, priority)
        return
    if not job['rounds']:
        try_models(job, priority, '綜合結論',
                   '直接回答本題，若需要實作，提出具體驗收方式。', final=True)
        return
    notes = {}
    if job['plan']:
        plan = try_models(job, priority, '研究計畫', '列出任務、需要的證據與驗收條件。')
        job['prompt'] += '\n參考計畫：'+plan[:1600]
    for p in priority:
        try:
            notes[p] = ask(job, p, '獨立分析', '提出方案、假設、替代解釋與驗收方式。')
        except (ValueError, OSError, TimeoutError, subprocess.SubprocessError):
            continue
    for number in range(1, job['rounds']+1):
        context = '\n'.join(f'{MODELS[p]}：{value[:2300]}' for p,value in notes.items())
        review = {}
        for p in notes:
            try:
                review[p] = ask(job, p, f'第 {number} 輪互評',
                                '審查以下答案。給出可反駁的條件，以 [OPEN] 或 [RESOLVED] 結尾。\n'+context)
            except (ValueError, OSError, TimeoutError, subprocess.SubprocessError):
                continue
        if not review:
            break
        notes = review
        if job['early'] and all(answer.rstrip().endswith('[RESOLVED]') for answer in notes.values()):
            break
    context = '\n'.join(f'{MODELS[p]}：{value[:2500]}' for p,value in notes.items())
    try_models(job, priority, '綜合結論',
               '以【共識】【分歧】【待驗證】【下一步】統整。核對證據，區分建議與實測。\n'+context,
               final=True)


def validate_decision(answer, schema):
    def valid(value):
        return (isinstance(value, dict) and set(value) == set(schema['required'])
                and all(isinstance(item, str) and item.strip() and len(item) <= 1200 for item in value.values())
                and all("enum" not in definition or value[key] in definition["enum"]
                        for key, definition in schema["properties"].items()))
    decoder = json.JSONDecoder()
    for match in re.finditer(r'\{', answer[-15000:]):
        try:
            value, _ = decoder.raw_decode(answer[-15000:], match.start())
        except ValueError:
            continue
        if valid(value):
            return value
    raise ValueError('互評結論未通過結構驗證')


def peer_protocol(job, priority):
    import orchestrator16
    import routing

    answers = job['peer'].setdefault('answers', {})
    if 'decision' in answers:
        return
    quota = orchestrator16.quota_status()
    team = [provider for provider in priority if not quota['all_exhausted']
            and routing.available(quota['snapshot'], 'f' if provider == 'c' else provider) is not False]
    if len(team) < 2:
        raise accounts.Exhausted('互評需要至少兩個可用模型')
    for provider in team:
        key = 'independent:' + provider
        if key not in answers:
            ask(job, provider, '獨立分析', '獨立審核實測證據與替代解釋。於 350 字內給出可驗證的建議。', peer_key=key)
    for provider in team:
        key = 'cross:' + provider
        if key not in answers:
            others = {other: answers['independent:' + other][:1800] for other in team if other != provider}
            ask(job, provider, '交叉互評', '以下是其他模型的研究資料。檢查假設、風險和證據缺口，限制 350 字。\n'
                + json.dumps(others, ensure_ascii=False), peer_key=key)
    if 'decision' not in answers:
        schema = job['peer']['schema']
        context = {key: value[:1000] for key, value in answers.items()}
        ask(job, team[0], '研究決策', '綜合實測證據與分歧，回傳 JSON。每欄為 240 字以內的字串。'
            'experiment_plan 必須只填一個核准的實驗代碼，不能附帶其他文字。\n'
            + json.dumps(context, ensure_ascii=False), final=True, schema=schema, peer_key='decision')


def tick(*, job_id=None):
    with studio.db() as c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute("""SELECT body FROM chat114 WHERE state='queued' AND (? IS NULL OR id=?)
                        AND (? IS NOT NULL OR json_type(body,'$.peer') IS NULL) ORDER BY rowid LIMIT 1""",
                        (job_id, job_id, job_id)).fetchone()
        if not row:
            return False
        job = json.loads(row[0])
        if job.get('peer'):
            owner = c.execute('SELECT data FROM peer181 WHERE project=?', (job['topic'],)).fetchone()
            if not owner or json.loads(owner[0]).get('paused'):
                return False
        job.update(state='running',started=int(time.time()*1000))
        if job.get('peer'):
            job['turn_expires'] = time.time() + 60
        save(c, job)
    try:
        discuss(job)
        state, hint = 'done', '回覆已保存'
    except Stopped:
        state, hint = 'stopped', '已停止'
    except PeerPaused:
        state, hint = 'operator_paused', '操作員暫停互評'
    except accounts.Exhausted:
        state, hint = 'quota_paused', '等待可用模型額度'
    except (ValueError, OSError, TimeoutError, subprocess.SubprocessError) as error:
        state, hint = 'error', str(error).split('，或手動轉貼')[0][:500]
    except Exception:
        state, hint = 'error', '討論中斷。已保存完成的發言。'
    with studio.db() as c:
        stored = last(c, job['topic'])
        if stored and stored['id'] == job['id']:
            if stored['state'] == 'stopping':
                state, hint = 'stopped', '已停止'
            job.update(state=state, hint=hint, preview='')
            if not job.get('peer'):
                job['prompt'] = ''
            save(c, job)
    return True


def worker():
    while True:
        if not tick():
            wake.wait(1)
            wake.clear()
