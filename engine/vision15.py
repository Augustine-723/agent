"""General-purpose local vision adapter with Codex primary + Gemini (agy) fallback.

Reusable for screenshot verification, training curve inspection, paper figures,
and marketplace listing image checks without paid API keys.
"""
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ALLOWED_EXTS = {'.png', '.jpg', '.jpeg', '.webp', '.gif'}
MAX_IMAGES = 6
MAX_IMAGE_BYTES = 12 * 1024 * 1024
QUOTA_RE = re.compile(
    r'quota.{0,30}(exceeded|exhausted|reached)|usage limit|rate.limit.{0,20}(exceeded|reached)|resource_exhausted|insufficient_quota|429',
    re.I,
)


def codex_binary():
    path = shutil.which('codex')
    if not path:
        raise ValueError('找不到 codex CLI，無法執行多模態看圖')
    return path


def agy_binary():
    path = shutil.which('agy')
    if not path:
        raise ValueError('找不到 agy CLI，無法使用 Gemini 備援看圖')
    return path


def _codex_quota_exhausted():
    try:
        import usage
        snap = usage.snapshot('o')
        rows = snap.get('rows') or []
        return bool(rows) and any(bool(r.get('exhausted')) for r in rows)
    except Exception:
        return False


def _parse_json_output(raw):
    text = (raw or '').strip()
    if text.startswith('```'):
        text = re.sub(r'^```(?:json)?\s*', '', text)
        text = re.sub(r'\s*```$', '', text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r'\{[\s\S]*\}', text)
        if m:
            return json.loads(m.group(0))
        raise


def _inspect_with_codex(paths, prompt, *, model='gpt-6.2-sol', effort='low', schema=None, timeout_s=120):
    binary = codex_binary()
    with tempfile.TemporaryDirectory(prefix='duo-vision-') as td:
        tmp = Path(td)
        out_file = tmp / 'last_message.txt'
        args = [
            binary, 'exec',
            '--ephemeral',
            '--skip-git-repo-check',
            '--sandbox', 'read-only',
            '--model', model,
            '-c', f'model_reasoning_effort="{effort}"',
            '-o', str(out_file),
        ]
        if schema is not None:
            schema_file = tmp / 'schema.json'
            schema_file.write_text(json.dumps(schema, ensure_ascii=False), encoding='utf-8')
            args.extend(['--output-schema', str(schema_file)])
        for p in paths:
            args.extend(['-i', str(p)])
        args.append('-')

        proc = subprocess.run(
            args,
            input=prompt,
            cwd=str(tmp),
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        raw = out_file.read_text(encoding='utf-8').strip() if out_file.is_file() else (proc.stdout or '').strip()
        if proc.returncode != 0 and not raw:
            err = (proc.stderr or proc.stdout or '').strip()[:300]
            raise RuntimeError(f'Codex 看圖失敗（exit {proc.returncode}）：{err}')
        if schema is not None:
            return _parse_json_output(raw)
        return {'text': raw}


def _inspect_with_gemini(paths, prompt, *, gemini_model='gemini-4-neon-low', schema=None, timeout_s=120):
    binary = agy_binary()
    with tempfile.TemporaryDirectory(prefix='duo-vision-agy-') as td:
        tmp = Path(td)
        local_names = []
        for idx, p in enumerate(paths):
            name = f'img_{idx}{p.suffix.lower()}'
            shutil.copy2(p, tmp / name)
            local_names.append(name)

        full_prompt = (
            '請先讀取並檢視目前工作目錄中的圖片檔案（' + '、'.join(local_names) + '），'
            '再嚴格依據以下要求回答：\n\n' + prompt
        )
        args = [
            binary,
            '--print',
            '--sandbox',
            '--dangerously-skip-permissions',
            '--disable-slash-commands',
            '--model', gemini_model,
            '--output-format', 'text',
            '--print-timeout', f'{int(timeout_s)}s',
        ]
        if schema is not None:
            schema_file = tmp / 'schema.json'
            schema_file.write_text(json.dumps(schema, ensure_ascii=False), encoding='utf-8')
            args.extend(['--json-schema', str(schema_file)])

        proc = subprocess.run(
            args,
            input=full_prompt,
            cwd=str(tmp),
            capture_output=True,
            text=True,
            timeout=timeout_s + 15,
            check=False,
        )
        raw = (proc.stdout or '').strip()
        if proc.returncode != 0 and not raw:
            err = (proc.stderr or proc.stdout or '').strip()[:300]
            raise RuntimeError(f'Gemini 看圖失敗（exit {proc.returncode}）：{err}')
        if schema is not None:
            return _parse_json_output(raw)
        return {'text': raw}


def inspect_images(images, prompt, *, model='gpt-6.2-sol', gemini_model='gemini-4-neon-low',
                   provider='auto', effort='low', schema=None, timeout_s=120):
    if not images:
        raise ValueError('至少需提供一張圖片')
    paths = [Path(p).expanduser().resolve() for p in images[:MAX_IMAGES]]
    for p in paths:
        if not p.is_file():
            raise ValueError('找不到圖片檔案：' + str(p))
        if p.suffix.lower() not in ALLOWED_EXTS:
            raise ValueError('不支援的圖片格式：' + p.suffix)
        if p.stat().st_size > MAX_IMAGE_BYTES:
            raise ValueError('圖片檔案超過大小上限：' + p.name)

    if provider == 'gemini':
        return _inspect_with_gemini(paths, prompt, gemini_model=gemini_model, schema=schema, timeout_s=timeout_s)
    if provider == 'codex':
        return _inspect_with_codex(paths, prompt, model=model, effort=effort, schema=schema, timeout_s=timeout_s)

    if _codex_quota_exhausted() or not shutil.which('codex'):
        if shutil.which('agy'):
            return _inspect_with_gemini(paths, prompt, gemini_model=gemini_model, schema=schema, timeout_s=timeout_s)

    try:
        return _inspect_with_codex(paths, prompt, model=model, effort=effort, schema=schema, timeout_s=timeout_s)
    except Exception as err:
        if shutil.which('agy') and (QUOTA_RE.search(str(err)) or isinstance(err, (RuntimeError, ValueError))):
            return _inspect_with_gemini(paths, prompt, gemini_model=gemini_model, schema=schema, timeout_s=timeout_s)
        raise
