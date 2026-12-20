#!/usr/bin/env python3
"""Reproducible DuoAI v19.2 website performance, UX, and reliability audit."""
import gzip
import json
import os
import statistics
import subprocess
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

PROD_URL = "http://127.0.0.1:18747"
ISO_URL = "http://127.0.0.1:18765"
OUT = Path(__file__).resolve().parent
SHOTS = OUT / "screenshots"
TRACES = OUT / "traces"
SHOTS.mkdir(parents=True, exist_ok=True)
TRACES.mkdir(parents=True, exist_ok=True)


def stats(values):
    if not values:
        return {"n": 0}
    s = sorted(values)
    def pct(p):
        idx = (len(s) - 1) * p
        lo = int(idx)
        hi = min(lo + 1, len(s) - 1)
        return round(s[lo] + (s[hi] - s[lo]) * (idx - lo), 2)
    return {
        "n": len(s),
        "min": round(s[0], 2),
        "median": round(statistics.median(s), 2),
        "p95": pct(0.95),
        "max": round(s[-1], 2),
        "stdev": round(statistics.stdev(s), 2) if len(s) > 1 else 0.0,
    }


def api_bench(base, path, payload=None, samples=20, accept_gzip=True):
    latencies, sizes, encodings, errors = [], [], set(), 0
    headers = {"Accept-Encoding": "gzip"} if accept_gzip else {}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers.update({"Content-Type": "application/json", "Origin": base})
    for _ in range(samples):
        req = urllib.request.Request(f"{base}{path}", data=data, headers=headers, method="POST" if data else "GET")
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read()
                latencies.append((time.perf_counter() - t0) * 1000.0)
                sizes.append(len(raw))
                encodings.add(resp.headers.get("Content-Encoding", "none"))
        except Exception:
            errors += 1
        time.sleep(0.03)
    return {
        "endpoint": f"{'POST' if data else 'GET'} {path}",
        "accept_gzip": accept_gzip,
        "latency_ms": stats(latencies),
        "transferred_bytes": stats(sizes),
        "content_encoding": sorted(encodings),
        "error_count": errors,
    }


def collect_nav_metrics(page, url):
    reqs = []
    console_errors = []
    page_errors = []

    def on_resp(resp):
        reqs.append({
            "url": resp.url.replace(PROD_URL, "PROD").replace(ISO_URL, "ISO"),
            "status": resp.status,
            "method": resp.request.method,
            "content_encoding": resp.headers.get("content-encoding", "none"),
            "cache_control": resp.headers.get("cache-control", ""),
        })

    def on_console(msg):
        if msg.type == "error":
            console_errors.append(msg.text[:200])

    page.on("response", on_resp)
    page.on("console", on_console)
    page.on("pageerror", lambda e: page_errors.append(str(e)[:200]))

    page.goto(url, wait_until="networkidle", timeout=20000)
    page.wait_for_timeout(150)

    perf = page.evaluate("""() => {
      const nav = performance.getEntriesByType('navigation')[0];
      const fcp = performance.getEntriesByName('first-contentful-paint')[0];
      const resources = performance.getEntriesByType('resource').map(r => ({
        name: r.name, initiatorType: r.initiatorType,
        duration: r.duration, transferSize: r.transferSize,
        encodedBodySize: r.encodedBodySize, decodedBodySize: r.decodedBodySize
      }));
      const mem = performance.memory ? {
        usedJSHeapSize: performance.memory.usedJSHeapSize,
        totalJSHeapSize: performance.memory.totalJSHeapSize
      } : null;
      return {
        ttfb_ms: nav ? nav.responseStart - nav.startTime : null,
        dom_content_loaded_ms: nav ? nav.domContentLoadedEventEnd - nav.startTime : null,
        load_ms: nav ? nav.loadEventEnd - nav.startTime : null,
        transfer_bytes: nav ? nav.transferSize : null,
        encoded_bytes: nav ? nav.encodedBodySize : null,
        decoded_bytes: nav ? nav.decodedBodySize : null,
        fcp_ms: fcp ? fcp.startTime : null,
        resource_count: resources.length,
        resources,
        mem,
      };
    }""")

    # Remove listeners so warm reloads stay clean
    page.remove_listener("response", on_resp)
    page.remove_listener("console", on_console)

    urls = [f"{r['method']} {r['url']}" for r in reqs]
    dup_count = len(urls) - len(set(urls))
    return {
        **perf,
        "http_requests": len(reqs),
        "duplicate_requests": dup_count,
        "console_errors": console_errors,
        "page_errors": page_errors,
        "requests_detail": reqs,
    }


