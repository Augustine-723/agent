"""Unified persistent scheduler for Duo v15 (zero-LLM monitors & recurring tasks).

Reuses studio.sqlite, collection14, usage, ci14, and personal130's LUNA outbox.
No second database or duplicate daemon required.
"""
import datetime
import json
from pathlib import Path
import re
import sqlite3
import time
import uuid

import personal130
import research117
import studio

SCHEDULE_ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$')
DAILY_RE = re.compile(r'^([01]\d|2[0-3]):([0-5]\d)$')
KINDS = ('collection', 'quota_monitor', 'ci_watch', 'training_monitor', 'web_watch', 'research_watchdog', 'research_worker_health', 'research_agent_dispatch', 'research_execution18', 'research_peer181', 'agent_runtime19', 'dual_host_watch')
DEFAULT_MAX_FAILURES = 3


def init(c):
    c.execute('''CREATE TABLE IF NOT EXISTS schedules15 (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL,
        topic TEXT NOT NULL,
        interval_s INTEGER NOT NULL,
        daily_at TEXT,
        enabled INTEGER NOT NULL DEFAULT 1,
        max_failures INTEGER NOT NULL DEFAULT 3,
        config TEXT NOT NULL,
        state TEXT NOT NULL,
        created REAL NOT NULL,
        updated REAL NOT NULL
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS schedule_runs15 (
        id TEXT PRIMARY KEY,
        schedule_id TEXT NOT NULL,
        slot TEXT NOT NULL,
        started_at REAL NOT NULL,
        finished_at REAL NOT NULL,
        status TEXT NOT NULL,
        changed INTEGER NOT NULL DEFAULT 0,
        summary TEXT NOT NULL,
        detail TEXT NOT NULL,
        UNIQUE(schedule_id, slot)
    )''')
    c.execute('CREATE INDEX IF NOT EXISTS schedule_runs15_sched ON schedule_runs15(schedule_id, started_at DESC)')


def _validate_schedule(schedule_id, kind, topic, interval_s, daily_at, config):
    if not isinstance(schedule_id, str) or not SCHEDULE_ID.fullmatch(schedule_id):
        raise ValueError('排程識別碼無效（僅允許英數字與 _ . -，最多 64 字）')
    if kind not in KINDS:
        raise ValueError('排程類型必須為：' + '、'.join(KINDS))
    if not isinstance(topic, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,119}', topic):
        raise ValueError('主題識別碼無效')
    if daily_at is not None:
        if not isinstance(daily_at, str) or not DAILY_RE.fullmatch(daily_at):
            raise ValueError('daily_at 格式須為 HH:MM（24 小時制，例如 19:45）')
        interval_s = max(int(interval_s or 86400), 3600)
    else:
        if not isinstance(interval_s, int) or interval_s < 60:
            raise ValueError('interval_s 須為至少 60 秒的整數')
    if not isinstance(config, dict):
        raise ValueError('config 必須為 JSON 物件')
    if kind == 'collection' and not config.get('tool'):
        raise ValueError('collection 排程需於 config 指定 tool（例如 fetch.twse-announcements）')
    if kind == 'ci_watch':
        for req in ('task', 'pr', 'base_branch', 'required'):
            if not config.get(req):
                raise ValueError('ci_watch 排程需於 config 指定 ' + req)
    return interval_s


def _row_to_dict(row):
    keys = ('id', 'kind', 'topic', 'interval_s', 'daily_at', 'enabled',
            'max_failures', 'config', 'state', 'created', 'updated')
    item = dict(zip(keys, row))
    item['enabled'] = bool(item['enabled'])
    item['config'] = json.loads(item['config'])
    item['state'] = json.loads(item['state'])
    return item


