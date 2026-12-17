"""Compact, evidence-based results for the discussion page."""
import math


def clean_text(value, limit=1800):
    if not isinstance(value, str):
        return ''
    value = value.strip()
    if value.startswith(('{', '[{"', '\x60\x60\x60json', 'Exit ')):
        return ''
    return value[:limit]


def summarize(record):
    runs = [h for h in record['history'] if 'version' in h]
    completed = record['state'] == 'done'
    mode = record['mode']
    raw = record.get('report', '')
    conclusion = record.get('conclusion', {})
    scores = [
        {'run': h['version'], 'value': h['score']}
        for h in runs
        if not h.get('exit') and isinstance(h.get('score'), (int, float))
        and math.isfinite(h['score'])
    ]
    best = max(scores, key=lambda s: s['value'] * record.get('direction', 1), default=None)
    reason = record.get('stopReason') or ''
    if completed and not reason and '，已停止。' in raw.split('\n', 1)[0]:
        reason = raw.split('\n', 1)[0]
    if completed and not reason and raw.startswith('程式版本已執行過'):
        reason = raw.split('\n', 1)[0]

    if mode == 'stats' and completed:
        title, finding = 'CSV 統計完成', '已從匯入的 CSV 計算各數值欄位的樣本數、平均與標準差。'
    elif record.get('state')=='blocked' and not runs:
        title, finding = '需要處理', '目前尚未執行。'
    elif not runs:
        title, finding = '研究說明', '這次沒有 Docker 實測。'
    else:
        last = runs[-1]
        title = '實驗結果' if completed else '已保存的執行結果'
        count = sum(h['exit'] == 0 for h in runs)
        finding = f'共執行 {len(runs)} 次，{count} 次正常結束。'
        if last['exit']:
            finding += f'最後一次執行失敗（Exit {last["exit"]}）。'

    if best:
        if '未改善' in reason:
            next_step = '先確認 score 的定義、評估種子與對照組，再指定下一個要測的變因。'
        else:
            next_step = '可在下方要求比較最高表現的版本與基準，並列出使用的資料和限制。'
    elif runs and runs[-1]['exit']:
        next_step = '可在下方要求根據最後一輪的日誌找出失敗原因，再重跑最小測試。'
    elif not runs:
        next_step = '可在下方補充資料或指定要做的測試。'
    else:
        next_step = '可在下方要求核對輸出並說明它能支持的結論。'
    if mode == 'stats':
        next_step = '可在下方詢問統計摘要，或指定要做的配對比較。'

    explanation = clean_text(conclusion.get('summary'))
    if completed and not reason and mode == 'agent':
        explanation = explanation or clean_text(raw)
    artifacts = []
    for i, version in enumerate(record.get('versions', []), 1):
        result = version.get('result')
        if result:
            artifacts.extend({'run': i, 'name': name} for name in result['files'])
    return {
        'title': title, 'finding': finding, 'reason': reason,
        'explanation': explanation, 'limitations': clean_text(conclusion.get('limitations'), 600),
        'next': clean_text(conclusion.get('next'), 440) or next_step,
        'scores': scores, 'best': best, 'direction': record.get('direction', 1),
        'runs': len(runs), 'artifacts': artifacts[-60:], 'stats': raw[:4500] if mode == 'stats' and completed else '',
    }


def context(record):
    result = summarize(record)
    lines = [record['goal'][:900], result['finding'], result['reason'], result['explanation'],
             result['limitations']]
    if result['best']:
        lines.append('程式回報 score：'+', '.join(
            f"第 {s['run']} 輪 {s['value']:.8g}" for s in result['scores'][-12:]))
    for version in reversed(record.get('versions', [])):
        if result_data := version.get('result'):
            lines.extend(f'{name}：{body[:320]}' for name, body in list(result_data['files'].items())[:6])
            lines.append('最近日誌節錄：'+result_data.get('log','')[-750:])
            break
    return '\n'.join(filter(None, lines))[:3800]