def dom_ux_audit(page):
    return page.evaluate("""() => {
      const overflowX = document.documentElement.scrollWidth > document.documentElement.clientWidth;
      const controls = [...document.querySelectorAll('button, input, select, textarea')];
      const unlabeled = controls.filter(el => {
        const text = (el.textContent || '').trim();
        const aria = el.getAttribute('aria-label') || el.getAttribute('aria-labelledby');
        const id = el.id;
        const lbl = id ? document.querySelector(`label[for="${id}"]`) : null;
        return !text && !aria && !lbl && el.type !== 'checkbox';
      }).length;
      const headings = [...document.querySelectorAll('h1,h2,h3')].map(h => h.tagName + ':' + h.textContent.trim().slice(0,30));
      const ids = [...document.querySelectorAll('[id]')].map(e => e.id);
      const dupIds = ids.filter((id, i) => ids.indexOf(id) !== i);
      const rt = document.getElementById('runtime19View');
      const truncatedSelects = rt ? [...rt.querySelectorAll('select')].map(s => ({
        label: s.getAttribute('aria-label'),
        width: Math.round(s.getBoundingClientRect().width),
        options: s.options.length
      })) : [];
      return {
        scroll_width: document.documentElement.scrollWidth,
        client_width: document.documentElement.clientWidth,
        overflow_x: overflowX,
        total_controls: controls.length,
        unlabeled_controls: unlabeled,
        headings,
        duplicate_ids: [...new Set(dupIds)],
        runtime19_visible: rt ? !rt.hidden : false,
        truncated_selects: truncatedSelects,
      };
    }""")


