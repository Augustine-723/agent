"""Carry a topic's discussion into its existing workspace worker."""
from difflib import unified_diff
from pathlib import PurePosixPath
from urllib.parse import urlsplit

import workspace11 as ws

FIELDS = {'question': 3200, 'decision': 5000, 'objective': 1800, 'guidance': 6000}
SOURCE = {'.py', '.md', '.txt', '.csv', '.json', '.jsonl', '.toml', '.ini',
          '.yaml', '.yml', '.cfg', '.xml', '.sumocfg', '.tsv', '.rst',
          '.html', '.css', '.js', '.mjs', '.ts', '.tsx', '.jsx', '.sql', '.sh'}


def handoff(value):
    if not isinstance(value, dict):
        raise ValueError('找不到要接續的討論')
    context = {key: item.strip()[:limit] for key, limit in FIELDS.items()
               if isinstance(item := value.get(key), str) and item.strip()}
    references = value.get('references')
    links = []
    if isinstance(references, list):
        for item in references[:12]:
            if not isinstance(item, str) or len(item) > 650:
                continue
            try:
                url = urlsplit(item)
                if url.scheme in ('http', 'https') and url.hostname and not url.username:
                    links.append(url._replace(query='', fragment='').geturl())
            except ValueError:
                continue
    context['references'] = list(dict.fromkeys(links))
    if not any(context.get(key) for key in FIELDS):
        raise ValueError('請先討論，或輸入要達成的目標')
    return context


def validate(files):
    if not isinstance(files, dict) or len(files) > 120:
        raise ValueError('請縮小這次的程式變更範圍')
    paths = set()
    total = 0
    for name, content in files.items():
        ws.valid_relative(name)
        path = PurePosixPath(name)
        if not ws.accepted(name) or path.suffix.lower() not in SOURCE or path.parts[0].lower() == 'out':
            raise ValueError('不支援的工作副本路徑：' + name)
        if not isinstance(content, str) or '\0' in content or name.casefold() in paths:
            raise ValueError('程式變更含無效文字或重複路徑')
        paths.add(name.casefold())
        total += len(content.encode('utf-8'))
    if total > 5_000_000:
        raise ValueError('程式變更合計限 5 MB')


def difference(entries, changes):
    parts = []
    remaining = 500_000
    for name, content in changes.items():
        before = ws.read_text(entries[name], 500_000) if name in entries else ''
        if name in entries and entries[name].stat().st_size > 500_000:
            patch = f'{name}：原檔超過差異預覽大小，請查看完整工作副本。\n'
        else:
            patch = ''.join(unified_diff(before.splitlines(keepends=True),
                                         content.splitlines(keepends=True),
                                         fromfile='a/'+name if name in entries else '/dev/null',
                                         tofile='b/'+name))
        parts.append(patch[:remaining])
        remaining -= len(patch[:remaining])
        if not remaining:
            return ''.join(parts) + '\n差異已截短，請查看完整工作副本。\n'
    return ''.join(parts)
