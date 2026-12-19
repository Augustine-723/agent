import re
import time
from dataclasses import dataclass

import usage


FIVE_HOUR_PAUSE = '五小時額度已用完，其他啟用的模型也無可用額度。進度已保存。額度恢復後，請手動繼續。'


@dataclass(frozen=True)
class FiveHourPause:
    resets: dict[str, int | None]


def matching_rows(snapshot, provider):
    rows = snapshot.get('o' if provider == 'o' else 'g', {}).get('rows', [])
    for row in rows:
        name = row.get('group', '').lower()
        bucket = row.get('bucket', '').lower()
        if provider == 'o':
            matches = row.get('limitId', '').lower() == 'codex' or name == 'codex'
        elif provider == 'g':
            matches = bucket.startswith('gemini-') or name.startswith('gemini')
        else:
            matches = bucket.startswith('3p-') or 'claude' in name
        if matches:
            yield row


def available(snapshot, p):
    rows = list(matching_rows(snapshot, p))
    if any(exhausted(row) for row in rows):
        return False
    if not rows or not all(type(row.get('left')) in (int, float) and
                           (row['left'] > 0 or row.get('exhausted') is False) for row in rows):
        return None
    return True


def exhausted(row):
    return row.get('exhausted', row.get('left') == 0 and type(row.get('left')) in (int, float)) is True


def five_hour_window(row):
    window = ' '.join(str(row.get(key) or '') for key in ('window', 'bucket'))
    if not window.strip():
        window = str(row.get('group') or '')
    return bool(re.search(r'\b(?:5[\s-]*(?:h|hrs?|hours?)|five[\s-]*hours?|300[\s-]*(?:min|minutes?))\b',
                          window, re.IGNORECASE))


def confirmed_pause(snapshot, team, now):
    """Require an exhausted official window for every enabled route."""
    has_five_hour = False
    reset_by_model = {}
    for p in team:
        rows = [row for row in matching_rows(snapshot, p) if exhausted(row)]
        if not rows:
            return None
        has_five_hour |= any(five_hour_window(row) for row in rows)
        resets = [row.get('reset') for row in rows]
        times = [int(value) for value in resets if type(value) in (int, float) and value > 0]
        if any(value <= now * 1000 for value in times):
            return None
        reset_by_model[p] = max(times) if len(times) == len(resets) else None
    return FiveHourPause(reset_by_model) if has_five_hour else None


def choose(config, wanted, blocked, off=False):
    team = (['g'] if off else ['o', 'g']) + (['c'] if config.get('third') else [])
    team = [p for p in team if p not in config.get('disabled', [])
            and (p == 'o' or p+'m' not in config or str(config[p+'m']).lower().startswith(
                'gemini' if p == 'g' else 'claude-'))]
    if not team:
        return None, '沒有可用的已授權模型 CLI'
    snapshot = usage.snapshot()
    now = time.time()
    raw_status = {p: available(snapshot, p) for p in team}
    status = {p: raw_status[p] if blocked.get(p, 0) <= now else False for p in team}
    for p in dict.fromkeys([wanted] + team):
        if status.get(p):
            return p, ''
    cooling = [p for p in team if blocked.get(p, 0) > now and raw_status[p] is not False]
    if cooling:
        wait_s = max(1, int(min(blocked[p] for p in cooling) - now))
        return None, f'模型暫時冷卻中（約 {wait_s} 秒後自動重試），目前並非額度不足'
    pause = confirmed_pause(snapshot, team, now)
    if pause:
        return None, pause
    return None, ('可用額度未能確認' if None in status.values()
                  else '啟用的額度群組暫無可用額度') + '，每分鐘重新查詢'
