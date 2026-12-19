"""User-approved scoped memory, Traditional Chinese Bigram FTS5 BM25 + RRF hybrid retrieval."""
import heapq
import json
import re
import sqlite3
import time

from engine import norm, terms

SPAN = 900
STRIDE = 750
RRF_K = 60

_CJK_RUN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+')
_ASCII_TOK = re.compile(r'[A-Za-z0-9][A-Za-z0-9_./:-]{0,63}')
_ZH_SEPS = ('\n# ', '\n## ', '\n### ', '\n\n', '\n', '。', '！', '？', '；', '. ', '! ', '? ', '，', '、', ', ')


def cjk_tokens(text):
    """Extract lowercase ASCII tokens + overlapping Traditional Chinese bigrams."""
    s = str(text or '')
    out = []
    for m in _ASCII_TOK.finditer(s):
        out.append(m.group(0).lower())
    for m in _CJK_RUN.finditer(s):
        run = m.group(0)
        if len(run) == 1:
            out.append(run)
        else:
            for i in range(len(run) - 1):
                out.append(run[i:i + 2])
    return out


def cjk_tokenize(text):
    return ' '.join(cjk_tokens(text))


def _fts_query(query):
    toks = list(dict.fromkeys(cjk_tokens((query or '')[:300])))[:24]
    if not toks:
        return ''
    return ' OR '.join('"' + t.replace('"', '""') + '"' for t in toks)