def main():
    report = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "environment": {
            "prod_url": PROD_URL,
            "iso_url": ISO_URL,
            "python": subprocess.check_output(["python3", "--version"], text=True).strip(),
            "cpu_count": os.cpu_count(),
        },
    }

    # 1. API latency benchmarks (20 samples each, read-only)
    report["api_benchmarks"] = [
        api_bench(PROD_URL, "/?runtime19=1", accept_gzip=True),
        api_bench(PROD_URL, "/?runtime19=1", accept_gzip=False),
        api_bench(PROD_URL, "/", accept_gzip=True),
        api_bench(PROD_URL, "/runtime19", {"action": "workspace"}, samples=12),
        api_bench(PROD_URL, "/chat114", {"action": "topics"}, samples=20),
        api_bench(PROD_URL, "/orchestrator16", {"action": "quota"}, samples=12),
        api_bench(PROD_URL, "/orchestrator16", {"action": "dashboard"}, samples=12),
    ]

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=["--no-sandbox", "--disable-gpu"])

        # 2. 12 Cold navigations (fresh context each)
        cold_runs = []
        for i in range(12):
            ctx = browser.new_context(viewport={"width": 1440, "height": 900})
            page = ctx.new_page()
            m = collect_nav_metrics(page, f"{PROD_URL}/?runtime19=1")
            if i == 0:
                (TRACES / "prod_cold_nav_trace.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
                page.screenshot(path=str(SHOTS / "prod_desktop_1440x900.png"), full_page=True)
                report["ux_dom_prod_1440"] = dom_ux_audit(page)
            cold_runs.append(m)
            ctx.close()

        # 3. 12 Warm navigations (same context, cache populated)
        warm_ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        warm_page = warm_ctx.new_page()
        collect_nav_metrics(warm_page, f"{PROD_URL}/?runtime19=1")  # prime cache
        warm_runs = [collect_nav_metrics(warm_page, f"{PROD_URL}/?runtime19=1") for _ in range(12)]
        warm_page.goto(f"{PROD_URL}/", wait_until="networkidle", timeout=20000)
        warm_page.wait_for_timeout(200)
        warm_page.screenshot(path=str(SHOTS / "prod_legacy_1440x900.png"), full_page=True)
        warm_ctx.close()

        def summarize_nav(runs):
            return {
                "samples": len(runs),
                "ttfb_ms": stats([r["ttfb_ms"] for r in runs if r["ttfb_ms"] is not None]),
                "fcp_ms": stats([r["fcp_ms"] for r in runs if r["fcp_ms"] is not None]),
                "dom_content_loaded_ms": stats([r["dom_content_loaded_ms"] for r in runs if r["dom_content_loaded_ms"] is not None]),
                "load_ms": stats([r["load_ms"] for r in runs if r["load_ms"] is not None]),
                "transfer_bytes": stats([r["transfer_bytes"] for r in runs if r["transfer_bytes"] is not None]),
                "decoded_bytes": stats([r["decoded_bytes"] for r in runs if r["decoded_bytes"] is not None]),
                "http_requests": stats([r["http_requests"] for r in runs]),
                "duplicate_requests": stats([r["duplicate_requests"] for r in runs]),
                "js_heap_used_bytes": stats([r["mem"]["usedJSHeapSize"] for r in runs if r.get("mem")]),
                "console_error_total": sum(len(r["console_errors"]) for r in runs),
                "page_error_total": sum(len(r["page_errors"]) for r in runs),
            }

        report["cold_nav_prod"] = summarize_nav(cold_runs)
        report["warm_nav_prod"] = summarize_nav(warm_runs)

        # 4. Isolated preview screenshots (desktop, expanded settings, tablet, mobile) + 20-cycle memory test
        iso_ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        iso_page = iso_ctx.new_page()
        iso_page.goto(f"{ISO_URL}/?runtime19=1", wait_until="networkidle", timeout=20000)
        iso_page.wait_for_timeout(200)
        iso_page.screenshot(path=str(SHOTS / "iso_writable_1440x900.png"), full_page=True)
        report["ux_dom_iso_1440"] = dom_ux_audit(iso_page)

        # Open advanced model/quota details
        iso_page.locator("summary", has_text="模型、額度與專案預設設定").click()
        iso_page.wait_for_timeout(150)
        iso_page.screenshot(path=str(SHOTS / "iso_adv_open_1440x900.png"), full_page=True)

        # Tablet & Mobile viewports
        for label, w, h in (("tablet_768x1024", 768, 1024), ("mobile_390x844", 390, 844)):
            iso_page.set_viewport_size({"width": w, "height": h})
            iso_page.wait_for_timeout(150)
            iso_page.screenshot(path=str(SHOTS / f"iso_{label}.png"), full_page=True)
            report[f"ux_dom_iso_{label}"] = dom_ux_audit(iso_page)

        # 20-cycle repeated navigation memory check (isolated preview)
        iso_page.set_viewport_size({"width": 1440, "height": 900})
        heap_series = []
        for cycle in range(20):
            iso_page.goto(f"{ISO_URL}/?runtime19=1", wait_until="networkidle", timeout=20000)
            mem = iso_page.evaluate("() => performance.memory ? performance.memory.usedJSHeapSize : null")
            if mem is not None:
                heap_series.append(mem)
        report["memory_20_cycles_iso"] = {
            "samples": len(heap_series),
            "start_bytes": heap_series[0] if heap_series else None,
            "end_bytes": heap_series[-1] if heap_series else None,
            "min_bytes": min(heap_series) if heap_series else None,
            "max_bytes": max(heap_series) if heap_series else None,
            "delta_bytes": (heap_series[-1] - heap_series[0]) if len(heap_series) >= 2 else None,
        }
        iso_ctx.close()
        browser.close()

    # 5. Server resource snapshot (read-only)
    ps_out = subprocess.check_output(
        ["systemctl", "--user", "show", "duo-engine.service", "-p", "MainPID,MemoryCurrent,MemoryPeak,CPUUsageNSec,ActiveState"],
        text=True
    ).strip()
    report["server_snapshot"] = dict(line.split("=", 1) for line in ps_out.splitlines() if "=" in line)
    db_size = Path("/home/augustine/.duo-research/studio.sqlite").stat().st_size
    report["server_snapshot"]["studio_sqlite_bytes"] = db_size

    (OUT / "measurements.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({
        "cold_fcp_median_ms": report["cold_nav_prod"]["fcp_ms"].get("median"),
        "cold_load_median_ms": report["cold_nav_prod"]["load_ms"].get("median"),
        "warm_load_median_ms": report["warm_nav_prod"]["load_ms"].get("median"),
        "cold_transfer_bytes_median": report["cold_nav_prod"]["transfer_bytes"].get("median"),
        "warm_transfer_bytes_median": report["warm_nav_prod"]["transfer_bytes"].get("median"),
        "console_errors": report["cold_nav_prod"]["console_error_total"],
        "mem_delta_bytes": report["memory_20_cycles_iso"]["delta_bytes"],
        "api_count": len(report["api_benchmarks"]),
    }, indent=2))


if __name__ == "__main__":
    main()
