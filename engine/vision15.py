"""General-purpose local vision adapter using Codex CLI (-i / --output-schema).

Reusable for screenshot verification, training curve inspection, paper figures,
and marketplace listing image checks without paid API keys.
"""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

ALLOWED_EXTS = {'.png', '.jpg', '.jpeg', '.webp', '.gif'}
MAX_IMAGES = 6
MAX_IMAGE_BYTES = 12 * 1024 * 1024


def codex_binary():
    path = shutil.which('codex')
    if not path:
        raise ValueError('找不到 codex CLI，無法執行多模態看圖')
    return path


def inspect_images(images, prompt, *, model='gpt-6.2-sol', effort='low', schema=None, timeout_s=120):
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
            return json.loads(raw)
        return {'text': raw}
