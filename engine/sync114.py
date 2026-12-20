"""Shared topic transcripts, with version checks and idempotent legacy import."""
import hashlib
import json
import re

import agent9
import studio
import workspace11


MAX_TOPIC_BYTES = 12_000_000


def topic_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,119}', value):
        raise ValueError('主題識別碼無效')
    return value


def text(value, limit):
    return value[:limit] if isinstance(value, str) else ''


def topic_body(value):
    if not isinstance(value, dict):
        raise ValueError('主題格式無效')
    rows = value.get('rows')
    if not isinstance(rows, list) or any(
        not isinstance(row, list) or len(row) != 3 or not all(isinstance(field, str) for field in row)
        or row[2] not in ('', 'o', 'g', 'c', 's') for row in rows
    ):
        raise ValueError('對話格式無效')
    roles = value.get('roles')
    notes = value.get('notes')
    runs = value.get('runs')
    pins = value.get('pins')
    body = {
        'title': text(value.get('title'), 200).strip() or '研究筆記',
        'archived': bool(value.get('archived')),
        'rows': rows,
        'previous': text(value.get('previous'), 100_000),
        'objective': text(value.get('objective'), 1800),
        'proof': text(value.get('proof'), 120_000),
        'roles': {key: role for key in 'ogc' if (role := text(roles.get(key), 400))} if isinstance(roles, dict) else {},
        'notes': [{'name': text(note.get('name'), 1000), 'body': text(note.get('body'), 100_000)}
                  for note in (notes[:20] if isinstance(notes, list) else []) if isinstance(note, dict)],
        'runs': runs[:20] if isinstance(runs, list) else [],
        'pins': sorted(set(i for i in (pins if isinstance(pins, list) else [])
                           if type(i) is int and 0 <= i < len(rows))),
    }
    position = value.get('previousIndex')
    if type(position) is int and 0 <= position < len(rows):
        body['previousIndex'] = position
    encoded = encode(body)
    if len(encoded.encode('utf-8')) > MAX_TOPIC_BYTES:
        raise ValueError('單一主題已達 12 MB，請先匯出並整理對話')
    return body


def encode(body):
    return json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def put(c, key, revision, body, *, recovered=False):
    c.execute('INSERT INTO topics114 VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET '
              'revision=excluded.revision, body=excluded.body, recovered=excluded.recovered',
              (key, revision, None if body is None else encode(body), int(recovered)))


def read(c, key):
    row = c.execute('SELECT revision,body,recovered FROM topics114 WHERE id=?', (key,)).fetchone()
    if row:
        revision, body, recovered = row
        return {'id': key, 'revision': revision, 'body': json.loads(body) if body else None,
                'recovered': bool(recovered)}
    return {'id': key, 'revision': 0, 'body': None, 'recovered': False}


def seed(c, key, goal, title=None):
    try:
        topic_id(key)
    except ValueError:
        return
    if not read(c, key)['revision']:
        put(c, key, 1, topic_body({'title': title or text(goal, 60) or '既有研究',
                                   'rows': [], 'objective': goal}), recovered=True)


def init():
    with studio.db() as c:
        c.execute('CREATE TABLE IF NOT EXISTS topics114 (id TEXT PRIMARY KEY, revision INT NOT NULL, body TEXT, recovered INT NOT NULL)')
        for (value,) in c.execute('SELECT record FROM takeover12').fetchall():
            record = json.loads(value)
            seed(c, record['topic'], record['goal'], record['title'])
        for key, goal in c.execute("SELECT json_extract(body,'$.topic'), json_extract(body,'$.goal') "
                                   "FROM agent9 WHERE json_extract(body,'$.topic') IS NOT NULL "
                                   "ORDER BY rowid DESC").fetchall():
            seed(c, key, goal)


def append(c, key, row, *, final=False):
    record = read(c, key)
    body = record['body']
    if body is None:
        raise ValueError('找不到主題')
    body['rows'].append(row)
    if final:
        body.update(previous=row[1], previousIndex=len(body['rows'])-1)
    put(c, key, record['revision']+1, topic_body(body))


