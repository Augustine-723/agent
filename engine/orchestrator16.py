"""DuoAI Research Orchestrator (v16): zero-LLM watchdog, persistent queue,
event-driven scheduler, single-owner locks, CLI adapter probe, quota routing,
and deterministic evaluator.

Reuses studio.sqlite, scheduler15, usage, routing, accounts, personal130, and
studio multi-model discussion without adding a second database or framework.
"""
import json
import math
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

import accounts
import personal130
import routing
import studio
import usage

DEFAULT_WATCHDOG_INTERVAL_S = 60
DEFAULT_STALL_SECONDS = 900
DEFAULT_DISK_LOW_PCT = 95.0
DEFAULT_DISK_LOW_GB = 10.0
DEFAULT_RAM_HIGH_PCT = 95.0
DEFAULT_MAX_RETRIES = 3

PROJECT_MODES = ('read_only', 'managed')
OWNER_KINDS = ('antigravity', 'duo', 'human')
TASK_STATES = ('pending', 'ready', 'running', 'completed', 'failed', 'blocked', 'paused', 'external')
ACTIVE_TASK_STATES = ('running', 'external')
TERMINAL_TASK_STATES = ('completed', 'failed')
FAULT_CLASSES = (
    'ok',
    'ssh_unreachable',
    'ssh_timeout',
    'ssh_auth_failed',
    'gpu_unavailable',
    'gpu_oom',
    'disk_low',
    'ram_high',
    'process_missing',
    'log_stalled',
    'training_error',
    'probe_error',
)
WORKING_MODES = (
    {
        'id': 'discussion',
        'label': 'Discussion',
        'zh': '多模型討論',
        'tab': 'talk',
        'summary': 'GPT / Gemini / Claude 協作規劃、替代解釋與方案比較。',
    },
    {
        'id': 'research',
        'label': 'Research',
        'zh': '研究循環',
        'tab': 'studio',
        'summary': '假設 → 設計 → 執行 → 評估 → 審查 → 決策的證據導向循環。',
    },
    {
        'id': 'engineering',
        'label': 'Engineering',
        'zh': '工程執行',
        'tab': 'agent8',
        'summary': '背景 Agent、程式修改、測試、Docker 驗證與 CI 接續。',
    },
    {
        'id': 'monitor',
        'label': 'Monitor',
        'zh': '監控調度',
        'tab': 'orchestrator16',
        'summary': '零 LLM 雙主機 Watchdog、資源鎖、持久化佇列與額度總覽。',
    },
    {
        'id': 'review',
        'label': 'Review',
        'zh': '品質審查',
        'tab': 'evidence',
        'summary': '研究品質評分、證據核查、實驗對照與重大決策歷史。',
    },
)
LOOP_STAGES = ('hypothesis', 'design', 'execute', 'evaluate', 'review', 'decision')
DIFFICULTY_LEVELS = ('simple', 'complex', 'critical')
DEFAULT_MAX_COMPLEXITY = 3
DEFAULT_MAX_RUNS_PER_PROJECT = 50
ERROR_LOG_RE = re.compile(
    r'(Traceback \(most recent call last\)|CUDA out of memory|OOM|Killed process|'
    r'MemoryError|RuntimeError:|FATAL|Segmentation fault|core dumped)',
    re.IGNORECASE,
)
FATAL_BENIGN_RE = re.compile(r'CUDA_ERROR_NO_DEVICE: no CUDA-capable device', re.IGNORECASE)
SAFE_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,119}$')

# Read-only remote/local telemetry probe executed with zero mutations.
_PROBE_PY = r"""
import json, os, pathlib, re, shutil, socket, subprocess, time

def run(cmd, timeout=6):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except Exception as exc:
        return -1, '', str(exc)

info = {
    'at': time.time(),
    'hostname': socket.gethostname(),
    'cpu_cores': os.cpu_count() or 0,
    'loadavg': None,
    'ram': None,
    'disk': None,
    'gpu': None,
    'tmux_sessions': [],
    'python_procs': [],
    'logs': [],
}

try:
    la = os.getloadavg()
    info['loadavg'] = [round(la[0], 2), round(la[1], 2), round(la[2], 2)]
except Exception:
    pass

try:
    mem = {}
    for line in pathlib.Path('/proc/meminfo').read_text().splitlines():
        parts = line.split()
        if len(parts) >= 2:
            mem[parts[0].rstrip(':')] = int(parts[1]) * 1024
    total = mem.get('MemTotal', 0)
    avail = mem.get('MemAvailable', mem.get('MemFree', 0))
    if total > 0:
        used = total - avail
        info['ram'] = {
            'total_gb': round(total / (1024**3), 2),
            'used_gb': round(used / (1024**3), 2),
            'avail_gb': round(avail / (1024**3), 2),
            'used_pct': round(100.0 * used / total, 1),
        }
except Exception:
    pass

try:
    du = shutil.disk_usage(os.path.expanduser('~'))
    info['disk'] = {
        'total_gb': round(du.total / (1024**3), 2),
        'free_gb': round(du.free / (1024**3), 2),
        'used_pct': round(100.0 * (du.total - du.free) / du.total, 1) if du.total else 0.0,
    }
except Exception:
    pass

smi = shutil.which('nvidia-smi')
if not smi and os.path.isfile('/usr/lib/wsl/lib/nvidia-smi'):
    smi = '/usr/lib/wsl/lib/nvidia-smi'
if smi:
    rc, out, err = run([smi, '--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu', '--format=csv,noheader,nounits'], timeout=6)
    gpus = []
    if rc == 0:
        for line in out.strip().splitlines():
            cols = [c.strip() for c in line.split(',')]
            if len(cols) >= 5:
                try:
                    mem_used = float(cols[2])
                    mem_total = float(cols[3])
                    gpus.append({
                        'name': cols[0],
                        'util_pct': float(cols[1]),
                        'mem_used_mib': int(mem_used),
                        'mem_total_mib': int(mem_total),
                        'mem_pct': round(100.0 * mem_used / mem_total, 1) if mem_total > 0 else 0.0,
                        'temp_c': float(cols[4]),
                    })
                except ValueError:
                    pass
    info['gpu'] = {'available': bool(gpus), 'source': smi, 'devices': gpus, 'error': (err.strip()[:120] if rc != 0 else '')}
else:
    info['gpu'] = {'available': False, 'source': None, 'devices': [], 'error': 'nvidia-smi not found'}

rc, out, _ = run(['tmux', 'ls', '-F', '#{session_name}'], timeout=5)
if rc == 0:
    info['tmux_sessions'] = [s.strip() for s in out.splitlines() if s.strip()][:20]

rc, out, _ = run(['ps', '-eo', 'pid,pcpu,pmem,etime,args'], timeout=5)
if rc == 0:
    match_re = re.compile(r'(final_cc|train|r2d2|r2d3|ppo|eval|dagger|collect|obj_|e59|e69|Duo\.py|agy\s+--hub)', re.I)
    procs = []
    for line in out.splitlines()[1:]:
        if 'multiprocessing.' in line or 'grep ' in line or '_PROBE_PY' in line:
            continue
        if match_re.search(line):
            parts = line.strip().split(None, 4)
            if len(parts) == 5:
                procs.append({
                    'pid': int(parts[0]) if parts[0].isdigit() else 0,
                    'cpu_pct': float(parts[1]) if re.match(r'^[\d.]+$', parts[1]) else 0.0,
                    'mem_pct': float(parts[2]) if re.match(r'^[\d.]+$', parts[2]) else 0.0,
                    'etime': parts[3],
                    'cmd': parts[4][:180],
                })
    info['python_procs'] = procs[:20]

log_dirs = __LOG_DIRS__
now = time.time()
logs = []
for raw_dir in log_dirs:
    d = pathlib.Path(os.path.expanduser(raw_dir))
    if not d.is_dir():
        continue
    files = [p for p in d.iterdir() if p.is_file() and p.suffix in ('.log', '.status')]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    for p in files[:6]:
        try:
            st = p.stat()
            tail = ''
            error_hit = ''
            with p.open('rb') as f:
                size = st.st_size
                f.seek(max(0, size - 4096))
                chunk = f.read().decode('utf-8', errors='replace')
            lines = [ln.strip() for ln in chunk.splitlines() if ln.strip()]
            if lines:
                tail = lines[-1][:200]
                for ln in reversed(lines[-20:]):
                    if re.search(r'Traceback \(most recent call last\)|CUDA out of memory|MemoryError|RuntimeError:|FATAL|Segmentation fault', ln, re.I):
                        if 'CUDA_ERROR_NO_DEVICE' not in ln:
                            error_hit = ln[:200]
                            break
            logs.append({
                'path': str(p),
                'name': p.name,
                'size': size,
                'mtime': st.st_mtime,
                'idle_s': round(max(0.0, now - st.st_mtime), 1),
                'tail': tail,
                'error': error_hit,
            })
        except OSError:
            pass
logs.sort(key=lambda x: x['mtime'], reverse=True)
info['logs'] = logs[:8]
print(json.dumps(info, ensure_ascii=False))
"""

_adapter_cache = {'at': 0.0, 'data': None}
UI_CACHE_TTL_S = 15.0
_ui_cache_lock = threading.Lock()
_ui_cache = {}
_ui_inflight = {}


def invalidate_ui_cache():
    with _ui_cache_lock:
        _ui_cache.clear()


def _cached_ui_call(key, ttl_s, loader, *, force=False):
    """Short-TTL cache with single-flight request coalescing scoped by studio.ROOT."""
    cache_key = (str(studio.ROOT), key)
    if not force:
        with _ui_cache_lock:
            entry = _ui_cache.get(cache_key)
            if entry and (time.monotonic() - entry['mono']) < ttl_s:
                return dict(entry['value'], cached=True, cached_at=entry['at'])
            event = _ui_inflight.get(cache_key)
            is_owner = event is None
            if is_owner:
                event = threading.Event()
                _ui_inflight[cache_key] = event
        if not is_owner:
            event.wait(timeout=15.0)
            with _ui_cache_lock:
                entry = _ui_cache.get(cache_key)
                if entry:
                    return dict(entry['value'], cached=True, cached_at=entry['at'])
    else:
        is_owner = False
    try:
        value = loader()
        now_wall = time.time()
        with _ui_cache_lock:
            _ui_cache[cache_key] = {'mono': time.monotonic(), 'at': now_wall, 'value': value}
        return dict(value, cached=False, cached_at=now_wall)
    finally:
        if not force and is_owner:
            with _ui_cache_lock:
                ev = _ui_inflight.pop(cache_key, None)
            if ev:
                ev.set()


def init(c):
    """Create orchestrator tables inside the existing studio.sqlite database."""
    c.execute('''CREATE TABLE IF NOT EXISTS orch_projects (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        goal TEXT NOT NULL,
        metric_key TEXT NOT NULL,
        metric_op TEXT NOT NULL,
        target_value REAL NOT NULL,
        mode TEXT NOT NULL DEFAULT 'read_only',
        owner TEXT NOT NULL DEFAULT 'antigravity',
        config TEXT NOT NULL DEFAULT '{}',
        best_result TEXT,
        last_eval TEXT,
        created REAL NOT NULL,
        updated REAL NOT NULL
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS orch_hosts (
        id TEXT PRIMARY KEY,
        label TEXT NOT NULL,
        role TEXT NOT NULL,
        transport TEXT NOT NULL,
        ssh_alias TEXT,
        config TEXT NOT NULL DEFAULT '{}',
        snapshot TEXT,
        status TEXT NOT NULL DEFAULT 'unknown',
        fault_class TEXT NOT NULL DEFAULT 'ok',
        consecutive_failures INTEGER NOT NULL DEFAULT 0,
        retry_after REAL NOT NULL DEFAULT 0,
        updated REAL NOT NULL
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS orch_queue (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL,
        title TEXT NOT NULL,
        kind TEXT NOT NULL DEFAULT 'experiment',
        owner TEXT NOT NULL DEFAULT 'duo',
        host_id TEXT,
        priority INTEGER NOT NULL DEFAULT 50,
        status TEXT NOT NULL DEFAULT 'pending',
        depends_on TEXT NOT NULL DEFAULT '[]',
        resource_lock TEXT,
        command TEXT,
        checkpoint_path TEXT,
        result_path TEXT,
        result_summary TEXT,
        retry_count INTEGER NOT NULL DEFAULT 0,
        max_retries INTEGER NOT NULL DEFAULT 3,
        fault_class TEXT,
        external_ref TEXT,
        created REAL NOT NULL,
        updated REAL NOT NULL
    )''')
    c.execute('CREATE INDEX IF NOT EXISTS orch_queue_proj ON orch_queue(project_id, status, priority DESC)')
    c.execute('''CREATE TABLE IF NOT EXISTS orch_locks (
        lock_key TEXT PRIMARY KEY,
        owner_kind TEXT NOT NULL,
        owner_id TEXT NOT NULL,
        task_id TEXT,
        host_id TEXT,
        acquired_at REAL NOT NULL,
        expires_at REAL,
        note TEXT NOT NULL DEFAULT ''
    )''')
    c.execute('''CREATE TABLE IF NOT EXISTS orch_events (
        id TEXT PRIMARY KEY,
        project_id TEXT,
        kind TEXT NOT NULL,
        severity TEXT NOT NULL,
        host_id TEXT,
        task_id TEXT,
        fault_class TEXT,
        message TEXT NOT NULL,
        detail TEXT NOT NULL DEFAULT '{}',
        created REAL NOT NULL
    )''')
    c.execute('CREATE INDEX IF NOT EXISTS orch_events_created ON orch_events(created DESC)')
    c.execute('''CREATE TABLE IF NOT EXISTS orch_decisions (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL,
        trigger TEXT NOT NULL,
        verdict TEXT NOT NULL,
        summary TEXT NOT NULL,
        studio_job_id TEXT,
        status TEXT NOT NULL DEFAULT 'recorded',
        detail TEXT NOT NULL DEFAULT '{}',
        created REAL NOT NULL
    )''')
    c.execute('CREATE INDEX IF NOT EXISTS orch_decisions_proj ON orch_decisions(project_id, created DESC)')
    c.execute('''CREATE TABLE IF NOT EXISTS orch_hypotheses (
        id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL,
        fingerprint TEXT NOT NULL,
        statement TEXT NOT NULL,
        complexity_level INTEGER NOT NULL DEFAULT 1,
        stage TEXT NOT NULL DEFAULT 'hypothesis',
        status TEXT NOT NULL DEFAULT 'active',
        evidence_summary TEXT NOT NULL DEFAULT '',
        linked_task_id TEXT,
        decision TEXT,
        created REAL NOT NULL,
        updated REAL NOT NULL,
        UNIQUE(project_id, fingerprint)
    )''')
    c.execute('CREATE INDEX IF NOT EXISTS orch_hyp_proj ON orch_hypotheses(project_id, updated DESC)')