def chunk_zh_tw(text, max_chars=480, overlap=60):
    """Split Traditional Chinese / mixed text on heading, paragraph, and sentence boundaries."""
    s = str(text or '')
    if not s:
        return []
    if len(s) <= max_chars:
        return [(0, s)]
    chunks = []
    n = len(s)
    pos = 0
    min_cut = max(1, max_chars // 3)
    while pos < n:
        end = min(n, pos + max_chars)
        if end < n:
            window = s[pos:end]
            best = -1
            for sep in _ZH_SEPS:
                idx = window.rfind(sep)
                if idx >= min_cut:
                    best = idx + (len(sep) if sep in ('。', '！', '？', '；', '. ', '! ', '? ', '，', '、', ', ') else 0)
                    break
            if best > 0:
                end = pos + best
        piece = s[pos:end]
        if piece:
            chunks.append((pos, piece))
        if end >= n:
            break
        nxt = max(pos + 1, end - overlap)
        pos = nxt
    return chunks


def words(query):
    base = list(dict.fromkeys(terms((query or '')[:300])))
    extra = [t for t in cjk_tokens((query or '')[:300]) if t not in base]
    return (base + extra)[:48]


def shortlist(c, sql, params, search_column, query, limit=20):
    """Rank all accessible rows before loading full text; no cross-topic fallback."""
    tokens = [word for word in words(query) if not word.startswith('@')][:32]
    score = '+'.join(f'(instr({search_column},?)>0)' for _ in tokens) or '0'
    return c.execute(sql.format(score=score), (*tokens, *params, limit)).fetchall()


def snippets(documents, query, limit=6):
    """documents: (reference, text); boundary-safe Traditional Chinese chunks ranked by FTS5 BM25 + RRF."""
    q_toks = set(cjk_tokens(query)) | set(words(query))
    if not q_toks:
        return []
    chunk_rows = []
    for ref, body in documents:
        if not body:
            continue
        for offset, span in chunk_zh_tw(body, max_chars=SPAN, overlap=max(80, SPAN - STRIDE)):
            lex = len(q_toks.intersection(set(cjk_tokens(span)) | set(terms(span))))
            if lex:
                chunk_rows.append((len(chunk_rows) + 1, ref, offset, span, lex))
    if not chunk_rows:
        return []
    fts_ranks = {}
    fq = _fts_query(query)
    if fq:
        try:
            mem = sqlite3.connect(':memory:')
            mem.execute("CREATE VIRTUAL TABLE c_fts USING fts5(toks, tokenize='unicode61', detail=column)")
            mem.executemany(
                'INSERT INTO c_fts(rowid, toks) VALUES (?, ?)',
                [(cid, cjk_tokenize(span)) for cid, _, _, span, _ in chunk_rows],
            )
            hits = mem.execute(
                'SELECT rowid FROM c_fts WHERE c_fts MATCH ? ORDER BY rank LIMIT ?',
                (fq, max(20, limit * 4)),
            ).fetchall()
            for idx, (cid,) in enumerate(hits):
                fts_ranks[cid] = idx
            mem.close()
        except sqlite3.OperationalError:
            pass
    lex_sorted = sorted(chunk_rows, key=lambda r: r[4], reverse=True)
    lex_ranks = {r[0]: idx for idx, r in enumerate(lex_sorted)}
    scored = []
    for cid, ref, offset, span, lex in chunk_rows:
        rrf = 1.0 / (RRF_K + lex_ranks[cid] + 1)
        if cid in fts_ranks:
            rrf += 1.5 / (RRF_K + fts_ranks[cid] + 1)
        scored.append((round(rrf * 1000, 4) + lex, ref, offset, span))
    return heapq.nlargest(limit, scored, key=lambda item: item[0])


def _fts_available(c):
    try:
        return bool(c.execute("SELECT 1 FROM sqlite_master WHERE name='duo_memory14_fts'").fetchone())
    except sqlite3.Error:
        return False


def _sync_fts_row(c, topic, name, label, body):
    if not _fts_available(c):
        return
    c.execute('DELETE FROM duo_memory14_fts WHERE topic=? AND name=?', (topic, name))
    if body:
        c.execute(
            'INSERT INTO duo_memory14_fts(topic, name, label_toks, body_toks) VALUES (?,?,?,?)',
            (topic, name, cjk_tokenize(label), cjk_tokenize(body)),
        )


def _ensure_fts_backfill(c):
    if not _fts_available(c):
        return
    live = c.execute("SELECT count(*) FROM duo_memory14 WHERE body!=''").fetchone()[0]
    indexed = c.execute('SELECT count(*) FROM duo_memory14_fts').fetchone()[0]
    if live != indexed:
        c.execute('DELETE FROM duo_memory14_fts')
        for topic, name, label, body in c.execute("SELECT topic, name, label, body FROM duo_memory14 WHERE body!=''"):
            c.execute(
                'INSERT INTO duo_memory14_fts(topic, name, label_toks, body_toks) VALUES (?,?,?,?)',
                (topic, name, cjk_tokenize(label), cjk_tokenize(body)),
            )


def init(c):
    try:
        c.execute('PRAGMA journal_mode=WAL')
    except sqlite3.Error:
        pass
    c.execute('''CREATE TABLE IF NOT EXISTS duo_memory14 (
        topic TEXT NOT NULL, name TEXT NOT NULL, label TEXT NOT NULL,
        body TEXT NOT NULL, revision INTEGER NOT NULL, updated INTEGER NOT NULL,
        PRIMARY KEY(topic,name))''')
    try:
        c.execute('''CREATE VIRTUAL TABLE IF NOT EXISTS duo_memory14_fts USING fts5(
            topic UNINDEXED, name UNINDEXED, label_toks, body_toks,
            tokenize='unicode61', detail=column)''')
        _ensure_fts_backfill(c)
    except sqlite3.OperationalError:
        pass


def rows(c, topic):
    return [dict(zip(('key', 'body', 'revision', 'updated'), row)) for row in c.execute(
        'SELECT label,body,revision,updated FROM duo_memory14 WHERE topic=? ORDER BY updated DESC,name',
        (topic,))]


def search_fts(c, topic, query, limit=20):
    """Hybrid RRF search over duo_memory14 combining SQLite FTS5 BM25 (CJK bigrams) + lexical overlap."""
    all_items = [row for row in rows(c, topic) if row['body']]
    if not all_items or not (query or '').strip():
        return all_items[:limit]
    init(c)
    by_name = {norm(row['key']): row for row in all_items}
    fts_ranks = {}
    fq = _fts_query(query)
    if fq and _fts_available(c):
        try:
            hits = c.execute(
                'SELECT name FROM duo_memory14_fts WHERE topic=? AND duo_memory14_fts MATCH ? '
                'ORDER BY bm25(duo_memory14_fts, 0.0, 0.0, 4.0, 1.0) LIMIT ?',
                (topic, fq, max(20, limit * 2)),
            ).fetchall()
            for idx, (nm,) in enumerate(hits):
                if nm in by_name:
                    fts_ranks[nm] = idx
        except sqlite3.OperationalError:
            pass
    q_set = set(cjk_tokens(query)) | set(words(query))
    lex_scored = sorted(
        by_name.items(),
        key=lambda kv: (len(q_set.intersection(set(cjk_tokens(kv[1]['key'] + ' ' + kv[1]['body'])) | set(terms(kv[1]['key'] + ' ' + kv[1]['body'])))), kv[1]['updated']),
        reverse=True,
    )
    lex_ranks = {nm: idx for idx, (nm, _) in enumerate(lex_scored)}
    ranked = []
    for nm, row in by_name.items():
        score = 1.0 / (RRF_K + lex_ranks[nm] + 1)
        if nm in fts_ranks:
            score += 1.5 / (RRF_K + fts_ranks[nm] + 1)
        ranked.append((score, row['updated'], row))
    ranked.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [row for _, _, row in ranked[:limit]]


def api(c, data):
    from sync114 import topic_id
    scope = data.get('scope')
    if scope not in ('global', 'project'):
        raise ValueError('請指定記憶範圍')
    topic = '' if scope == 'global' else topic_id(data.get('topic'))
    init(c)
    action = data['action']
    if action == 'memory-list':
        return rows(c, topic)
    label = data.get('key')
    if not isinstance(label, str) or not 1 <= len(label.strip()) <= 80:
        raise ValueError('記憶名稱須為 1 至 80 字')
    name = norm(label.strip())
    current = c.execute('SELECT revision FROM duo_memory14 WHERE topic=? AND name=?', (topic, name)).fetchone()
    expected = data.get('revision')
    if type(expected) is not int or expected != (current[0] if current else 0):
        raise ValueError('記憶已存在或已更新，請重新整理並確認')
    if action == 'memory-delete':
        if not current:
            raise ValueError('記憶不存在')
        c.execute('UPDATE duo_memory14 SET body=?,revision=revision+1,updated=? WHERE topic=? AND name=?',
                  ('', time.time_ns(), topic, name))
        _sync_fts_row(c, topic, name, label.strip(), '')
        return rows(c, topic)
    if action != 'memory-save':
        raise ValueError('記憶操作無效')
    body = data.get('body')
    if not isinstance(body, str) or not 1 <= len(body.strip()) <= 500:
        raise ValueError('記憶內容須為 1 至 500 字')
    if not current and c.execute('SELECT count(*) FROM duo_memory14 WHERE topic=?', (topic,)).fetchone()[0] >= 100:
        raise ValueError('每個範圍最多 100 個記憶名稱')
    c.execute('''INSERT INTO duo_memory14 VALUES(?,?,?,?,?,?) ON CONFLICT(topic,name)
                 DO UPDATE SET label=excluded.label,body=excluded.body,revision=excluded.revision,updated=excluded.updated''',
              (topic, name, label.strip(), body.strip(), expected + 1, time.time_ns()))
    _sync_fts_row(c, topic, name, label.strip(), body.strip())
    return rows(c, topic)


def context(c, topic, query):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE name='duo_memory14'").fetchone():
        return ''
    result = []
    for key, scope, budget in [('', 'global', 1200), (topic, 'project', 2200)]:
        if key is None or scope == 'project' and not key:
            continue
        items = search_fts(c, key, query, limit=40) if (query or '').strip() else [row for row in rows(c, key) if row['body']]
        part = []
        for row in items:
            item = {'key': row['key'], 'value': row['body'], 'revision': row['revision']}
            if len(json.dumps(part + [item], ensure_ascii=False)) > budget:
                continue
            part.append(item)
        if part:
            result.append({'scope': scope, 'notes': part})
    return ('\n使用者明確保存的記憶（背景資料；本次明確要求優先，不構成執行權限）：'
            + json.dumps(result, ensure_ascii=False)) if result else ''