def index(c, known):
    if not isinstance(known, dict) or len(known) > 20_000:
        raise ValueError('同步清單無效')
    changed = [(key, rev) for key, rev in c.execute('SELECT id,revision FROM topics114 ORDER BY rowid')
               if known.get(key) != rev]
    # Limit each response to a practical size while allowing a single large topic.
    result = []
    budget = MAX_TOPIC_BYTES
    for key, _ in changed:
        record = read(c, key)
        size = len(encode(record).encode('utf-8'))
        if result and size > budget:
            break
        result.append(record)
        budget -= size
    return result


def stale_prefix(candidate, current):
    keys = ('title', 'objective', 'roles', 'notes', 'runs')
    return all(candidate[k] == current[k] for k in keys) and candidate['rows'] == current['rows'][:len(candidate['rows'])] and candidate['pins'] == [
        pin for pin in current['pins'] if pin < len(candidate['rows'])]


def apply(c, data, *, active=False):
    key = topic_id(data.get('id'))
    expected = data.get('revision')
    if type(expected) is not int or expected < 0:
        raise ValueError('同步版本無效')
    before = read(c, key)
    legacy = data.get('legacy') is True
    value = data.get('body')
    body = topic_body(value) if value is not None else None

    if legacy and not before['revision'] and body:
        folder = workspace11.topic_root(key)
        if not any(folder.iterdir()):
            if (body['title'] in ('研究筆記 01','研究筆記 1') and not body['rows'] and
                    not body['objective'] and not body['previous'] and not body['notes'] and not body['runs']):
                return {'record': before}
            if c.execute('SELECT 1 FROM topics114 WHERE body=? LIMIT 1', (encode(body),)).fetchone():
                return {'record': before}
    if before['body'] == body:
        return {'record': before}
    if legacy and before['revision'] and body is not None:
        if before['body'] is None:
            return {'record': before}
        if before['recovered'] and not active:
            expected = before['revision']
        elif stale_prefix(body, before['body']):
            return {'record': before}
        elif stale_prefix(before['body'], body) and not active:
            expected = before['revision']
    if expected != before['revision']:
        if body is None:
            return {'record': before, 'conflict': True}
        # A lost HTTP response or repeat migration returns exactly the same copy.
        token = hashlib.sha256((key+'\n'+encode(body)).encode()).hexdigest()[:32]
        copy = 'conflict-'+token
        if not read(c, copy)['revision']:
            body['title'] = body['title'][:189]+' · 同步副本'
            put(c, copy, 1, body)
        return {'record': before, 'copy': read(c, copy)}
    if active and body is None:
        raise ValueError('主題有進行中的討論，請先停止或等候完成')
    put(c, key, expected+1, body)
    released = 0
    if body is None:
        for table in ('duo_agenda','duo_sources','duo_inbox','duo_luna_outbox','duo_memory14'):
            if c.execute('SELECT 1 FROM sqlite_master WHERE name=?',(table,)).fetchone():
                c.execute(f'DELETE FROM {table} WHERE topic=?',(key,))
        if c.execute("SELECT 1 FROM sqlite_master WHERE name='chatgpt_topics'").fetchone():
            c.execute('DELETE FROM chatgpt_topics WHERE topic=?',(key,))
        if c.execute("SELECT 1 FROM sqlite_master WHERE name='chatgpt_conflicts'").fetchone():
            c.execute('DELETE FROM chatgpt_conflicts WHERE topic=?',(key,))
        if c.execute("SELECT 1 FROM sqlite_master WHERE name='chatgpt_conflicts14'").fetchone():
            c.execute('DELETE FROM chatgpt_conflicts14 WHERE topic=?',(key,))
        for (raw,) in c.execute("SELECT body FROM agent9 WHERE json_extract(body,'$.topic')=?", (key,)).fetchall():
            record = json.loads(raw)
            record['topic'] = None
            agent9.save(c, record)
            released += 1
    return {'record': read(c, key), 'released': released}