def _safe_id(value, label='id'):
    if not isinstance(value, str) or not SAFE_ID_RE.fullmatch(value):
        raise ValueError(f'{label} 格式無效')
    return value


def _record_event(c, kind, severity, message, *, project_id=None, host_id=None,
                  task_id=None, fault_class=None, detail=None, now=None):
    init(c)
    ts = time.time() if now is None else float(now)
    eid = uuid.uuid4().hex[:16]
    c.execute(
        '''INSERT INTO orch_events
           (id, project_id, kind, severity, host_id, task_id, fault_class, message, detail, created)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        (eid, project_id, kind, severity, host_id, task_id, fault_class,
         str(message)[:300], json.dumps(detail or {}, ensure_ascii=False), ts),
    )
    return eid


def _emit_luna(c, topic, ref_id, state, title, detail):
    personal130.init(c)
    key = uuid.uuid4().hex
    now = int(time.time())
    job_ref = 'orch-' + str(ref_id)[:24]
    personal130.add_notice(c, key, topic, job_ref, title[:120], detail[:320], now)
    if state in ('waiting_user', 'blocked', 'error', 'done'):
        c.execute('INSERT INTO duo_luna_outbox(id,topic,job,state,created) VALUES(?,?,?,?,?)',
                  (key, topic, job_ref, state, now))
    return key


def _compare_metric(value, target, op):
    if op == '>=':
        return value >= target
    if op == '>':
        return value > target
    if op == '<=':
        return value <= target
    if op == '<':
        return value < target
    return False


def _is_better(candidate, current, op, min_delta=0.0):
    if current is None:
        return True
    if op in ('>=', '>'):
        return candidate > current + min_delta
    return candidate < current - min_delta


# ---------------------------------------------------------------------------
# Projects & Single-Owner Locks
# ---------------------------------------------------------------------------

def upsert_project(project_id, name, goal, *, metric_key='success_rate', metric_op='>=',
                   target_value=0.75, mode='read_only', owner='antigravity', config=None):
    _safe_id(project_id, 'project_id')
    if mode not in PROJECT_MODES:
        raise ValueError('mode 必須為 read_only 或 managed')
    if owner not in OWNER_KINDS:
        raise ValueError('owner 必須為 antigravity、duo 或 human')
    if metric_op not in ('>=', '>', '<=', '<'):
        raise ValueError('metric_op 無效')
    now = time.time()
    cfg = dict(config or {})
    with studio.db() as c:
        init(c)
        row = c.execute('SELECT best_result, last_eval, created FROM orch_projects WHERE id=?', (project_id,)).fetchone()
        best_raw = row[0] if row else None
        eval_raw = row[1] if row else None
        created = row[2] if row else now
        c.execute(
            '''INSERT OR REPLACE INTO orch_projects
               (id, name, goal, metric_key, metric_op, target_value, mode, owner, config, best_result, last_eval, created, updated)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (project_id, name[:120], goal[:500], metric_key[:64], metric_op, float(target_value),
             mode, owner, json.dumps(cfg, ensure_ascii=False), best_raw, eval_raw, created, now),
        )
    return get_project(project_id)


def _project_row(row):
    keys = ('id', 'name', 'goal', 'metric_key', 'metric_op', 'target_value',
            'mode', 'owner', 'config', 'best_result', 'last_eval', 'created', 'updated')
    item = dict(zip(keys, row))
    item['config'] = json.loads(item['config'])
    item['best_result'] = json.loads(item['best_result']) if item['best_result'] else None
    item['last_eval'] = json.loads(item['last_eval']) if item['last_eval'] else None
    return item


def get_project(project_id):
    with studio.db() as c:
        init(c)
        row = c.execute('SELECT * FROM orch_projects WHERE id=?', (project_id,)).fetchone()
    if not row:
        raise ValueError('找不到研究專案：' + str(project_id))
    return _project_row(row)


def list_projects():
    with studio.db() as c:
        init(c)
        rows = c.execute('SELECT * FROM orch_projects ORDER BY created ASC').fetchall()
    return [_project_row(r) for r in rows]


def acquire_lock(lock_key, owner_kind, owner_id, *, task_id=None, host_id=None,
                 ttl_s=None, note='', now=None):
    """Acquire an exclusive single-owner lock; fails if held by a different owner."""
    _safe_id(lock_key, 'lock_key')
    if owner_kind not in OWNER_KINDS:
        raise ValueError('owner_kind 無效')
    ts = time.time() if now is None else float(now)
    expires = (ts + float(ttl_s)) if ttl_s else None
    with studio.db() as c:
        init(c)
        c.execute('BEGIN IMMEDIATE')
        row = c.execute('SELECT owner_kind, owner_id, expires_at FROM orch_locks WHERE lock_key=?', (lock_key,)).fetchone()
        if row:
            ex_kind, ex_owner, ex_exp = row
            expired = ex_exp is not None and ex_exp <= ts
            if not expired and (ex_kind != owner_kind or ex_owner != owner_id):
                raise ValueError(f'資源鎖 {lock_key} 目前由 {ex_kind}:{ex_owner} 持有，拒絕重複控制')
        c.execute(
            '''INSERT OR REPLACE INTO orch_locks
               (lock_key, owner_kind, owner_id, task_id, host_id, acquired_at, expires_at, note)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
            (lock_key, owner_kind, owner_id, task_id, host_id, ts, expires, str(note)[:240]),
        )
    invalidate_ui_cache()
    return {'lock_key': lock_key, 'owner_kind': owner_kind, 'owner_id': owner_id, 'expires_at': expires}


def release_lock(lock_key, owner_kind=None, owner_id=None):
    with studio.db() as c:
        init(c)
        row = c.execute('SELECT owner_kind, owner_id FROM orch_locks WHERE lock_key=?', (lock_key,)).fetchone()
        if not row:
            return {'released': False, 'lock_key': lock_key}
        if owner_kind and row[0] != owner_kind:
            raise ValueError(f'無權釋放 {lock_key}（目前持有者 {row[0]}:{row[1]}）')
        if owner_id and row[1] != owner_id:
            raise ValueError(f'無權釋放 {lock_key}（目前持有者 {row[0]}:{row[1]}）')
        c.execute('DELETE FROM orch_locks WHERE lock_key=?', (lock_key,))
    invalidate_ui_cache()
    return {'released': True, 'lock_key': lock_key}


def list_locks(now=None):
    ts = time.time() if now is None else float(now)
    with studio.db() as c:
        init(c)
        rows = c.execute('SELECT * FROM orch_locks ORDER BY acquired_at DESC').fetchall()
    keys = ('lock_key', 'owner_kind', 'owner_id', 'task_id', 'host_id', 'acquired_at', 'expires_at', 'note')
    out = []
    for r in rows:
        item = dict(zip(keys, r))
        if item['expires_at'] is not None and item['expires_at'] <= ts:
            continue
        out.append(item)
    return out


# ---------------------------------------------------------------------------
# Hosts & Research Watchdog (Zero-LLM)
# ---------------------------------------------------------------------------

def upsert_host(host_id, label, *, role='worker', transport='local', ssh_alias=None, config=None):
    _safe_id(host_id, 'host_id')
    if transport not in ('local', 'ssh'):
        raise ValueError('transport 必須為 local 或 ssh')
    if transport == 'ssh' and not ssh_alias:
        raise ValueError('ssh 主機需指定 ssh_alias')
    now = time.time()
    cfg = dict(config or {})
    with studio.db() as c:
        init(c)
        row = c.execute('SELECT snapshot, status, fault_class, consecutive_failures, retry_after FROM orch_hosts WHERE id=?', (host_id,)).fetchone()
        snap, status, fault, fails, retry = row if row else (None, 'unknown', 'ok', 0, 0.0)
        c.execute(
            '''INSERT OR REPLACE INTO orch_hosts
               (id, label, role, transport, ssh_alias, config, snapshot, status, fault_class, consecutive_failures, retry_after, updated)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (host_id, label[:80], role[:40], transport, ssh_alias,
             json.dumps(cfg, ensure_ascii=False), snap, status, fault, fails, retry, now),
        )
    return get_host(host_id)


def _host_row(row):
    keys = ('id', 'label', 'role', 'transport', 'ssh_alias', 'config', 'snapshot',
            'status', 'fault_class', 'consecutive_failures', 'retry_after', 'updated')
    item = dict(zip(keys, row))
    item['config'] = json.loads(item['config'])
    item['snapshot'] = json.loads(item['snapshot']) if item['snapshot'] else None
    return item


def get_host(host_id):
    with studio.db() as c:
        init(c)
        row = c.execute('SELECT * FROM orch_hosts WHERE id=?', (host_id,)).fetchone()
    if not row:
        raise ValueError('找不到主機：' + str(host_id))
    return _host_row(row)


def list_hosts():
    with studio.db() as c:
        init(c)
        rows = c.execute('SELECT * FROM orch_hosts ORDER BY id ASC').fetchall()
    return [_host_row(r) for r in rows]


def _is_training_process(proc):
    """Return True only for actual training/eval workers, not Duo services or probes."""
    cmd = str((proc or {}).get('cmd') or '')
    if not cmd:
        return False
    ignore = (
        'Duo.py', 'agy --hub', 'duoctl.py', 'unittest', 'pytest',
        'python -c', 'python3 -c', 'sqlite3', 'bash -c', 'grep ',
    )
    return not any(tok in cmd for tok in ignore)


def _latest_log_completed(logs):
    """Return True if the newest .status file marks DONE and is not older than the newest .log."""
    log_items = [lg for lg in logs if str(lg.get('name', '')).endswith('.log')]
    status_items = [lg for lg in logs if str(lg.get('name', '')).endswith('.status')]
    if not log_items or not status_items:
        return False
    newest_log_mtime = max(float(lg.get('mtime') or 0.0) for lg in log_items)
    for st in status_items:
        tail = str(st.get('tail') or '').strip().upper()
        st_mtime = float(st.get('mtime') or 0.0)
        if tail.startswith('DONE') and st_mtime >= newest_log_mtime - 600.0:
            return True
    return False


def _tailscale_peer_info(target):
    """Read-only Tailscale peer status lookup (never mutates network config)."""
    try:
        p = subprocess.run(
            ['tailscale', 'status', '--json'],
            capture_output=True, text=True, timeout=4, stdin=subprocess.DEVNULL,
        )
        if p.returncode != 0:
            return None
        data = json.loads(p.stdout)
        needle = str(target or '').lower()
        for peer in (data.get('Peer') or {}).values():
            host_name = str(peer.get('HostName') or '').lower()
            dns_name = str(peer.get('DNSName') or '').lower()
            ips = [str(x) for x in (peer.get('TailscaleIPs') or [])]
            if needle and (needle == host_name or needle in dns_name or needle in ips):
                return {
                    'hostname': peer.get('HostName'),
                    'os': peer.get('OS'),
                    'online': bool(peer.get('Online')),
                    'last_seen': peer.get('LastSeen'),
                    'active': bool(peer.get('Active')),
                    'ips': ips,
                }
        return None
    except Exception:
        return None


