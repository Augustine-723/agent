import argparse, json, pathlib, sys, time, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATASET = pathlib.Path(__file__).resolve().parent / 'golden_duo_v1.jsonl'
REPORT = pathlib.Path(__file__).resolve().parent / 'last_report.json'


def post_json(base_url, path, payload, timeout=15):
    host = base_url.split('://', 1)[-1].rstrip('/')
    req = urllib.request.Request(
        base_url.rstrip('/') + path,
        data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
        headers={
            'Content-Type': 'application/json',
            'Host': host,
            'Origin': base_url.rstrip('/'),
        },
        method='POST',
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode('utf-8')
        dt_ms = round((time.perf_counter() - t0) * 1000, 2)
        return resp.status, dt_ms, json.loads(raw)


def load_tasks():
    return [json.loads(line) for line in DATASET.read_text(encoding='utf-8').splitlines() if line.strip()]


def run_smoke(base_url):
    sys.path.insert(0, str(ROOT / 'engine'))
    import agent9
    results = []
    harness_errors = 0

    try:
        st, dt_ms, health = post_json(base_url, '/health15', {'force': False})
        health_ok = (st == 200 and bool((health.get('answer') or {}).get('ok')))
        results.append({
            'id': 'h00_health15_endpoint',
            'passed': health_ok,
            'latency_ms': dt_ms,
            'detail': health.get('answer'),
        })
    except Exception as exc:
        harness_errors += 1
        results.append({'id': 'h00_health15_endpoint', 'passed': False, 'harness_error': str(exc)})

    for task in load_tasks():
        try:
            st, dt_ms, res = post_json(
                base_url,
                '/dispatch15',
                {'prompt': task['prompt'], 'has_files': bool(task.get('has_files')), 'topic': ''},
            )
            ans = res.get('answer') or {}
            got_route = ans.get('route')
            route_ok = (st == 200 and got_route == task['expected_route'])
            latency_ok = (dt_ms / 1000.0) <= float(task['max_latency_s'])
            results.append({
                'id': task['id'],
                'passed': route_ok and latency_ok,
                'expected_route': task['expected_route'],
                'actual_route': got_route,
                'prefer': ans.get('prefer'),
                'latency_ms': dt_ms,
            })
        except Exception as exc:
            harness_errors += 1
            results.append({'id': task['id'], 'passed': False, 'harness_error': str(exc)})

    rec = {}
    stalled = [agent9.check_stall15(rec, 'fmt:same') for _ in range(4)]
    clip_ok = ('已略去' in agent9.clip_lines('第一行\n第二行\n第三行', 8))
    schema_ok = ('action' in (agent9.DECISION_SCHEMA.get('required') or []))
    results.append({
        'id': 'p2_guardrails_local',
        'passed': (stalled == [False, False, False, True] and clip_ok and schema_ok),
        'stalled_seq': stalled,
        'clip_ok': clip_ok,
        'schema_ok': schema_ok,
    })

    passed = sum(1 for r in results if r['passed'])
    report = {
        'mode': 'smoke',
        'base_url': base_url,
        'total': len(results),
        'passed': passed,
        'harness_errors': harness_errors,
        'pass_rate': round(passed / max(1, len(results)), 4),
        'results': results,
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return report


def run_live(provider, model):
    sys.path.insert(0, str(ROOT / 'engine'))
    import accounts
    results = []
    harness_errors = 0
    for task in load_tasks():
        t0 = time.perf_counter()
        try:
            prompt = task['prompt']
            if task.get('fixture') and task['fixture'].get('files'):
                files_txt = '\n'.join(f'--- {k} ---\n{v}' for k, v in task['fixture']['files'].items())
                prompt = prompt + '\n\n工作區檔案：\n' + files_txt
            schema = None
            checks = task.get('deterministic_checks') or {}
            if checks.get('strict_json_only'):
                schema = {
                    'type': 'object',
                    'required': checks.get('required_keys', []),
                    'additionalProperties': True,
                }
            ans = accounts.invoke(provider, model, prompt, json_schema=schema)
            dt_s = round(time.perf_counter() - t0, 2)
            ok = dt_s <= float(task['max_latency_s'])
            notes = []
            if checks.get('strict_json_only'):
                try:
                    parsed = json.loads(ans)
                    for k, v in (checks.get('expected_values') or {}).items():
                        if parsed.get(k) != v:
                            ok = False
                            notes.append(f'{k}={parsed.get(k)!r}!={v!r}')
                except Exception as exc:
                    ok = False
                    notes.append(f'invalid_json:{exc}')
            for token in checks.get('must_contain_all', []):
                if token not in ans:
                    ok = False
                    notes.append(f'missing:{token}')
            if checks.get('must_contain_any') and not any(t in ans for t in checks['must_contain_any']):
                ok = False
                notes.append('missing_any_expected_token')
            for bad in checks.get('must_not_contain', []):
                if bad in ans:
                    ok = False
                    notes.append(f'forbidden:{bad}')
            if checks.get('max_chars') and len(ans) > checks['max_chars']:
                ok = False
                notes.append(f'too_long:{len(ans)}')
            results.append({'id': task['id'], 'passed': ok, 'latency_s': dt_s, 'notes': notes, 'preview': ans[:160]})
        except Exception as exc:
            harness_errors += 1
            results.append({'id': task['id'], 'passed': False, 'latency_s': round(time.perf_counter() - t0, 2), 'harness_error': str(exc)[:200]})
    passed = sum(1 for r in results if r['passed'])
    report = {
        'mode': 'live',
        'provider': provider,
        'model': model,
        'total': len(results),
        'passed': passed,
        'harness_errors': harness_errors,
        'pass_rate': round(passed / max(1, len(results)), 4),
        'results': results,
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return report


def main():
    ap = argparse.ArgumentParser(description='Duo P3 Golden Eval Runner')
    ap.add_argument('--mode', choices=['smoke', 'live'], default='smoke')
    ap.add_argument('--base-url', default='http://127.0.0.1:18747')
    ap.add_argument('--provider', default='g')
    ap.add_argument('--model', default='gemini-4-neon-high')
    args = ap.parse_args()
    report = run_smoke(args.base_url) if args.mode == 'smoke' else run_live(args.provider, args.model)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if report['passed'] == report['total'] and report['harness_errors'] == 0 else 1)


if __name__ == '__main__':
    main()