def upsert(schedule_id, kind, topic, *, interval_s=900, daily_at=None, config=None,
           enabled=True, max_failures=DEFAULT_MAX_FAILURES):
    config = dict(config or {})
    interval_s = _validate_schedule(schedule_id, kind, topic, interval_s, daily_at, config)
    max_failures = max(1, min(int(max_failures), 20))
    now = time.time()
    with studio.db() as c:
        init(c)
        existing = c.execute('SELECT state, created FROM schedules15 WHERE id=?', (schedule_id,)).fetchone()
        state = json.loads(existing[0]) if existing else {
            'last_run': None,
            'last_slot': None,
            'last_status': None,
            'last_summary': '',
            'last_fingerprint': None,
            'consecutive_failures': 0,
        }
        created = existing[1] if existing else now
        c.execute('''INSERT OR REPLACE INTO schedules15
            (id, kind, topic, interval_s, daily_at, enabled, max_failures, config, state, created, updated)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (schedule_id, kind, topic, interval_s, daily_at, 1 if enabled else 0,
             max_failures, json.dumps(config, ensure_ascii=False),
             json.dumps(state, ensure_ascii=False), created, now))
        row = c.execute('SELECT * FROM schedules15 WHERE id=?', (schedule_id,)).fetchone()
    return _row_to_dict(row)


def list_schedules():
    with studio.db() as c:
        init(c)
        rows = c.execute('SELECT * FROM schedules15 ORDER BY created ASC').fetchall()
    return [_row_to_dict(r) for r in rows]


def get_schedule(schedule_id):
    with studio.db() as c:
        init(c)
        row = c.execute('SELECT * FROM schedules15 WHERE id=?', (schedule_id,)).fetchone()
    if not row:
        raise ValueError('找不到排程：' + str(schedule_id))
    return _row_to_dict(row)


def set_enabled(schedule_id, enabled):
    now = time.time()
    with studio.db() as c:
        init(c)
        row = c.execute('SELECT state FROM schedules15 WHERE id=?', (schedule_id,)).fetchone()
        if not row:
            raise ValueError('找不到排程：' + str(schedule_id))
        state = json.loads(row[0])
        if enabled:
            state['consecutive_failures'] = 0
        c.execute('UPDATE schedules15 SET enabled=?, state=?, updated=? WHERE id=?',
                  (1 if enabled else 0, json.dumps(state, ensure_ascii=False), now, schedule_id))
        updated = c.execute('SELECT * FROM schedules15 WHERE id=?', (schedule_id,)).fetchone()
    return _row_to_dict(updated)


def remove(schedule_id):
    with studio.db() as c:
        init(c)
        changed = c.execute('DELETE FROM schedules15 WHERE id=?', (schedule_id,)).rowcount
    if not changed:
        raise ValueError('找不到排程：' + str(schedule_id))
    return {'removed': schedule_id}


def history(schedule_id=None, limit=20):
    limit = max(1, min(int(limit), 100))
    with studio.db() as c:
        init(c)
        if schedule_id:
            rows = c.execute('''SELECT id, schedule_id, slot, started_at, finished_at, status, changed, summary, detail
                FROM schedule_runs15 WHERE schedule_id=? ORDER BY started_at DESC LIMIT ?''', (schedule_id, limit)).fetchall()
        else:
            rows = c.execute('''SELECT id, schedule_id, slot, started_at, finished_at, status, changed, summary, detail
                FROM schedule_runs15 ORDER BY started_at DESC LIMIT ?''', (limit,)).fetchall()
    keys = ('id', 'schedule_id', 'slot', 'started_at', 'finished_at', 'status', 'changed', 'summary', 'detail')
    out = []
    for r in rows:
        item = dict(zip(keys, r))
        item['changed'] = bool(item['changed'])
        item['detail'] = json.loads(item['detail'])
        out.append(item)
    return out


def compute_slot(schedule, now=None):
    now = time.time() if now is None else float(now)
    daily_at = schedule.get('daily_at')
    if daily_at:
        dt = datetime.datetime.fromtimestamp(now)
        hh, mm = map(int, daily_at.split(':'))
        scheduled_dt = dt.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if dt < scheduled_dt:
            return None
        return scheduled_dt.strftime('%Y%m%dT%H%M')
    bucket = int(now // schedule['interval_s'])
    return f'i{schedule["interval_s"]}-{bucket}'


def _emit_notice(c, topic, schedule_id, state, title, detail):
    personal130.init(c)
    key = uuid.uuid4().hex
    now = int(time.time())
    job_ref = 'sched-' + schedule_id[:24]
    personal130.add_notice(c, key, topic, job_ref, title[:120], detail[:320], now)
    if state in ('waiting_user', 'blocked', 'error', 'done'):
        c.execute('INSERT INTO duo_luna_outbox(id,topic,job,state,created) VALUES(?,?,?,?,?)',
                  (key, topic, job_ref, state, now))
    return key


def _run_collection(schedule, slot):
    import collection14
    tool = schedule['config']['tool']
    view = collection14.enqueue(schedule['topic'], tool, slot)
    return {
        'status': 'ok',
        'changed': False,
        'fingerprint': slot,
        'summary': f'已排入 {tool}（slot {slot}，job {view["id"][:8]}）',
        'detail': {'job': view['id'], 'state': view.get('state'), 'tool': tool, 'slot': slot},
        'notice_state': None,
    }


def _run_quota_monitor(schedule, prev_state):
    import usage
    providers = schedule['config'].get('providers') or ['o', 'g']
    snapshot = {}
    exhausted = {}
    for p in providers:
        data = usage.fetch(p)
        rows = data.get('rows') or []
        is_ex = any(bool(r.get('exhausted')) for r in rows)
        min_left = min((r.get('left') for r in rows if isinstance(r.get('left'), (int, float))), default=None)
        snapshot[p] = {'exhausted': is_ex, 'min_left': min_left, 'status': data.get('status')}
        exhausted[p] = is_ex
    fp = research117.fingerprint(exhausted)
    prev_fp = prev_state.get('last_fingerprint')
    changed = prev_fp is not None and fp != prev_fp
    parts = [f'{p}:{"用盡" if snapshot[p]["exhausted"] else str(snapshot[p]["min_left"])+"%"}' for p in providers]
    summary = '額度狀態 ' + ' · '.join(parts)
    notice_state = None
    if changed:
        notice_state = 'blocked' if all(exhausted.values()) else 'done'
    return {
        'status': 'ok',
        'changed': changed,
        'fingerprint': fp,
        'summary': summary,
        'detail': {'providers': snapshot},
        'notice_state': notice_state,
    }


def _run_ci_watch(schedule, prev_state):
    import ci14
    cfg = schedule['config']
    snap = ci14.refresh(schedule['topic'], cfg['task'], int(cfg['pr']), cfg['base_branch'], cfg['required'])
    status = snap.get('status', 'UNKNOWN')
    fp = research117.fingerprint([snap.get('head'), status, sorted(snap.get('failed') or [])])
    prev_fp = prev_state.get('last_fingerprint')
    changed = prev_fp is not None and fp != prev_fp
    summary = f'PR #{cfg["pr"]} CI {status}' + (f'（失敗：{",".join(snap.get("failed") or [])}）' if snap.get('failed') else '')
    notice_state = None
    if status == 'FAIL' and (changed or prev_fp is None):
        notice_state = 'error'
    elif status == 'CI_PASS' and changed:
        notice_state = 'done'
    return {
        'status': 'ok',
        'changed': changed or (status == 'FAIL' and prev_fp is None),
        'fingerprint': fp,
        'summary': summary,
        'detail': snap,
        'notice_state': notice_state,
    }


def _run_training_monitor(schedule, prev_state):
    topic = schedule['topic']
    stall_s = int(schedule['config'].get('stall_seconds', 1800))
    now = time.time()
    with studio.db() as c:
        rows = c.execute(
            "SELECT id, state, body FROM agent9 WHERE json_extract(body,'$.topic')=? ORDER BY rowid DESC LIMIT 5",
            (topic,)
        ).fetchall()
    active = []
    stalled = []
    latest_state = None
    for jid, state, raw in rows:
        body = json.loads(raw)
        if latest_state is None:
            latest_state = {'id': jid, 'state': state, 'note': (body.get('note') or '')[:120]}
        if state in ('queued', 'busy', 'waiting'):
            events = body.get('events') or []
            last_at = (events[-1].get('at', 0) / 1000.0) if events else (body.get('created', 0) / 1000.0)
            idle = max(0.0, now - last_at) if last_at else 0.0
            entry = {'id': jid, 'state': state, 'idle_s': round(idle, 1)}
            active.append(entry)
            if idle >= stall_s:
                stalled.append(entry)
    log_path = schedule['config'].get('log_file')
    log_info = None
    if log_path:
        p = Path(log_path).expanduser()
        if p.is_file():
            st = p.stat()
            log_info = {'bytes': st.st_size, 'idle_s': round(max(0.0, now - st.st_mtime), 1)}
    state_sig = {
        'latest': latest_state['state'] if latest_state else 'none',
        'latest_id': latest_state['id'] if latest_state else None,
        'stalled': [s['id'] for s in stalled],
    }
    fp = research117.fingerprint(state_sig)
    prev_fp = prev_state.get('last_fingerprint')
    changed = prev_fp is not None and fp != prev_fp
    if stalled:
        summary = f'偵測到 {len(stalled)} 筆任務逾時無進展（>{stall_s}s）'
        notice_state = 'blocked' if (changed or prev_fp is None) else None
    elif active:
        summary = f'{len(active)} 筆任務進行中'
        notice_state = None
    elif latest_state:
        summary = f'最新任務 {latest_state["id"][:8]}：{latest_state["state"]}'
        notice_state = latest_state['state'] if (changed and latest_state['state'] in ('done', 'blocked', 'error')) else None
    else:
        summary = '目前主題無執行中任務'
        notice_state = None
    return {
        'status': 'ok',
        'changed': changed or bool(stalled and prev_fp is None),
        'fingerprint': fp,
        'summary': summary,
        'detail': {'active': active, 'stalled': stalled, 'latest': latest_state, 'log': log_info},
        'notice_state': notice_state,
    }


def run_one(schedule_id, *, slot=None, force=False, now=None):
    now = time.time() if now is None else float(now)
    schedule = get_schedule(schedule_id)
    if not force and not schedule['enabled']:
        return {'schedule_id': schedule_id, 'status': 'skipped', 'reason': 'disabled'}
    # Manual forced runs use a unique slot so two rapid explicit calls inside the
    # same wall-clock second never collide on UNIQUE(schedule_id, slot).
    # Automatic scheduled slots keep exact compute_slot() deduplication unchanged.
    slot = slot or (f'manual-{int(now * 1000)}-{uuid.uuid4().hex[:6]}' if force else compute_slot(schedule, now))
    if not slot:
        return {'schedule_id': schedule_id, 'status': 'skipped', 'reason': 'not_due'}
    run_id = uuid.uuid4().hex
    with studio.db() as c:
        init(c)
        c.execute('BEGIN IMMEDIATE')
        dup = c.execute('SELECT id, status, summary FROM schedule_runs15 WHERE schedule_id=? AND slot=?',
                        (schedule_id, slot)).fetchone()
        if dup:
            return {'schedule_id': schedule_id, 'slot': slot, 'status': 'duplicate', 'run_id': dup[0], 'summary': dup[2]}
        c.execute('''INSERT INTO schedule_runs15
            (id, schedule_id, slot, started_at, finished_at, status, changed, summary, detail)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (run_id, schedule_id, slot, now, now, 'running', 0, '執行中', '{}'))
    prev_state = schedule['state']
    try:
        if schedule['kind'] == 'collection':
            outcome = _run_collection(schedule, slot)
        elif schedule['kind'] == 'quota_monitor':
            outcome = _run_quota_monitor(schedule, prev_state)
        elif schedule['kind'] == 'ci_watch':
            outcome = _run_ci_watch(schedule, prev_state)
        elif schedule['kind'] == 'training_monitor':
            outcome = _run_training_monitor(schedule, prev_state)
        elif schedule['kind'] == 'dual_host_watch':
            import dual_host15
            outcome = dual_host15.watch(schedule['topic'])
        elif schedule['kind'] == 'web_watch':
            import web_watch15
            outcome = web_watch15.run_watch(schedule['id'], schedule['config'])
        elif schedule['kind'] == 'agent_runtime19':
            import runtime19
            runtime = runtime19.step()
            detail = {'skills': runtime['skills'],
                      'dispatch': {key: value['state'] for key, value in runtime.get('dispatch', {}).items()}}
            outcome = {
                'status': 'ok', 'changed': bool(detail.get('skills') or any(value != 'IDLE' for value in detail['dispatch'].values())),
                'detail': detail, 'fingerprint': research117.fingerprint(detail),
                'summary': 'Agent Runtime 已巡檢', 'notice_state': None,
            }
        elif schedule['kind'] == 'research_peer181':
            import peer181
            detail = peer181.tick_all()
            outcome = {
                'status': 'ok', 'changed': bool(detail), 'detail': detail,
                'fingerprint': research117.fingerprint(detail),
                'summary': f"自動互評專案 {len(detail)} 個", 'notice_state': None,
            }
        elif schedule['kind'] == 'research_execution18':
            import director18
            detail = director18.tick_all()
            outcome = {
                'status': 'ok', 'changed': bool(detail), 'detail': detail,
                'fingerprint': research117.fingerprint(detail),
                'summary': f"研究執行專案 {len(detail)} 個", 'notice_state': None,
            }
        elif schedule['kind'] == 'research_agent_dispatch':
            import dispatch17
            detail = dispatch17.tick()
            outcome = {
                'status': 'ok', 'changed': detail['state'] != 'IDLE',
                'fingerprint': research117.fingerprint(detail),
                'detail': {key: detail[key] for key in ('state', 'task') if key in detail},
                'summary': detail['state'], 'notice_state': None,
            }
        elif schedule['kind'] == 'research_worker_health':
            import research17
            detail = research17.tick()
            outcome = {
                'status': 'ok', 'changed': bool(detail['expired_hosts']),
                'fingerprint': research117.fingerprint(detail), 'detail': detail,
                'summary': f"逾期運算主機 {detail['expired_hosts']} 台", 'notice_state': None,
            }
        elif schedule['kind'] == 'research_watchdog':
            import orchestrator16
            wd = orchestrator16.watchdog_tick(
                sync_results=bool(schedule['config'].get('sync_results', True)),
                dispatch=bool(schedule['config'].get('dispatch', False)),
            )
            outcome = {
                'status': 'ok',
                'changed': bool(wd.get('changed')),
                'fingerprint': research117.fingerprint([
                    [(h['id'], h['status'], h['fault_class']) for h in wd.get('hosts', [])],
                    wd.get('healthy_hosts'),
                ]),
                'summary': wd.get('summary', 'Watchdog 完成'),
                'detail': wd,
                'notice_state': None,
            }
        else:
            raise ValueError('未知排程類型：' + schedule['kind'])
    except Exception as exc:
        finished = time.time()
        err = str(exc)[:300]
        failures = int(prev_state.get('consecutive_failures', 0)) + 1
        auto_paused = failures >= schedule['max_failures']
        new_state = {
            **prev_state,
            'last_run': finished,
            'last_slot': slot,
            'last_status': 'error',
            'last_summary': err,
            'consecutive_failures': failures,
        }
        with studio.db() as c:
            init(c)
            c.execute('''UPDATE schedule_runs15 SET finished_at=?, status=?, changed=?, summary=?, detail=? WHERE id=?''',
                      (finished, 'error', 1 if auto_paused else 0, err, json.dumps({'error': err, 'auto_paused': auto_paused}, ensure_ascii=False), run_id))
            c.execute('UPDATE schedules15 SET enabled=?, state=?, updated=? WHERE id=?',
                      (0 if auto_paused else (1 if schedule['enabled'] else 0),
                       json.dumps(new_state, ensure_ascii=False), finished, schedule_id))
            if auto_paused:
                _emit_notice(c, schedule['topic'], schedule_id, 'blocked',
                             f'排程 {schedule_id} 連續失敗已暫停', f'連續失敗 {failures} 次：{err}')
        return {'schedule_id': schedule_id, 'run_id': run_id, 'slot': slot, 'status': 'error',
                'error': err, 'auto_paused': auto_paused}

    finished = time.time()
    new_state = {
        **prev_state,
        'last_run': finished,
        'last_slot': slot,
        'last_status': outcome['status'],
        'last_summary': outcome['summary'],
        'last_fingerprint': outcome['fingerprint'],
        'consecutive_failures': 0,
    }
    notice_id = None
    with studio.db() as c:
        init(c)
        c.execute('''UPDATE schedule_runs15 SET finished_at=?, status=?, changed=?, summary=?, detail=? WHERE id=?''',
                  (finished, outcome['status'], 1 if outcome['changed'] else 0,
                   outcome['summary'], json.dumps(outcome['detail'], ensure_ascii=False), run_id))
        c.execute('UPDATE schedules15 SET state=?, updated=? WHERE id=?',
                  (json.dumps(new_state, ensure_ascii=False), finished, schedule_id))
        if outcome.get('notice_state'):
            notice_id = _emit_notice(c, schedule['topic'], schedule_id, outcome['notice_state'],
                                     f'排程 {schedule_id}', outcome['summary'])
    return {
        'schedule_id': schedule_id,
        'run_id': run_id,
        'slot': slot,
        'status': outcome['status'],
        'changed': outcome['changed'],
        'summary': outcome['summary'],
        'notice_id': notice_id,
    }


def tick(now=None):
    now = time.time() if now is None else float(now)
    results = []
    for item in list_schedules():
        if not item['enabled']:
            continue
        res = run_one(item['id'], now=now)
        if res['status'] not in ('skipped', 'duplicate'):
            results.append(res)
    return {'checked': len(list_schedules()), 'executed': len(results), 'results': results}
