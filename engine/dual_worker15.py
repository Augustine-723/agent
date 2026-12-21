"""Trusted Linux worker entrypoint. Only expose through an authorized SSH account."""
import argparse
import base64
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import sys
import time

TERMINAL = {'COMPLETE', 'FAILED', 'BLOCKED'}
ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}')


def digest(path):
    with path.open('rb') as f:
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
        return h.hexdigest()


def safe(root, name):
    p = Path(name)
    if p.is_absolute() or '..' in p.parts or not p.parts:
        raise ValueError('relative path required')
    result = (root / p).resolve()
    if not result.is_relative_to(root.resolve()):
        raise ValueError('path outside workdir')
    return result


def atomic(path, value):
    tmp = path.with_suffix('.tmp')
    with tmp.open('w') as f:
        json.dump(value, f, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def read_boot_id():
    try:
        return Path('/proc/sys/kernel/random/boot_id').read_text().strip() or 'unknown'
    except OSError:
        return 'unknown'


def make_lease_token(spec, boot_id=None):
    bid = boot_id if boot_id is not None else read_boot_id()
    raw = f"{spec['run_id']}:{spec['fingerprint']}:{spec['host']}:{bid}"
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def status(folder):
    try:
        return json.loads((folder / 'status.json').read_text())
    except FileNotFoundError:
        return {'state': 'UNKNOWN'}


def validate(spec):
    if not ID.fullmatch(spec['run_id']) or not ID.fullmatch(spec['host']):
        raise ValueError('invalid run or host ID')
    if not isinstance(spec['argv'], list) or not spec['argv'] or not all(isinstance(x, str) and x and '\0' not in x for x in spec['argv']):
        raise ValueError('argv required')
    if not 1 <= spec['timeout_s'] <= 86400 or not spec['artifacts']:
        raise ValueError('bounded timeout and artifacts required')
    if spec['device'] is not None and not re.fullmatch(r'(?:0|[1-9][0-9]*)', spec['device']):
        raise ValueError('invalid GPU device')


def folder_for(spec):
    validate(spec)
    root = Path(spec['workdir']).expanduser().resolve(strict=True)
    return root, safe(root, 'runs/' + spec['run_id'])


def launch(spec, *, detached=True):
    root, folder = folder_for(spec)
    folder.parent.mkdir(exist_ok=True)
    try:
        folder.mkdir(mode=0o700)
    except FileExistsError:
        old = status(folder)
        if old.get('fingerprint') != spec['fingerprint']:
            raise ValueError('existing run has different or unknown identity')
        return old
    atomic(folder / 'spec.json', spec)
    boot_id = read_boot_id()
    initial = dict(run_id=spec['run_id'], host=spec['host'], fingerprint=spec['fingerprint'],
                   state='LAUNCHING', boot_id=boot_id, lease_token=make_lease_token(spec, boot_id),
                   updated_at=time.time())
    atomic(folder / 'status.json', initial)
    if detached:
        cmd = [sys.executable, str(Path(__file__).resolve()), 'execute', str(folder / 'spec.json')]
        try:
            subprocess.run(['tmux', 'new-session', '-d', '-s', 'duo-' + spec['run_id'],
                            shlex.join(cmd)], check=True, timeout=10,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            # Submission could have succeeded before a timeout. Never re-launch blindly.
            return {**initial, 'state': 'UNKNOWN'}
    return initial


def lock_handle(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = path.open('a')
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fd.close()
        return None
    return fd


def execute(spec):
    root, folder = folder_for(spec)
    initial = status(folder)
    if initial.get('fingerprint') != spec['fingerprint'] or initial['state'] != 'LAUNCHING':
        return initial
    with contextlib.ExitStack() as stack:
        run_lock = lock_handle(folder / 'execute.lock')
        if run_lock is None:
            return status(folder)
        stack.enter_context(run_lock)
        if status(folder)['state'] != 'LAUNCHING':
            return status(folder)
        gpu_lock = None
        def update(state, **extra):
            value = {**initial, 'state': state, 'updated_at': time.time(), **extra}
            atomic(folder / 'status.json', value)
            return value
        if spec['device'] is not None:
            # One lock per physical device per dedicated Unix worker account, across projects.
            lock_path = Path.home() / '.duo-gpu-locks' / (spec['device'] + '.lock')
            gpu_lock = lock_handle(lock_path)
            if gpu_lock is None:
                return update('BLOCKED', reason='GPU_BUSY')
            stack.enter_context(gpu_lock)
            lease_path = lock_path.with_suffix('.lease.json')
            boot_id = initial.get('boot_id') or read_boot_id()
            lease = {
                'run_id': spec['run_id'],
                'fingerprint': spec['fingerprint'],
                'host': spec['host'],
                'device': spec['device'],
                'boot_id': boot_id,
                'lease_token': initial.get('lease_token') or make_lease_token(spec, boot_id),
                'acquired_at': time.time(),
            }
            atomic(lease_path, lease)
        try:
            if spec['device'] is not None:
                subprocess.run(['nvidia-smi','-i',spec['device'],'--query-gpu=uuid','--format=csv,noheader'],
                               check=True, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for name, expected in spec['frozen'].items():
                if digest(safe(root, name)) != expected:
                    raise ValueError('frozen input changed')
            for name in spec['artifacts']:
                if safe(folder, name).exists():
                    raise ValueError('artifact already exists')
            env = os.environ.copy()
            env.update(DUO_RUN_DIR=str(folder), CUDA_VISIBLE_DEVICES=spec['device'] or '-1')
            # Pass the lock to the child so a killed supervisor cannot release it early.
            fds = [run_lock.fileno()] + ([gpu_lock.fileno()] if gpu_lock else [])
            with (folder / 'train.log').open('ab') as log:
                child = subprocess.Popen(spec['argv'], cwd=root, env=env, stdin=subprocess.DEVNULL,
                                         stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                                         pass_fds=tuple(fds))
                started = time.monotonic()
                try:
                    while child.poll() is None:
                        update('RUNNING', child_pid=child.pid)
                        if time.monotonic() - started >= spec['timeout_s']:
                            os.killpg(child.pid, signal.SIGTERM)
                            try:
                                child.wait(timeout=5)
                            except subprocess.TimeoutExpired:
                                os.killpg(child.pid, signal.SIGKILL)
                                child.wait()
                            return update('FAILED', reason='TIMEOUT', exit_code=child.returncode)
                        time.sleep(0.2 if spec.get('test_fast') else 5)
                finally:
                    if child.poll() is None:
                        os.killpg(child.pid, signal.SIGTERM)
                        child.wait()
            if child.returncode != 0:
                return update('FAILED', reason='NONZERO_EXIT', exit_code=child.returncode)
            for name, expected in spec['frozen'].items():
                if digest(safe(root, name)) != expected:
                    raise ValueError('frozen input changed during run')
            artifacts = {}
            for name in spec['artifacts']:
                path = safe(folder, name)
                if not path.is_file():
                    raise ValueError('missing artifact: ' + name)
                artifacts[name] = {'sha256': digest(path), 'bytes': path.stat().st_size}
            summary = None
            if spec.get('summary'):
                path = safe(folder, spec['summary'])
                with path.open('rb') as f:
                    raw = f.read(32769)
                if len(raw) > 32768:
                    raise ValueError('summary exceeds 32 KiB')
                json.loads(raw)
                summary = base64.b64encode(raw).decode()
            return update('COMPLETE', exit_code=0, artifacts=artifacts, summary=summary)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
            return update('FAILED', reason=str(exc)[:300])


def main():
    p = argparse.ArgumentParser()
    p.add_argument('action', choices=['launch', 'status', 'execute'])
    p.add_argument('payload')
    a = p.parse_args()
    spec = json.loads(Path(a.payload).read_text() if a.action == 'execute' else base64.b64decode(a.payload))
    if a.action == 'launch':
        result = launch(spec)
    elif a.action == 'execute':
        result = execute(spec)
    else:
        result = status(folder_for(spec)[1])
    print(json.dumps(result, allow_nan=False))


if __name__ == '__main__':
    main()