def classify_expected_host_state(host, *, now=None, stale_snapshot_s=600.0):
    """Determine expected host state from ownership, jobs, locks, heartbeat, and intent."""
    ts = time.time() if now is None else float(now)
    hid = host['id']
    cfg = host.get('config') or {}
    snap = host.get('snapshot') or {}
    snap_at = float(snap.get('at') or 0.0)
    snap_fresh = bool(snap_at and (ts - snap_at) <= stale_snapshot_s)

    with studio.db() as c:
        init(c)
        active_jobs = c.execute(
            "SELECT COUNT(*) FROM orch_queue WHERE host_id=? AND status='running'", (hid,)
        ).fetchone()[0]
        queued_jobs = c.execute(
            "SELECT COUNT(*) FROM orch_queue WHERE host_id=? AND status IN ('pending','ready')", (hid,)
        ).fetchone()[0]
        active_locks = c.execute(
            "SELECT COUNT(*) FROM orch_locks WHERE host_id=? AND (expires_at IS NULL OR expires_at > ?)",
            (hid, ts),
        ).fetchone()[0]

    if active_jobs > 0 or active_locks > 0:
        return {
            'state': 'active_workload',
            'active_jobs': active_jobs,
            'queued_jobs': queued_jobs,
            'active_locks': active_locks,
            'snapshot_fresh': snap_fresh,
        }
    if queued_jobs > 0:
        return {
            'state': 'queued_workload',
            'active_jobs': 0,
            'queued_jobs': queued_jobs,
            'active_locks': 0,
            'snapshot_fresh': snap_fresh,
        }
    if host.get('role') == 'controller' or cfg.get('expected_online'):
        return {
            'state': 'expected_online',
            'active_jobs': 0,
            'queued_jobs': 0,
            'active_locks': 0,
            'snapshot_fresh': snap_fresh,
        }
    if host.get('role') == 'worker' and not snap_fresh:
        return {
            'state': 'unknown_availability',
            'active_jobs': 0,
            'queued_jobs': 0,
            'active_locks': 0,
            'snapshot_fresh': False,
        }
    return {
        'state': 'optional_standby',
        'active_jobs': 0,
        'queued_jobs': 0,
        'active_locks': 0,
        'snapshot_fresh': snap_fresh,
    }


def diagnose_host_incident(host, fault, detail_msg, *, tailscale_fn=None, now=None):
    """Deterministic Detect -> Classify -> Diagnose -> Recover -> Verify -> Learn receipt."""
    expected = classify_expected_host_state(host, now=now)
    is_optional = (host.get('role') == 'worker')
    snap = host.get('snapshot') or {}
    had_active_tmux = bool(snap.get('tmux_sessions'))
    ts_lookup = tailscale_fn or _tailscale_peer_info
    peer = None
    if fault in ('ssh_timeout', 'ssh_unreachable'):
        peer = ts_lookup(host.get('ssh_alias') or host.get('id'))

    # Never downgrade a host with active/queued jobs or locks to standby!
    if expected['state'] in ('active_workload', 'queued_workload'):
        return {
            'code': f"{fault}_{expected['state']}",
            'expected_state': expected['state'],
            'recommended_status': 'fault',
            'summary': f"主機仍有 {expected['active_jobs']} 筆執行中／{expected['queued_jobs']} 筆排隊任務或 {expected['active_locks']} 個資源鎖，不可視為待機。",
            'recovery_action': 'escalate_diagnostic_agent',
            'verification': '保留 checkpoint 與鎖；待診斷任務確認連線或恢復排程。',
            'learned': '不得僅因舊 tmux 快照為空而將持有任務或資源鎖的節點標為待機。',
            'tailscale_peer': peer,
            'retry_paused': False,
        }

    if fault in ('ssh_timeout', 'ssh_unreachable') and is_optional and peer and not peer.get('online') and not had_active_tmux:
        return {
            'code': 'wsl_standby',
            'expected_state': 'optional_standby',
            'recommended_status': 'standby',
            'summary': '選用 Worker 在 Tailscale 離線且無活躍任務／資源鎖（可能為 WSL2 閒置休眠）；已轉為待機，停止密集重試。',
            'recovery_action': 'standby_backoff_300s',
            'verification': '每 300 秒低頻探測一次；恢復上線即自動轉回 online。',
            'learned': '不對閒置離線的選用 Worker 進行無上限重試或 LLM 診斷，且不嘗試未授權的遠端喚醒或重開機。',
            'tailscale_peer': peer,
            'retry_paused': True,
        }
    if fault in ('ssh_timeout', 'ssh_unreachable') and peer and peer.get('online'):
        return {
            'code': 'ssh_service_unreachable',
            'expected_state': expected['state'],
            'recommended_status': 'fault',
            'summary': 'Tailscale 節點在線但 SSH 逾時，可能為 sshd 停止或防火牆阻擋。',
            'recovery_action': 'escalate_diagnostic_agent',
            'verification': '依退避視窗重試 SSH；持續失敗則分派診斷任務檢視 sshd。',
            'learned': '網路層可達但 TCP/22 不可達，應歸類為 SSH 服務異常而非主機關機。',
            'tailscale_peer': peer,
            'retry_paused': False,
        }
    return {
        'code': fault,
        'expected_state': expected['state'],
        'recommended_status': 'fault',
        'summary': detail_msg,
        'recovery_action': 'bounded_retry_backoff' if expected['state'] == 'optional_standby' else 'escalate_diagnostic_agent',
        'verification': '依指數退避重試並於恢復後記錄 watchdog_recovered 收據。',
        'learned': '保留有限重試上限，避免重複呼叫 LLM 診斷相同未解事件。',
        'tailscale_peer': peer,
        'retry_paused': False,
    }


def dispatch_incident_agent_task(host, fault, diagnosis, *, now=None):
    """Deduplicated incident-to-agent dispatch reusing orch_queue & adaptive_route.

    Never creates recursive incidents, never calls LLMs when quota is exhausted,
    and never mutates read_only external projects or locks.
    """
    ts = time.time() if now is None else float(now)
    hid = host.get('id')
    if not hid or fault == 'ok' or diagnosis.get('recommended_status') == 'standby':
        return {'dispatched': False, 'reason': 'no_escalation_needed'}

    incident_key = f'incident:{hid}:{fault}'
    # Ensure internal managed system project exists without touching any user/external project.
    with studio.db() as c:
        init(c)
        if not c.execute("SELECT 1 FROM orch_projects WHERE id='duo-incidents'").fetchone():
            c.execute(
                '''INSERT INTO orch_projects
                   (id, name, goal, metric_key, metric_op, target_value, mode, owner, config, best_result, last_eval, created, updated)
                   VALUES ('duo-incidents', 'DuoAI Incidents', '自主故障診斷與證據保存', 'resolved', '>=', 1.0, 'managed', 'duo', '{}', NULL, NULL, ?, ?)''',
                (ts, ts),
            )
        existing = c.execute(
            "SELECT id, status FROM orch_queue WHERE project_id='duo-incidents' AND external_ref=?",
            (incident_key,),
        ).fetchone()
        if existing and existing[1] in ('pending', 'ready', 'running', 'blocked'):
            return {'dispatched': False, 'reason': 'deduplicated_existing', 'incident_id': incident_key, 'task_id': existing[0]}

    route = adaptive_route('complex', project_id='duo-incidents')
    if route.get('quota_all_exhausted'):
        with studio.db() as c:
            init(c)
            _record_event(
                c, 'incident_quota_paused', 'warn',
                f'事件 {incident_key} 需診斷，但所有模型額度耗盡；維持決定性退避並暫停 AI 診斷。',
                project_id='duo-incidents', host_id=hid, fault_class=fault,
                detail={'incident_id': incident_key, 'diagnosis': diagnosis}, now=ts,
            )
        return {'dispatched': False, 'reason': 'quota_exhausted', 'incident_id': incident_key, 'route': route}

    task = enqueue_task(
        'duo-incidents',
        f'[診斷] {hid} · {diagnosis["code"]}',
        kind='incident_diagnosis',
        owner='duo',
        host_id=hid,
        priority=90,
        external_ref=incident_key,
        result_summary={'incident_id': incident_key, 'diagnosis': diagnosis, 'route': route},
    )
    with studio.db() as c:
        init(c)
        _record_event(
            c, 'incident_agent_dispatched', 'warn',
            f'事件 {incident_key} 已自動派發診斷任務 {task["id"]}（策略：{route["strategy"]}）',
            project_id='duo-incidents', host_id=hid, task_id=task['id'], fault_class=fault,
            detail={'incident_id': incident_key, 'route': route, 'diagnosis': diagnosis}, now=ts,
        )
    return {
        'dispatched': True,
        'incident_id': incident_key,
        'task_id': task['id'],
        'route': route,
        'diagnosis': diagnosis,
    }


def _host_connectivity(host):
    """Derive host reachability independently from watchdog training-health faults."""
    status = host.get('status')
    fault = host.get('fault_class') or 'ok'
    if status == 'standby':
        return 'standby'
    if fault in ('ssh_unreachable', 'ssh_timeout', 'ssh_auth_failed', 'probe_error'):
        return 'offline'
    if status in ('online', 'degraded', 'fault') and host.get('snapshot'):
        return 'online'
    return 'unknown'


def classify_host_fault(snapshot, config=None, probe_error=None):
    """Classify host health deterministically with zero LLM calls."""
    cfg = config or {}
    if probe_error:
        low = probe_error.lower()
        if 'timeout' in low or 'timed out' in low:
            return 'ssh_timeout', probe_error[:180]
        if 'permission denied' in low or 'authentication' in low or 'host key' in low:
            return 'ssh_auth_failed', probe_error[:180]
        if 'could not resolve' in low or 'connection refused' in low or 'no route' in low or 'unreachable' in low or 'ssh' in low:
            return 'ssh_unreachable', probe_error[:180]
        return 'probe_error', probe_error[:180]
    if not snapshot:
        return 'probe_error', '缺少主機遙測資料'

    # Training error takes precedence over stalled logs.
    for lg in snapshot.get('logs') or []:
        err = lg.get('error') or ''
        if err and not FATAL_BENIGN_RE.search(err):
            if 'out of memory' in err.lower() or 'oom' in err.lower():
                return 'gpu_oom', f"{lg.get('name')}: {err[:120]}"
            return 'training_error', f"{lg.get('name')}: {err[:120]}"

    disk = snapshot.get('disk') or {}
    disk_low_pct = float(cfg.get('disk_low_pct', DEFAULT_DISK_LOW_PCT))
    disk_low_gb = float(cfg.get('disk_low_gb', DEFAULT_DISK_LOW_GB))
    if disk and (disk.get('used_pct', 0) >= disk_low_pct or disk.get('free_gb', 999) < disk_low_gb):
        return 'disk_low', f"磁碟空間不足（剩餘 {disk.get('free_gb')} GB，已用 {disk.get('used_pct')}%）"

    ram = snapshot.get('ram') or {}
    ram_high_pct = float(cfg.get('ram_high_pct', DEFAULT_RAM_HIGH_PCT))
    if ram and ram.get('used_pct', 0) >= ram_high_pct:
        return 'ram_high', f"記憶體使用過高（{ram.get('used_pct')}%）"

    gpu = snapshot.get('gpu') or {}
    if cfg.get('require_gpu', True) and not gpu.get('available'):
        return 'gpu_unavailable', gpu.get('error') or 'GPU 不可用'

    # Check expected tmux sessions if configured.
    expected_sessions = cfg.get('expected_tmux') or []
    active_sessions = set(snapshot.get('tmux_sessions') or [])
    missing = [s for s in expected_sessions if s not in active_sessions]
    if missing:
        return 'process_missing', '缺少預期 tmux session：' + ', '.join(missing)

    # Check log heartbeat only when actual training processes exist and latest run is not DONE.
    stall_s = float(cfg.get('stall_seconds', DEFAULT_STALL_SECONDS))
    active_procs = [p for p in (snapshot.get('python_procs') or []) if _is_training_process(p)]
    all_logs = list(snapshot.get('logs') or [])
    logs = [lg for lg in all_logs if str(lg.get('name', '')).endswith('.log')]
    if active_procs and logs and not _latest_log_completed(all_logs):
        freshest = min(float(lg.get('idle_s', 0)) for lg in logs)
        if freshest >= stall_s:
            return 'log_stalled', f'最新訓練日誌已 {int(freshest)} 秒未更新（門檻 {int(stall_s)} 秒）'

    return 'ok', '主機健康'


def probe_host(host):
    """Execute a read-only telemetry probe against a local or SSH host."""
    log_dirs = list((host.get('config') or {}).get('log_dirs') or [])
    script = _PROBE_PY.replace('__LOG_DIRS__', json.dumps(log_dirs))
    t0 = time.monotonic()
    timeout_s = int((host.get('config') or {}).get('timeout_s', 12))
    try:
        if host['transport'] == 'local':
            cmd = ['python3', '-c', script]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, stdin=subprocess.DEVNULL)
        else:
            alias = host['ssh_alias']
            # Strict BatchMode read-only probe: never bypasses auth or prompts.
            cmd = [
                'ssh',
                '-o', 'BatchMode=yes',
                '-o', 'ConnectTimeout=5',
                '-o', 'ServerAliveInterval=5',
                '-o', 'ServerAliveCountMax=1',
                alias,
                'python3 -',
            ]
            proc = subprocess.run(cmd, input=script, capture_output=True, text=True, timeout=timeout_s)
        latency_ms = round((time.monotonic() - t0) * 1000.0, 1)
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or f'rc={proc.returncode}').strip()
            return None, latency_ms, err[:240]
        data = json.loads(proc.stdout.strip().splitlines()[-1])
        data['latency_ms'] = latency_ms
        return data, latency_ms, None
    except subprocess.TimeoutExpired:
        return None, round((time.monotonic() - t0) * 1000.0, 1), f'probe timeout after {timeout_s}s'
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return None, round((time.monotonic() - t0) * 1000.0, 1), str(exc)[:240]


def watchdog_tick(now=None, *, sync_results=True, dispatch=False):
    """Run one zero-LLM watchdog cycle over all registered hosts and projects."""
    ts = time.time() if now is None else float(now)
    hosts = list_hosts()
    host_reports = []
    anomalies = []
    changed = False

    for host in hosts:
        hid = host['id']
        prev_fault = host['fault_class']
        prev_status = host['status']
        prev_fails = int(host['consecutive_failures'])
        max_retries = int((host.get('config') or {}).get('max_retries', DEFAULT_MAX_RETRIES))
        prev_retry_after = float(host.get('retry_after') or 0.0)

        # Honor backoff / standby pause window instead of hammering SSH every 60s.
        if prev_status == 'standby' and prev_retry_after > ts:
            host_reports.append({
                'id': hid,
                'label': host['label'],
                'status': 'standby',
                'fault_class': prev_fault,
                'message': '選用 Worker 待機中（依退避視窗暫停密集重試）',
                'latency_ms': None,
                'retries': prev_fails,
                'skipped_backoff': True,
            })
            continue

        snapshot, latency_ms, err = probe_host(host)
        fault, detail_msg = classify_host_fault(snapshot, host.get('config'), err)
        diagnosis = None

        if fault == 'ok':
            new_status = 'online'
            new_fails = 0
            retry_after = 0.0
        else:
            new_fails = min(prev_fails + 1, max_retries)
            if new_fails >= max_retries:
                diagnosis = diagnose_host_incident(host, fault, detail_msg, now=ts)
                new_status = diagnosis['recommended_status']
                retry_after = ts + 300.0
                if new_status == 'fault' and diagnosis.get('recovery_action') == 'escalate_diagnostic_agent':
                    dispatch_incident_agent_task(host, fault, diagnosis, now=ts)
            else:
                new_status = 'degraded'
                retry_after = ts + min(300.0, 30.0 * (2 ** (new_fails - 1)))
            if new_status != 'standby':
                anomalies.append({'host_id': hid, 'fault_class': fault, 'message': detail_msg, 'retries': new_fails})

        if fault != prev_fault or new_status != prev_status:
            changed = True

        with studio.db() as c:
            init(c)
            c.execute(
                '''UPDATE orch_hosts
                   SET snapshot=?, status=?, fault_class=?, consecutive_failures=?, retry_after=?, updated=?
                   WHERE id=?''',
                (json.dumps(snapshot, ensure_ascii=False) if snapshot else host['snapshot'] and json.dumps(host['snapshot'], ensure_ascii=False),
                 new_status, fault, new_fails, retry_after, ts, hid),
            )
            if fault != prev_fault or new_status != prev_status:
                if fault == 'ok' and prev_fault != 'ok':
                    _record_event(c, 'watchdog_recovered', 'info',
                                  f'主機 {host["label"]} 已恢復正常（原：{prev_fault}）',
                                  host_id=hid, fault_class='ok', detail={'latency_ms': latency_ms}, now=ts)
                    _emit_luna(c, 'research', hid, 'done', f'主機恢復：{host["label"]}', detail_msg)
                elif new_status == 'standby':
                    _record_event(c, 'watchdog_standby', 'info',
                                  f'主機 {host["label"]} 轉為待機 [{diagnosis["code"]}]：{diagnosis["summary"]}',
                                  host_id=hid, fault_class=fault,
                                  detail={'diagnosis': diagnosis, 'retries': new_fails, 'max_retries': max_retries}, now=ts)
                elif fault != 'ok' and fault != prev_fault:
                    sev = 'error' if new_status == 'fault' else 'warn'
                    _record_event(c, 'watchdog_fault', sev,
                                  f'主機 {host["label"]} 異常 [{fault}]：{detail_msg}（第 {new_fails}/{max_retries} 次）',
                                  host_id=hid, fault_class=fault,
                                  detail={'latency_ms': latency_ms, 'retries': new_fails, 'max_retries': max_retries, 'diagnosis': diagnosis}, now=ts)
                    if new_status == 'fault':
                        _emit_luna(c, 'research', hid, 'blocked', f'主機故障：{host["label"]}', f'[{fault}] {detail_msg}')

        host_reports.append({
            'id': hid,
            'label': host['label'],
            'status': new_status,
            'fault_class': fault,
            'message': detail_msg,
            'latency_ms': latency_ms,
            'retries': new_fails,
        })

    sync_summary = []
    if sync_results:
        for proj in list_projects():
            res = collect_project_results(proj['id'], now=ts)
            if res.get('updated_count', 0) or res.get('best_changed'):
                changed = True
                eval_res = evaluate_project(proj['id'], auto_discuss=bool(proj['config'].get('auto_discuss')), now=ts)
                res['evaluation'] = eval_res
            sync_summary.append(res)

    dispatch_summary = []
    if dispatch:
        for proj in list_projects():
            if proj['mode'] == 'managed':
                dispatch_summary.append(dispatch_next(proj['id'], now=ts))

    healthy = sum(1 for r in host_reports if r['status'] == 'online')
    summary = f'主機健康 {healthy}/{len(host_reports)}'
    if anomalies:
        summary += ' · 異常：' + ', '.join(f'{a["host_id"]}:{a["fault_class"]}' for a in anomalies)
    return {
        'status': 'ok',
        'changed': changed,
        'summary': summary,
        'healthy_hosts': healthy,
        'total_hosts': len(host_reports),
        'hosts': host_reports,
        'anomalies': anomalies,
        'sync': sync_summary,
        'dispatched': dispatch_summary,
        'checked_at': ts,
    }


# ---------------------------------------------------------------------------
# Persistent Research Queue & Event-Driven Scheduler
# ---------------------------------------------------------------------------

def enqueue_task(project_id, title, *, task_id=None, kind='experiment', owner='duo',
                 host_id=None, priority=50, status='pending', depends_on=None,
                 resource_lock=None, command=None, checkpoint_path=None,
                 result_path=None, result_summary=None, max_retries=3, external_ref=None):
    _safe_id(project_id, 'project_id')
    if owner not in OWNER_KINDS:
        raise ValueError('owner 無效')
    if status not in TASK_STATES:
        raise ValueError('status 無效')
    deps = list(dict.fromkeys(depends_on or []))
    now = time.time()
    tid = _safe_id(task_id, 'task_id') if task_id else 't-' + uuid.uuid4().hex[:10]
    with studio.db() as c:
        init(c)
        if not c.execute('SELECT 1 FROM orch_projects WHERE id=?', (project_id,)).fetchone():
            raise ValueError('找不到研究專案：' + project_id)
        if external_ref:
            dup = c.execute('SELECT id FROM orch_queue WHERE project_id=? AND external_ref=?',
                            (project_id, external_ref)).fetchone()
            if dup:
                return get_task(dup[0])
        if status == 'pending' and not deps:
            status = 'ready'
        c.execute(
            '''INSERT INTO orch_queue
               (id, project_id, title, kind, owner, host_id, priority, status, depends_on,
                resource_lock, command, checkpoint_path, result_path, result_summary,
                retry_count, max_retries, fault_class, external_ref, created, updated)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, NULL, ?, ?, ?)''',
            (tid, project_id, title[:160], kind[:40], owner, host_id, int(priority), status,
             json.dumps(deps), resource_lock,
             json.dumps(command, ensure_ascii=False) if command is not None else None,
             checkpoint_path, result_path,
             json.dumps(result_summary, ensure_ascii=False) if result_summary is not None else None,
             max(0, int(max_retries)), external_ref, now, now),
        )
        _record_event(c, 'task_enqueued', 'info', f'排入任務 {tid}：{title[:80]}',
                      project_id=project_id, host_id=host_id, task_id=tid, now=now)
    return get_task(tid)


def _task_row(row):
    keys = ('id', 'project_id', 'title', 'kind', 'owner', 'host_id', 'priority', 'status',
            'depends_on', 'resource_lock', 'command', 'checkpoint_path', 'result_path',
            'result_summary', 'retry_count', 'max_retries', 'fault_class', 'external_ref',
            'created', 'updated')
    item = dict(zip(keys, row))
    item['depends_on'] = json.loads(item['depends_on'])
    item['command'] = json.loads(item['command']) if item['command'] else None
    item['result_summary'] = json.loads(item['result_summary']) if item['result_summary'] else None
    return item


def get_task(task_id):
    with studio.db() as c:
        init(c)
        row = c.execute('SELECT * FROM orch_queue WHERE id=?', (task_id,)).fetchone()
    if not row:
        raise ValueError('找不到任務：' + str(task_id))
    return _task_row(row)


def list_tasks(project_id=None):
    with studio.db() as c:
        init(c)
        if project_id:
            rows = c.execute(
                'SELECT * FROM orch_queue WHERE project_id=? ORDER BY priority DESC, created ASC',
                (project_id,),
            ).fetchall()
        else:
            rows = c.execute('SELECT * FROM orch_queue ORDER BY priority DESC, created ASC').fetchall()
    return [_task_row(r) for r in rows]


def _promote_ready_tasks(c, project_id, now):
    rows = c.execute('SELECT id, status, depends_on FROM orch_queue WHERE project_id=?', (project_id,)).fetchall()
    completed = {r[0] for r in rows if r[1] == 'completed'}
    promoted = []
    for tid, st, raw_deps in rows:
        if st != 'pending':
            continue
        deps = json.loads(raw_deps)
        if all(d in completed for d in deps):
            c.execute("UPDATE orch_queue SET status='ready', updated=? WHERE id=?", (now, tid))
            promoted.append(tid)
    return promoted


def complete_task(task_id, result_summary=None, *, checkpoint_path=None, status='completed',
                  fault_class=None, auto_evaluate=True, now=None):
    """Collect task result, release Duo lock, unlock dependents, and trigger evaluation."""
    if status not in ('completed', 'failed', 'blocked'):
        raise ValueError('完成狀態無效')
    ts = time.time() if now is None else float(now)
    task = get_task(task_id)
    with studio.db() as c:
        init(c)
        c.execute(
            '''UPDATE orch_queue
               SET status=?, result_summary=?, checkpoint_path=COALESCE(?, checkpoint_path),
                   fault_class=?, updated=?
               WHERE id=?''',
            (status, json.dumps(result_summary, ensure_ascii=False) if result_summary is not None else None,
             checkpoint_path, fault_class, ts, task_id),
        )
        if task.get('resource_lock') and task['owner'] == 'duo':
            c.execute("DELETE FROM orch_locks WHERE lock_key=? AND owner_kind='duo' AND task_id=?",
                      (task['resource_lock'], task_id))
        promoted = _promote_ready_tasks(c, task['project_id'], ts) if status == 'completed' else []
        _record_event(
            c, 'task_' + status, 'info' if status == 'completed' else 'warn',
            f'任務 {task_id} 狀態：{status}' + (f'（解鎖：{",".join(promoted)}）' if promoted else ''),
            project_id=task['project_id'], host_id=task.get('host_id'), task_id=task_id,
            fault_class=fault_class, detail=result_summary or {}, now=ts,
        )
    if status == 'completed' and result_summary:
        _maybe_update_best(task['project_id'], task_id, result_summary, checkpoint_path or task.get('checkpoint_path'), ts)
    eval_res = evaluate_project(task['project_id'], now=ts) if auto_evaluate else None
    return {'task': get_task(task_id), 'promoted': promoted, 'evaluation': eval_res}


def _matches_metric_filter(metrics, filt):
    if not isinstance(metrics, dict):
        return False
    if not filt:
        return True
    for k, expected in filt.items():
        if metrics.get(k) != expected:
            return False
    return True


def _maybe_update_best(project_id, source_id, metrics, artifact_path=None, now=None):
    if not isinstance(metrics, dict):
        return False
    proj = get_project(project_id)
    filt = (proj.get('config') or {}).get('metric_filter')
    if not _matches_metric_filter(metrics, filt):
        return False
    key = proj['metric_key']
    val = metrics.get(key)
    if not isinstance(val, (int, float)) or isinstance(val, bool) or not math.isfinite(val):
        return False
    cur = proj['best_result']
    cur_val = cur.get('value') if isinstance(cur, dict) else None
    if _is_better(float(val), cur_val, proj['metric_op']):
        ts = time.time() if now is None else float(now)
        best = {
            'source': source_id,
            'metric_key': key,
            'value': float(val),
            'metrics': metrics,
            'artifact_path': artifact_path,
            'recorded_at': ts,
        }
        with studio.db() as c:
            init(c)
            c.execute('UPDATE orch_projects SET best_result=?, updated=? WHERE id=?',
                      (json.dumps(best, ensure_ascii=False), ts, project_id))
            _record_event(c, 'best_improved', 'info',
                          f'專案 {proj["name"]} 最佳成果更新：{key}={val:.4f}（{source_id}）',
                          project_id=project_id, detail=best, now=ts)
        return True
    return False


def dispatch_next(project_id, *, executor=None, now=None):
    """Event-driven scheduler step for a managed project. Respects single-owner locks."""
    ts = time.time() if now is None else float(now)
    proj = get_project(project_id)
    if proj['mode'] != 'managed':
        return {'status': 'skipped', 'reason': 'read_only_mode', 'project_id': project_id}

    with studio.db() as c:
        init(c)
        # Refuse dispatch if another owner (e.g. antigravity) locks the whole project.
        proj_lock = c.execute('SELECT owner_kind, owner_id, expires_at FROM orch_locks WHERE lock_key=?',
                              (f'project:{project_id}',)).fetchone()
        if proj_lock and (proj_lock[2] is None or proj_lock[2] > ts) and proj_lock[0] != 'duo':
            return {'status': 'blocked', 'reason': f'locked_by_{proj_lock[0]}', 'owner': proj_lock[1]}
        _promote_ready_tasks(c, project_id, ts)
        candidates = c.execute(
            "SELECT * FROM orch_queue WHERE project_id=? AND status='ready' AND owner='duo' ORDER BY priority DESC, created ASC",
            (project_id,),
        ).fetchall()

    for row in candidates:
        task = _task_row(row)
        lock_key = task.get('resource_lock')
        try:
            if lock_key:
                acquire_lock(lock_key, 'duo', f'orch:{project_id}', task_id=task['id'],
                             host_id=task.get('host_id'), note=f'task {task["id"]}', now=ts)
        except ValueError:
            continue
        with studio.db() as c:
            init(c)
            c.execute("UPDATE orch_queue SET status='running', updated=? WHERE id=?", (ts, task['id']))
            _record_event(c, 'task_dispatched', 'info',
                          f'排程派工 {task["id"]}：{task["title"]}',
                          project_id=project_id, host_id=task.get('host_id'), task_id=task['id'], now=ts)
        if executor is not None:
            result = executor(get_task(task['id']))
            return {'status': 'dispatched', 'task_id': task['id'], 'executor_result': result}
        return {'status': 'dispatched', 'task_id': task['id'], 'task': get_task(task['id'])}

    return {'status': 'idle', 'reason': 'no_ready_unlocked_task', 'project_id': project_id}


def collect_project_results(project_id, now=None):
    """Read-only scan of configured result_dirs & log_dirs to track external runs."""
    ts = time.time() if now is None else float(now)
    proj = get_project(project_id)
    cfg = proj.get('config') or {}
    result_dirs = cfg.get('result_dirs') or []
    updated_count = 0
    best_changed = False
    scanned = 0

    for raw_dir in result_dirs:
        base = Path(os.path.expanduser(raw_dir))
        if not base.is_dir():
            continue
        for run_dir in sorted(base.iterdir()):
            if not run_dir.is_dir():
                continue
            val_file = None
            for fname in ('val_best.json', 'results.json', 'metrics.json'):
                cand = run_dir / fname
                if cand.is_file():
                    val_file = cand
                    break
            if not val_file:
                continue
            scanned += 1
            try:
                metrics = json.loads(val_file.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if not isinstance(metrics, dict):
                continue
            ext_ref = f'{base.name}/{run_dir.name}'
            ckpt = run_dir / 'best_model.keras'
            ckpt_str = str(ckpt) if ckpt.is_file() else None
            mtime = val_file.stat().st_mtime
            if _maybe_update_best(project_id, ext_ref, metrics, ckpt_str, mtime):
                best_changed = True
            with studio.db() as c:
                init(c)
                existing = c.execute(
                    'SELECT id, result_summary FROM orch_queue WHERE project_id=? AND external_ref=?',
                    (project_id, ext_ref),
                ).fetchone()
                summary_json = json.dumps(metrics, ensure_ascii=False)
                if not existing:
                    tid = 'ext-' + re.sub(r'[^A-Za-z0-9_.-]+', '-', ext_ref)[:48]
                    c.execute(
                        '''INSERT OR IGNORE INTO orch_queue
                           (id, project_id, title, kind, owner, host_id, priority, status, depends_on,
                            resource_lock, command, checkpoint_path, result_path, result_summary,
                            retry_count, max_retries, fault_class, external_ref, created, updated)
                           VALUES (?, ?, ?, 'training', 'antigravity', 'host-a', 50, 'external', '[]',
                                   NULL, NULL, ?, ?, ?, 0, 0, NULL, ?, ?, ?)''',
                        (tid, project_id, f'[外部] {run_dir.name}', ckpt_str, str(val_file),
                         summary_json, ext_ref, mtime, ts),
                    )
                    updated_count += 1
                elif existing[1] != summary_json:
                    c.execute(
                        'UPDATE orch_queue SET result_summary=?, checkpoint_path=?, updated=? WHERE id=?',
                        (summary_json, ckpt_str, ts, existing[0]),
                    )
                    updated_count += 1

    return {'project_id': project_id, 'scanned': scanned, 'updated_count': updated_count, 'best_changed': best_changed}


# ---------------------------------------------------------------------------
# Phase 2 Addition: Stale Task Recovery & Finite Retry
# ---------------------------------------------------------------------------

def recover_stale_tasks(project_id=None, *, stale_seconds=1800, now=None):
    """Recover Duo-owned running tasks that stalled or whose host entered fault.

    Never touches externally owned (Antigravity) tasks or read_only projects.
    """
    ts = time.time() if now is None else float(now)
    host_states = {h['id']: h['status'] for h in list_hosts()}
    proj_modes = {p['id']: p['mode'] for p in list_projects()}
    recovered = []
    blocked = []

    with studio.db() as c:
        init(c)
        if project_id:
            rows = c.execute(
                "SELECT * FROM orch_queue WHERE project_id=? AND status='running' AND owner='duo'",
                (project_id,),
            ).fetchall()
        else:
            rows = c.execute("SELECT * FROM orch_queue WHERE status='running' AND owner='duo'").fetchall()

        for row in rows:
            task = _task_row(row)
            if proj_modes.get(task['project_id']) != 'managed':
                continue
            idle_s = ts - float(task['updated'])
            host_fault = host_states.get(task.get('host_id')) == 'fault'
            if not host_fault and idle_s < stale_seconds:
                continue
            retries = int(task['retry_count']) + 1
            max_r = int(task['max_retries'])
            fault = 'ssh_unreachable' if host_fault else 'log_stalled'
            if task.get('resource_lock'):
                c.execute(
                    "DELETE FROM orch_locks WHERE lock_key=? AND owner_kind='duo' AND task_id=?",
                    (task['resource_lock'], task['id']),
                )
            if retries <= max_r:
                c.execute(
                    "UPDATE orch_queue SET status='ready', retry_count=?, fault_class=?, updated=? WHERE id=?",
                    (retries, fault, ts, task['id']),
                )
                _record_event(
                    c, 'task_recovered', 'warn',
                    f'任務 {task["id"]} 自動恢復至 ready（{fault}，第 {retries}/{max_r} 次重試，保留 checkpoint）',
                    project_id=task['project_id'], host_id=task.get('host_id'),
                    task_id=task['id'], fault_class=fault, now=ts,
                )
                recovered.append(task['id'])
            else:
                c.execute(
                    "UPDATE orch_queue SET status='blocked', retry_count=?, fault_class=?, updated=? WHERE id=?",
                    (retries, fault, ts, task['id']),
                )
                _record_event(
                    c, 'task_blocked', 'error',
                    f'任務 {task["id"]} 超過重試上限（{max_r} 次），已標記 blocked 等待人工介入',
                    project_id=task['project_id'], host_id=task.get('host_id'),
                    task_id=task['id'], fault_class=fault, now=ts,
                )
                blocked.append(task['id'])

    return {'recovered': recovered, 'blocked': blocked, 'checked_at': ts}


# ---------------------------------------------------------------------------
# Phase 4 Addition: Adaptive Model Routing (Preserves Manual Override & Disable)
# ---------------------------------------------------------------------------

def _arena_scores(topic=None):
    """Read optional Arena historical acceptance rates without extra LLM calls."""
    scores = {}
    try:
        with studio.db() as c:
            if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='arena14'").fetchone():
                return scores
            if topic:
                rows = c.execute(
                    "SELECT provider, outcome, COUNT(*) FROM arena14 WHERE topic=? GROUP BY provider, outcome",
                    (topic,),
                ).fetchall()
            else:
                rows = c.execute("SELECT provider, outcome, COUNT(*) FROM arena14 GROUP BY provider, outcome").fetchall()
        tally = {}
        for prov, outcome, cnt in rows:
            d = tally.setdefault(prov, {'good': 0, 'total': 0})
            d['total'] += int(cnt)
            if outcome in ('valid', 'accepted'):
                d['good'] += int(cnt)
        for prov, d in tally.items():
            if d['total'] >= 5:
                scores[prov] = round(d['good'] / d['total'], 3)
    except Exception:
        pass
    return scores


def adaptive_route(difficulty='simple', *, project_id=None, manual_provider=None,
                   manual_disable=None, blocked=None):
    """Choose routing strategy from difficulty, quota, manual overrides, and Arena evidence.

    - simple   -> single model
    - complex  -> primary + reviewer
    - critical -> multi_model_discussion (GPT/Gemini/Claude)
    Honors studio.paused() (manual GPT disable) and never drops existing model controls.
    """
    if difficulty not in DIFFICULTY_LEVELS:
        raise ValueError('difficulty 必須為 simple、complex 或 critical')
    disabled = set(manual_disable or ())
    if studio.paused():
        disabled.add('o')
    if manual_provider and manual_provider not in ('o', 'g', 'c'):
        raise ValueError('manual_provider 必須為 o、g 或 c')

    q = quota_status(force=True)
    avail = q['available']
    arena = _arena_scores(project_id)
    now = time.time()
    blk = dict(blocked or {})

    eligible = [
        p for p in ('o', 'g', 'c')
        if p not in disabled and avail.get(p) is True and blk.get(p, 0) <= now
    ]
    if not eligible and any(avail.get(p) is None for p in ('o', 'g', 'c') if p not in disabled):
        # Unknown quota does not pretend exhausted; keep fallback explicit.
        eligible = [p for p in ('o', 'g', 'c') if p not in disabled and avail.get(p) is not False and blk.get(p, 0) <= now]

    if manual_provider:
        if manual_provider in disabled:
            raise ValueError(f'模型 {manual_provider} 已手動停用')
        ordered = [manual_provider] + [p for p in eligible if p != manual_provider]
    else:
        ordered = sorted(
            eligible,
            key=lambda p: (
                arena.get(p, -1.0),
                1 if p == 'o' else (0.5 if p == 'g' else 0.0),
            ),
            reverse=True,
        )

    if not ordered:
        return {
            'difficulty': difficulty,
            'strategy': 'local_only',
            'primary': None,
            'reviewer': None,
            'participants': [],
            'disabled': sorted(disabled),
            'arena_used': bool(arena),
            'arena_scores': arena,
            'quota_all_exhausted': True,
            'allow_local_compute': True,
            'reason': '所有已啟用模型額度耗盡或冷卻中；保存研究狀態並維持本機排程與 Watchdog 執行。',
        }

    primary = ordered[0]
    fallback_used = bool(manual_provider and primary != manual_provider)
    if difficulty == 'simple':
        strategy = 'single'
        reviewer = None
        participants = [primary]
        reason = '一般任務使用單模型以節省 Token。'
    elif difficulty == 'complex':
        strategy = 'primary_review'
        reviewer = ordered[1] if len(ordered) >= 2 else None
        participants = [primary] + ([reviewer] if reviewer else [])
        reason = '複雜任務配置主模型與獨立審查模型。' if reviewer else '僅剩單一可用模型，暫由主模型執行並標記待補審。'
    else:
        strategy = 'multi_model_discussion'
        reviewer = ordered[1] if len(ordered) >= 2 else None
        participants = ordered[:3]
        reason = '重大研究瓶頸觸發多模型討論（保留 GPT / Gemini / Claude 協作）。'

    return {
        'difficulty': difficulty,
        'strategy': strategy,
        'primary': primary,
        'reviewer': reviewer,
        'participants': participants,
        'disabled': sorted(disabled),
        'manual_override': manual_provider,
        'fallback_used': fallback_used,
        'arena_used': bool(arena),
        'arena_scores': arena,
        'quota_all_exhausted': False,
        'allow_local_compute': True,
        'reason': reason,
    }


# ---------------------------------------------------------------------------
# Phase 7 Addition: Multi-Project Workspace Isolation Contract
# ---------------------------------------------------------------------------

def project_workspace(project_id):
    """Return isolated per-project context while exposing shared OS services."""
    proj = get_project(project_id)
    cfg = proj.get('config') or {}
    proj_dir = cfg.get('project_dir') or str(studio.ROOT / 'projects' / project_id)
    return {
        'project_id': proj['id'],
        'name': proj['name'],
        'mode': proj['mode'],
        'owner': proj['owner'],
        'isolated': {
            'context_key': f'project:{proj["id"]}',
            'memory_scope': cfg.get('memory_scope') or proj['id'],
            'goal': proj['goal'],
            'backlog': list_tasks(proj['id']),
            'experiment_registry': [
                t for t in list_tasks(proj['id'])
                if t.get('result_summary') is not None
            ],
            'git_repo': cfg.get('git_repo') or proj_dir,
            'artifact_dir': cfg.get('artifact_dir') or proj_dir,
            'hypotheses': list_hypotheses(proj['id']),
        },
        'shared_services': {
            'quota': 'usage.py + routing.py',
            'hosts': [h['id'] for h in list_hosts()],
            'scheduler': 'scheduler15.py',
            'watchdog': 'research-watchdog (60s, zero-LLM)',
        },
    }


def assert_project_isolation(project_id, target_task_id):
    """Ensure a task strictly belongs to the given project (zero cross-project leak)."""
    task = get_task(target_task_id)
    if task['project_id'] != project_id:
        raise ValueError(
            f'跨專案隔離攔截：任務 {target_task_id} 屬於 {task["project_id"]}，不可在 {project_id} 操作'
        )
    return task


# ---------------------------------------------------------------------------
# Phase 8 Addition: Autonomous Research Loop & Complexity Guardrails
# ---------------------------------------------------------------------------

def register_hypothesis(project_id, statement, *, complexity_level=1, stage='hypothesis',
                        linked_task_id=None, now=None):
    """Register a research hypothesis with fingerprint dedup and complexity budget."""
    proj = get_project(project_id)
    cfg = proj.get('config') or {}
    clean = ' '.join(str(statement or '').strip().split())
    if not clean:
        raise ValueError('假設內容不可為空')
    if stage not in LOOP_STAGES:
        raise ValueError('stage 必須為：' + ', '.join(LOOP_STAGES))
    level = int(complexity_level)
    max_level = int(cfg.get('max_complexity_level', DEFAULT_MAX_COMPLEXITY))
    if not 1 <= level <= max_level:
        raise ValueError(f'複雜度等級 {level} 超出專案上限 {max_level}（Evidence-Guided Adaptive Complexity）')
    if linked_task_id:
        assert_project_isolation(project_id, linked_task_id)

    fp = re.sub(r'[^a-z0-9\u4e00-\u9fff]+', '', clean.lower())[:120]
    if not fp:
        fp = uuid.uuid4().hex[:16]
    ts = time.time() if now is None else float(now)

    with studio.db() as c:
        init(c)
        dup = c.execute(
            'SELECT id FROM orch_hypotheses WHERE project_id=? AND fingerprint=?',
            (project_id, fp),
        ).fetchone()
        if dup:
            raise ValueError(f'偵測到重複假設（{dup[0]}），拒絕重複實驗與額度浪費')
        run_count = c.execute(
            'SELECT COUNT(*) FROM orch_queue WHERE project_id=?', (project_id,)
        ).fetchone()[0]
        max_runs = int(cfg.get('max_runs_per_project', DEFAULT_MAX_RUNS_PER_PROJECT))
        if run_count >= max_runs and proj['mode'] == 'managed':
            raise ValueError(f'已達專案實驗上限 {max_runs} 筆，停止自動擴張並等待人工審查')
        hid = 'hyp-' + uuid.uuid4().hex[:10]
        c.execute(
            '''INSERT INTO orch_hypotheses
               (id, project_id, fingerprint, statement, complexity_level, stage, status,
                evidence_summary, linked_task_id, decision, created, updated)
               VALUES (?, ?, ?, ?, ?, ?, 'active', '', ?, NULL, ?, ?)''',
            (hid, project_id, fp, clean[:500], level, stage, linked_task_id, ts, ts),
        )
        _record_event(
            c, 'hypothesis_registered', 'info',
            f'登記研究假設 {hid}（複雜度 L{level}）：{clean[:90]}',
            project_id=project_id, task_id=linked_task_id, now=ts,
        )
    return get_hypothesis(hid)


def get_hypothesis(hyp_id):
    with studio.db() as c:
        init(c)
        row = c.execute('SELECT * FROM orch_hypotheses WHERE id=?', (hyp_id,)).fetchone()
    if not row:
        raise ValueError('找不到研究假設：' + str(hyp_id))
    keys = ('id', 'project_id', 'fingerprint', 'statement', 'complexity_level',
            'stage', 'status', 'evidence_summary', 'linked_task_id', 'decision', 'created', 'updated')
    return dict(zip(keys, row))


def list_hypotheses(project_id=None):
    with studio.db() as c:
        init(c)
        if project_id:
            rows = c.execute(
                'SELECT * FROM orch_hypotheses WHERE project_id=? ORDER BY updated DESC',
                (project_id,),
            ).fetchall()
        else:
            rows = c.execute('SELECT * FROM orch_hypotheses ORDER BY updated DESC').fetchall()
    keys = ('id', 'project_id', 'fingerprint', 'statement', 'complexity_level',
            'stage', 'status', 'evidence_summary', 'linked_task_id', 'decision', 'created', 'updated')
    return [dict(zip(keys, r)) for r in rows]


def advance_hypothesis(hyp_id, next_stage, *, evidence_summary='', decision=None,
                       status=None, now=None):
    """Advance Hypothesis -> Design -> Execute -> Evaluate -> Review -> Decision."""
    if next_stage not in LOOP_STAGES:
        raise ValueError('stage 必須為：' + ', '.join(LOOP_STAGES))
    hyp = get_hypothesis(hyp_id)
    cur_idx = LOOP_STAGES.index(hyp['stage'])
    nxt_idx = LOOP_STAGES.index(next_stage)
    if nxt_idx < cur_idx or nxt_idx > cur_idx + 1:
        raise ValueError(f'研究循環須依序前進：{hyp["stage"]} 不可直接跳至 {next_stage}')
    if next_stage in ('review', 'decision') and not (evidence_summary or hyp['evidence_summary']):
        raise ValueError('進入 Review / Decision 階段前必須提供實測證據摘要')
    ts = time.time() if now is None else float(now)
    new_status = status or ('decided' if next_stage == 'decision' else 'active')
    with studio.db() as c:
        init(c)
        c.execute(
            '''UPDATE orch_hypotheses
               SET stage=?, status=?, evidence_summary=?, decision=?, updated=?
               WHERE id=?''',
            (next_stage, new_status,
             (evidence_summary or hyp['evidence_summary'])[:500],
             decision[:300] if decision else hyp['decision'], ts, hyp_id),
        )
        _record_event(
            c, 'loop_stage', 'info',
            f'研究循環 {hyp_id}：{hyp["stage"]} → {next_stage}',
            project_id=hyp['project_id'], task_id=hyp.get('linked_task_id'), now=ts,
        )
    return get_hypothesis(hyp_id)


# ---------------------------------------------------------------------------
# Quota Manager (Reuses usage.py & routing.py)
# ---------------------------------------------------------------------------

def _compute_quota_status():
    snap = usage.snapshot()
    now = time.time()
    providers = ('o', 'g', 'c')
    avail = {p: routing.available(snap, p) for p in providers}
    pause = routing.confirmed_pause(snap, ['o', 'g', 'c'], now)
    all_exhausted = pause is not None or all(v is False for v in avail.values())
    rec = next((p for p in ('o', 'g', 'c') if avail.get(p) is True), None)
    return {
        'at': snap.get('at', now),
        'snapshot': snap,
        'available': avail,
        'recommended': rec,
        'all_exhausted': all_exhausted,
        'pause_resets': pause.resets if isinstance(pause, routing.FiveHourPause) else None,
        'allow_local_compute': True,
    }


def quota_status(force=False):
    """Aggregate official CLI quota windows with short-TTL cache for UI reads."""
    return _cached_ui_call('quota', UI_CACHE_TTL_S, _compute_quota_status, force=force)


def select_route(config=None, wanted='o', blocked=None, *, project_id=None, off=False):
    """Select an available agent route via routing.choose and log switches."""
    cfg = dict(config or {})
    blk = dict(blocked or {})
    chosen, info = routing.choose(cfg, wanted, blk, off=off)
    if chosen and chosen != wanted:
        with studio.db() as c:
            init(c)
            _record_event(c, 'quota_switch', 'warn',
                          f'額度／冷卻自動切換：{wanted} → {chosen}',
                          project_id=project_id, detail={'from': wanted, 'to': chosen})
    elif not chosen:
        with studio.db() as c:
            init(c)
            msg = routing.FIVE_HOUR_PAUSE if isinstance(info, routing.FiveHourPause) else str(info)
            _record_event(c, 'quota_exhausted', 'warn',
                          f'無可用 LLM 路線（本地運算排程持續執行）：{msg}',
                          project_id=project_id,
                          detail={'resets': info.resets if isinstance(info, routing.FiveHourPause) else None})
    return chosen, info


# ---------------------------------------------------------------------------
# Research Agent Adapter Probe (Official CLI Only, Zero Bypass)
# ---------------------------------------------------------------------------

def probe_adapters(force=False):
    """Inspect official installed CLIs without bypassing security or assuming GUI control."""
    now = time.time()
    if not force and _adapter_cache['data'] and (now - _adapter_cache['at']) < 120:
        return _adapter_cache['data']

    adapters = []
    for provider, tool, auth_args, label in (
        ('o', 'codex', ['login', 'status'], 'Codex CLI'),
        ('g', 'agy', ['login', '--status'], 'Antigravity CLI (agy)'),
        ('f', 'claude', ['auth', 'status'], 'Claude Code CLI'),
    ):
        exe = shutil.which(tool)
        if not exe:
            adapters.append({
                'provider': provider,
                'tool': tool,
                'label': label,
                'installed': False,
                'authenticated': False,
                'version': None,
                'non_interactive': False,
                'structured_output': False,
                'session_resume': False,
                'background_task': False,
                'quota_api': False,
                'gui_direct_control': False,
                'note': '未安裝 CLI',
            })
            continue
        ver = None
        authed = False
        auth_note = ''
        try:
            vp = subprocess.run([exe, '--version'], capture_output=True, text=True, timeout=6, stdin=subprocess.DEVNULL)
            if vp.returncode == 0:
                ver = (vp.stdout or vp.stderr).strip().splitlines()[0][:80]
        except Exception:
            pass
        try:
            ap = subprocess.run([exe] + auth_args, capture_output=True, text=True, timeout=8, stdin=subprocess.DEVNULL)
            msg = re.sub(r'\x1b\[[0-9;]*m', '', (ap.stdout or '') + (ap.stderr or ''))
            if tool == 'codex':
                authed = ap.returncode == 0 and bool(re.search(r'logged in (?:with|using) chatgpt', msg, re.I))
            elif tool == 'agy':
                authed = ap.returncode == 0 and bool(re.search(r'signed in as ', msg, re.I))
            else:
                authed = ap.returncode == 0
            auth_note = '已登入（官方帳號）' if authed else '尚未登入或需重新驗證'
        except Exception as exc:
            auth_note = str(exc)[:80]

        entry = {
            'provider': provider,
            'tool': tool,
            'label': label,
            'path': exe,
            'installed': True,
            'authenticated': authed,
            'version': ver,
            'non_interactive': tool in ('codex', 'agy', 'claude'),
            'structured_output': tool in ('codex', 'agy'),
            'session_resume': tool in ('codex', 'agy'),
            'background_task': tool in ('codex', 'agy'),
            'quota_api': tool in ('codex', 'agy'),
            'gui_direct_control': False,
            'note': auth_note,
        }
        if tool == 'codex':
            entry['flags'] = 'exec --ephemeral --sandbox read-only --output-schema | exec resume | app-server'
        elif tool == 'agy':
            entry['flags'] = '--print/-p --output-format stream-json --json-schema --sandbox --conversation | usage --json | acp'
            entry['models_sample'] = (accounts.agy_models() or [])[:6]
        adapters.append(entry)

    result = {
        'checked_at': now,
        'adapters': adapters,
        'gui_control_policy': '不假設直接控制 Antigravity GUI；僅透過官方 CLI 與唯讀檔案/日誌協作，並以單一所有權鎖防止雙重控制。',
    }
    _adapter_cache['at'] = now
    _adapter_cache['data'] = result
    return result


# ---------------------------------------------------------------------------
# Research Evaluator (Deterministic; Multi-Model Discussion Only When Needed)
# ---------------------------------------------------------------------------

def evaluate_project(project_id, *, auto_discuss=False, now=None):
    """Evaluate collected results deterministically; escalate only major decisions."""
    ts = time.time() if now is None else float(now)
    proj = get_project(project_id)
    cfg = proj.get('config') or {}
    key = proj['metric_key']
    op = proj['metric_op']
    target = float(proj['target_value'])
    min_delta = float(cfg.get('min_delta', 0.01))
    reg_delta = float(cfg.get('regression_delta', 0.05))
    stag_n = int(cfg.get('stagnation_runs', 4))

    tasks = list_tasks(project_id)
    filt = cfg.get('metric_filter')
    scored = []
    for t in tasks:
        summary = t.get('result_summary')
        if not isinstance(summary, dict) or not _matches_metric_filter(summary, filt):
            continue
        val = summary.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
            scored.append((t['updated'], t['id'], float(val)))
    scored.sort(key=lambda x: x[0])

    if not scored:
        verdict = 'insufficient_data'
        summary = '尚無可評估的實驗數值'
        best_val = None
        latest_val = None
    else:
        latest_ts, latest_id, latest_val = scored[-1]
        best_val = max(x[2] for x in scored) if op in ('>=', '>') else min(x[2] for x in scored)
        if _compare_metric(best_val, target, op):
            verdict = 'target_reached'
            summary = f'已達標：{key}={best_val:.4f}（目標 {op} {target:.4f}）'
        elif len(scored) >= 2 and (
            (op in ('>=', '>') and latest_val < best_val - reg_delta)
            or (op in ('<=', '<') and latest_val > best_val + reg_delta)
        ):
            verdict = 'regression'
            summary = f'偵測到退化：最新 {latest_id} {key}={latest_val:.4f}，低於最佳 {best_val:.4f}（差距 > {reg_delta}）'
        elif len(scored) >= stag_n:
            recent = [x[2] for x in scored[-stag_n:]]
            prior = [x[2] for x in scored[:-stag_n]]
            if prior:
                prior_best = max(prior) if op in ('>=', '>') else min(prior)
                recent_best = max(recent) if op in ('>=', '>') else min(recent)
                stagnated = not _is_better(recent_best, prior_best, op, min_delta)
            else:
                stagnated = (max(recent) - min(recent)) < min_delta
            if stagnated:
                verdict = 'stagnation'
                summary = f'近 {stag_n} 筆實驗無顯著進步（最佳 {best_val:.4f}，目標 {op} {target:.4f}）'
            else:
                verdict = 'improved'
                summary = f'持續改善中：最佳 {best_val:.4f}（目標 {op} {target:.4f}）'
        else:
            verdict = 'tracking'
            summary = f'追蹤中（{len(scored)} 筆結果）：最佳 {best_val:.4f}（目標 {op} {target:.4f}）'

    evaluation = {
        'verdict': verdict,
        'summary': summary,
        'metric_key': key,
        'target_value': target,
        'metric_op': op,
        'best_value': best_val,
        'latest_value': latest_val,
        'runs_count': len(scored),
        'evaluated_at': ts,
    }

    studio_job_id = None
    decision_id = None
    prev_verdict = (proj.get('last_eval') or {}).get('verdict')
    major = verdict in ('target_reached', 'regression', 'stagnation')
    with studio.db() as c:
        init(c)
        c.execute('UPDATE orch_projects SET last_eval=?, updated=? WHERE id=?',
                  (json.dumps(evaluation, ensure_ascii=False), ts, project_id))
        if major and verdict != prev_verdict:
            decision_id = 'dec-' + uuid.uuid4().hex[:10]
            _record_event(c, 'evaluation_' + verdict, 'decision',
                          f'[{proj["name"]}] {summary}', project_id=project_id,
                          detail=evaluation, now=ts)
            c.execute(
                '''INSERT INTO orch_decisions
                   (id, project_id, trigger, verdict, summary, studio_job_id, status, detail, created)
                   VALUES (?, ?, 'evaluator', ?, ?, NULL, 'pending_review', ?, ?)''',
                (decision_id, project_id, verdict, summary, json.dumps(evaluation, ensure_ascii=False), ts),
            )

    if auto_discuss and decision_id:
        q = quota_status(force=True)
        if not q['all_exhausted']:
            try:
                job_cfg = {
                    'topic': project_id,
                    'title': f'研究決策審查：{proj["name"]} ({verdict})',
                    'question': f'專案目標：{proj["goal"]}\n評估結果：{summary}\n請檢討目前瓶頸與下一步最小驗證實驗。',
                    'rounds': 1,
                    'judge': 'g' if q['recommended'] == 'g' else 'o',
                    'roleo': '方法設計與實驗工程師',
                    'roleg': '替代解釋與統計審稿人',
                    'third': False,
                }
                studio_job_id = studio.api({'action': 'job', 'config': job_cfg})
                with studio.db() as c:
                    init(c)
                    c.execute("UPDATE orch_decisions SET studio_job_id=?, status='discussing' WHERE id=?",
                              (studio_job_id, decision_id))
            except Exception as exc:
                with studio.db() as c:
                    init(c)
                    _record_event(c, 'discussion_skipped', 'warn',
                                  f'多模型討論未啟動：{str(exc)[:120]}', project_id=project_id, now=ts)

    evaluation['decision_id'] = decision_id
    evaluation['studio_job_id'] = studio_job_id
    return evaluation


# ---------------------------------------------------------------------------
# final_CC_2026 Read-Only Bootstrap
# ---------------------------------------------------------------------------

def bootstrap_final_cc_2026(enable_schedule=True):
    """Register final_CC_2026 in strict read-only mode with Antigravity single ownership."""
    proj_dir = Path.home() / 'final_CC_2026'
    proj = upsert_project(
        'final_cc_2026',
        'final_CC_2026 · Intersection-v0',
        '官方 2026 intersection-v0 固定左轉（destination="o1", scaling=0.76），300-seed 獨立測試成功率 >= 75%（理想 >= 90%）並通過 test_model.py CPU 驗收。',
        metric_key='success_rate',
        metric_op='>=',
        target_value=0.75,
        mode='read_only',
        owner='antigravity',
        config={
            'project_dir': str(proj_dir),
            'result_dirs': [
                str(proj_dir / 'runs_obj'),
                str(proj_dir / 'runs_e56'),
                str(proj_dir / 'runs_gpu'),
            ],
            'log_dirs': [str(proj_dir / 'research_log')],
            'ideal_target': 0.90,
            'metric_filter': {'episodes': 100, 'seed_base': 500000},
            'min_delta': 0.01,
            'regression_delta': 0.05,
            'stagnation_runs': 4,
            'auto_discuss': False,
        },
    )

    host_a = upsert_host(
        'host-a',
        'Host A · augustine (RTX 2060 SUPER)',
        role='controller',
        transport='local',
        config={
            'log_dirs': [str(proj_dir / 'research_log')],
            'stall_seconds': 1800,
            'require_gpu': True,
            'max_retries': 3,
        },
    )
    host_b = upsert_host(
        'host-b',
        'Host B · rtx4060-worker (RTX 4060)',
        role='worker',
        transport='ssh',
        ssh_alias='rtx4060-worker',
        config={
            'log_dirs': ['~/final_cc_worker/logs'],
            'stall_seconds': 1800,
            'require_gpu': True,
            'max_retries': 3,
        },
    )

    # Single-owner lock: Antigravity retains exclusive write/control rights.
    lock = acquire_lock(
        'project:final_cc_2026',
        'antigravity',
        'agy-research',
        note='DuoAI 初期採唯讀監控模式；禁止與 Antigravity 同時控制訓練任務',
    )

    if enable_schedule:
        import scheduler15
        scheduler15.upsert(
            'research-watchdog',
            'research_watchdog',
            'final_cc_2026',
            interval_s=DEFAULT_WATCHDOG_INTERVAL_S,
            config={'dispatch': False},
            enabled=True,
            max_failures=5,
        )

    wd = watchdog_tick(sync_results=True, dispatch=False)
    return {
        'project': get_project('final_cc_2026'),
        'hosts': [host_a['id'], host_b['id']],
        'lock': lock,
        'watchdog': wd,
    }


# ---------------------------------------------------------------------------
# Monitor UI Snapshot
# ---------------------------------------------------------------------------

def list_events(limit=40, project_id=None):
    limit = max(1, min(int(limit), 200))
    with studio.db() as c:
        init(c)
        if project_id:
            rows = c.execute(
                'SELECT * FROM orch_events WHERE project_id=? ORDER BY created DESC LIMIT ?',
                (project_id, limit),
            ).fetchall()
        else:
            rows = c.execute('SELECT * FROM orch_events ORDER BY created DESC LIMIT ?', (limit,)).fetchall()
    keys = ('id', 'project_id', 'kind', 'severity', 'host_id', 'task_id', 'fault_class', 'message', 'detail', 'created')
    out = []
    for r in rows:
        item = dict(zip(keys, r))
        item['detail'] = json.loads(item['detail'])
        out.append(item)
    return out


def list_decisions(limit=20, project_id=None):
    limit = max(1, min(int(limit), 100))
    with studio.db() as c:
        init(c)
        if project_id:
            rows = c.execute(
                'SELECT * FROM orch_decisions WHERE project_id=? ORDER BY created DESC LIMIT ?',
                (project_id, limit),
            ).fetchall()
        else:
            rows = c.execute('SELECT * FROM orch_decisions ORDER BY created DESC LIMIT ?', (limit,)).fetchall()
    keys = ('id', 'project_id', 'trigger', 'verdict', 'summary', 'studio_job_id', 'status', 'detail', 'created')
    out = []
    for r in rows:
        item = dict(zip(keys, r))
        item['detail'] = json.loads(item['detail'])
        out.append(item)
    return out


def dashboard(*, include_quota=True, include_adapters=False, force=False):
    """Build complete Research Monitor UI snapshot with short-TTL cache and coalescing."""
    key = f'dashboard:{int(include_quota)}:{int(include_adapters)}'
    return _cached_ui_call(
        key, UI_CACHE_TTL_S,
        lambda: _build_dashboard(include_quota=include_quota, include_adapters=include_adapters),
        force=force,
    )


def _build_dashboard(*, include_quota=True, include_adapters=False):
    """Build uncached Research Monitor UI snapshot."""
    projects = list_projects()
    hosts = list_hosts()
    for h in hosts:
        h['connectivity'] = _host_connectivity(h)
        h['health'] = 'ok' if h['fault_class'] == 'ok' and h['status'] == 'online' else h['status']
    queue = list_tasks()
    locks = list_locks()
    events = list_events(limit=30)
    decisions = list_decisions(limit=20)

    sched_info = None
    try:
        import scheduler15
        for s in scheduler15.list_schedules():
            if s['id'] == 'research-watchdog':
                sched_info = {
                    'id': s['id'],
                    'enabled': s['enabled'],
                    'interval_s': s['interval_s'],
                    'last_run': s['state'].get('last_run'),
                    'last_status': s['state'].get('last_status'),
                    'last_summary': s['state'].get('last_summary'),
                }
                break
    except Exception:
        pass

    quota = None
    if include_quota:
        try:
            quota = quota_status()
        except Exception as exc:
            quota = {'error': str(exc)[:120], 'all_exhausted': False, 'allow_local_compute': True}

    import director18
    import peer181
    import dispatch17
    import research17
    adapters = probe_adapters() if include_adapters else _adapter_cache['data']
    healthy = sum(1 for h in hosts if h['status'] == 'online')
    connected = sum(1 for h in hosts if h.get('connectivity') == 'online')
    faulty = [h['id'] for h in hosts if h['status'] in ('degraded', 'fault')]
    return {
        'ok': True,
        'generated_at': time.time(),
        'projects': projects,
        'hosts': hosts,
        'queue': queue,
        'locks': locks,
        'events': events,
        'decisions': decisions,
        'watchdog': {
            'schedule': sched_info,
            'healthy_hosts': healthy,
            'connected_hosts': connected,
            'total_hosts': len(hosts),
            'faulty_hosts': faulty,
        },
        'quota': quota,
        'adapters': adapters,
        'working_modes': list(WORKING_MODES),
        'worker_coordination': research17.snapshot(),
        'agent_dispatch': dispatch17.summary(),
        'execution_research': director18.dashboard(),
        'peer_review': peer181.dashboard(),
        'hypotheses': list_hypotheses(),
        'loop_stages': list(LOOP_STAGES),
    }


def api(payload):
    """HTTP API dispatcher for /orchestrator16."""
    action = (payload or {}).get('action') or 'dashboard'
    if action == 'dashboard':
        return dashboard(
            include_quota=bool(payload.get('include_quota', True)),
            include_adapters=bool(payload.get('include_adapters', False)),
            force=bool(payload.get('force', False)),
        )
    if action in ('peer_pause', 'peer_resume', 'peer_approve'):
        import peer181
        project = _safe_id(payload.get('project'))
        if action == 'peer_approve':
            peer181.approve(project, _safe_id(payload.get('task')))
        else:
            peer181.pause(project, action == 'peer_pause')
        invalidate_ui_cache()
        return {'ok': True}
    if action == 'watchdog':
        return watchdog_tick(
            sync_results=bool(payload.get('sync_results', True)),
            dispatch=bool(payload.get('dispatch', False)),
        )
    if action == 'bootstrap':
        return bootstrap_final_cc_2026(enable_schedule=bool(payload.get('enable_schedule', True)))
    if action == 'adapters':
        return probe_adapters(force=bool(payload.get('force', False)))
    if action == 'quota':
        return quota_status(force=bool(payload.get('force', False)))
    if action == 'evaluate':
        pid = payload.get('project_id') or 'final_cc_2026'
        return evaluate_project(pid, auto_discuss=bool(payload.get('auto_discuss', False)))
    if action == 'locks':
        return {'locks': list_locks()}
    if action == 'events':
        return {'events': list_events(limit=payload.get('limit', 40), project_id=payload.get('project_id'))}
    if action == 'decisions':
        return {'decisions': list_decisions(limit=payload.get('limit', 20), project_id=payload.get('project_id'))}
    if action == 'enqueue':
        return enqueue_task(
            payload['project_id'], payload['title'],
            task_id=payload.get('task_id'),
            kind=payload.get('kind', 'experiment'),
            owner=payload.get('owner', 'duo'),
            host_id=payload.get('host_id'),
            priority=int(payload.get('priority', 50)),
            depends_on=payload.get('depends_on'),
            resource_lock=payload.get('resource_lock'),
            checkpoint_path=payload.get('checkpoint_path'),
            result_path=payload.get('result_path'),
            external_ref=payload.get('external_ref'),
        )
    if action == 'recover':
        return recover_stale_tasks(
            payload.get('project_id'),
            stale_seconds=int(payload.get('stale_seconds', 1800)),
        )
    if action == 'route':
        return adaptive_route(
            payload.get('difficulty', 'simple'),
            project_id=payload.get('project_id'),
            manual_provider=payload.get('manual_provider'),
            manual_disable=payload.get('manual_disable'),
        )
    if action == 'modes':
        return {'working_modes': list(WORKING_MODES)}
    if action == 'workspace':
        return project_workspace(payload.get('project_id') or 'final_cc_2026')
    if action == 'hypothesis-add':
        return register_hypothesis(
            payload['project_id'], payload['statement'],
            complexity_level=int(payload.get('complexity_level', 1)),
            linked_task_id=payload.get('linked_task_id'),
        )
    if action == 'hypothesis-advance':
        return advance_hypothesis(
            payload['id'], payload['stage'],
            evidence_summary=payload.get('evidence_summary', ''),
            decision=payload.get('decision'),
        )
    if action in ('workspace-files', 'workspace-preview', 'workspace-git', 'workspace-terminal'):
        return inspect_project_workspace(
            payload.get('project_id'),
            action.removeprefix('workspace-'),
            rel_path=payload.get('path'),
        )
    if action == 'evolution':
        return evolution_status()
    raise ValueError('未知 orchestrator16 操作：' + str(action))


def evolution_status():
    """Return honest, read-only status of DuoAI controlled self-evolution."""
    repo_root = Path(__file__).resolve().parent.parent
    def _git(args):
        try:
            p = subprocess.run(
                ['git', '-C', str(repo_root)] + args,
                capture_output=True, text=True, timeout=6, stdin=subprocess.DEVNULL,
            )
            return p.returncode, p.stdout.strip()
        except Exception:
            return -1, ''

    _, branch = _git(['rev-parse', '--abbrev-ref', 'HEAD'])
    _, commit = _git(['rev-parse', '--short', 'HEAD'])
    _, log_out = _git(['log', '-n', '10', '--oneline'])
    _, worktrees = _git(['worktree', 'list', '--porcelain'])
    wt_count = sum(1 for ln in worktrees.splitlines() if ln.startswith('worktree '))
    q = quota_status()
    all_exhausted = bool(q.get('all_exhausted'))
    pilot_file = repo_root / 'SELF_EVOLUTION_PILOT.md'
    return {
        'repository': 'Augustine-723/agent',
        'current_branch': branch or 'unknown',
        'current_commit': commit or 'unknown',
        'worktree_count': wt_count,
        'status': 'paused_quota' if all_exhausted else 'controlled_manual_gate',
        'status_label': '額度耗盡，暫停 AI 演進' if all_exhausted else '受控模式（待人工核准晉升）',
        'lifecycle': ['Observe', 'Diagnose', 'Improve', 'Validate', 'Promote'],
        'pilot': {
            'present': pilot_file.is_file(),
            'commit': 'fd4f001',
            'summary': '已驗證受控演進試點（isolated worktree + 雙模型交叉審查 + 離線 Docker 驗收）。',
        },
        'policies': {
            'user_tasks_priority': True,
            'pause_on_quota_exhausted': True,
            'isolated_worktree': True,
            'autonomous_daemon': False,
            'production_gate': '需人工核准後才會晉升至正式站',
        },
        'quota_all_exhausted': all_exhausted,
        'release_history': [ln for ln in log_out.splitlines() if ln.strip()],
        'blockers': [
            '尚未啟用常駐自動自我升級守護程序（維持受控核准制）。',
            '正式合併與重啟 production 仍需使用者明確授權。',
        ] + (['目前所有已啟用模型額度耗盡，AI 演進暫停。'] if all_exhausted else []),
    }


def _resolve_project_dir(project_id):
    if not project_id:
        projects = list_projects()
        if not projects:
            return None, None
        proj = projects[0]
    else:
        proj = get_project(project_id)
    cfg = proj.get('config') or {}
    raw = cfg.get('project_dir') or cfg.get('git_repo')
    if not raw:
        return proj, None
    p = Path(os.path.expanduser(raw)).resolve()
    if not p.is_dir():
        return proj, None
    return proj, p


def inspect_project_workspace(project_id, kind, *, rel_path=None):
    """Strictly read-only workspace inspection for Files, Git, and Terminal views.

    Never executes mutations or arbitrary shell commands, never follows symlinks,
    and rejects secret-like filenames via workspace11.accepted().
    """
    import workspace11

    proj, root = _resolve_project_dir(project_id)
    meta = {
        'project_id': proj['id'] if proj else None,
        'project_name': proj['name'] if proj else None,
        'mode': proj['mode'] if proj else 'read_only',
        'owner': proj['owner'] if proj else 'unknown',
        'root': str(root) if root else None,
    }
    if root is None:
        return {**meta, 'available': False, 'reason': '專案尚未綁定本機工作區目錄'}

    if kind == 'files':
        entries = []
        skipped_secrets = 0
        for base, dirs, files in os.walk(root, followlinks=False):
            rel_base = Path(base).relative_to(root)
            if len(rel_base.parts) >= 2:
                dirs[:] = []
            dirs[:] = sorted(d for d in dirs if not d.startswith('.') and d.lower() not in workspace11.SKIP and not (Path(base) / d).is_symlink())
            for name in sorted(files):
                fpath = Path(base) / name
                rel = fpath.relative_to(root).as_posix()
                try:
                    if not workspace11.accepted(rel):
                        skipped_secrets += 1
                        continue
                    st = fpath.lstat()
                    if not os.path.isfile(fpath) or fpath.is_symlink():
                        continue
                except (OSError, ValueError):
                    continue
                entries.append({
                    'path': rel,
                    'kind': workspace11.kind(rel),
                    'bytes': st.st_size,
                    'mtime': st.st_mtime,
                })
                if len(entries) >= 120:
                    break
            if len(entries) >= 120:
                break
        return {**meta, 'available': True, 'entries': entries, 'skipped': skipped_secrets}

    if kind == 'preview':
        if not rel_path:
            raise ValueError('缺少預覽檔案路徑')
        workspace11.valid_relative(rel_path)
        if not workspace11.accepted(rel_path):
            raise ValueError('此檔案類型或名稱不允許於瀏覽器預覽')
        candidate = (root / rel_path).resolve()
        if not candidate.is_relative_to(root) or candidate.is_symlink() or not candidate.is_file():
            raise ValueError('檔案路徑無效或超出專案範圍')
        if workspace11.kind(rel_path) != 'text':
            st = candidate.stat()
            return {**meta, 'available': True, 'path': rel_path, 'binary': True, 'bytes': st.st_size, 'content': ''}
        with candidate.open('rb') as fh:
            raw = fh.read(32769)
        truncated = len(raw) > 32768
        text = raw[:32768].decode('utf-8', errors='replace')
        return {**meta, 'available': True, 'path': rel_path, 'binary': False, 'truncated': truncated, 'content': text}

    if kind == 'git':
        def _git(args):
            try:
                p = subprocess.run(
                    ['git', '-C', str(root)] + args,
                    capture_output=True, text=True, timeout=6, stdin=subprocess.DEVNULL,
                )
                return p.returncode, p.stdout.strip(), p.stderr.strip()
            except Exception as exc:
                return -1, '', str(exc)

        rc_top, top, err_top = _git(['rev-parse', '--show-toplevel'])
        if rc_top != 0:
            return {**meta, 'available': False, 'is_repo': False, 'reason': err_top or '此目錄不是 Git repository'}
        _, branch, _ = _git(['rev-parse', '--abbrev-ref', 'HEAD'])
        _, status, _ = _git(['status', '--short', '-b'])
        _, log, _ = _git(['log', '-n', '12', '--oneline'])
        _, diff_stat, _ = _git(['diff', '--stat'])
        _, branches, _ = _git(['branch', '--list'])
        return {
            **meta,
            'available': True,
            'is_repo': True,
            'toplevel': top,
            'branch': branch,
            'status': status,
            'log': log,
            'diff_stat': diff_stat,
            'branches': [b.strip() for b in branches.splitlines() if b.strip()][:20],
            'read_only_enforced': meta['mode'] == 'read_only',
        }

    if kind == 'terminal':
        hosts = list_hosts()
        local_host = next((h for h in hosts if h['transport'] == 'local'), None)
        snap = (local_host or {}).get('snapshot') or {}
        return {
            **meta,
            'available': True,
            'cwd': str(root),
            'tmux_sessions': snap.get('tmux_sessions') or [],
            'active_processes': [
                {'pid': p.get('pid'), 'cpu_pct': p.get('cpu_pct'), 'mem_pct': p.get('mem_pct'), 'etime': p.get('etime'), 'cmd': p.get('cmd')}
                for p in (snap.get('python_procs') or [])[:12]
            ],
            'interactive_shell_enabled': False,
            'policy': '基於最小權限原則，瀏覽器不直接開放互動式 PTY shell；僅顯示工作目錄、tmux session 與本機程序狀態。受授權任務請由對話送出或於主機終端機操作。',
        }

    raise ValueError('未知 workspace 檢視類型：' + str(kind))
