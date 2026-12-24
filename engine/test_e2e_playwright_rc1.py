"""Reproducible Playwright E2E acceptance suite for DuoAI RC1 (isolated staging)."""
import json
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request

from playwright.sync_api import sync_playwright

ENGINE = pathlib.Path(__file__).resolve().parent
PYTHON = sys.executable
PORT = 18799
BASE = f"http://127.0.0.1:{PORT}"


def wait_ready(url, timeout_s=30):
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def main():
    staging = tempfile.mkdtemp(prefix="duo-e2e-rc1-")
    log_path = staging + ".log"
    proc = None
    results = {}
    try:
        with open(log_path, "wb") as logf:
            proc = subprocess.Popen(
                [PYTHON, "-u", str(ENGINE / "Duo.py"), "--dev-state", staging, "--port", str(PORT), "--no-browser"],
                stdout=logf,
                stderr=subprocess.STDOUT,
            )
        assert wait_ready(BASE + "/"), "staging server failed to start"
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True, args=["--no-sandbox"])
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))

            # 1. Cold load + FOUC guard
            page.goto(BASE + "/", wait_until="networkidle", timeout=15000)
            page.wait_for_timeout(800)
            results["fouc_cold_boot"] = page.evaluate("() => document.documentElement.dataset.rt19boot === '1'")
            results["view_visible"] = page.locator("#runtime19View").is_visible()

            # 2. Layout geometry (1280x720)
            geom = page.evaluate("""() => {
                const rail = document.querySelector('#runtime19View .dw-rail');
                return {
                    doc_scroll_h: document.documentElement.scrollHeight,
                    win_h: window.innerHeight,
                    rail_sw: rail ? rail.scrollWidth : null,
                    rail_cw: rail ? rail.clientWidth : null,
                };
            }""")
            results["layout_ok"] = geom["doc_scroll_h"] == geom["win_h"] and geom["rail_sw"] <= geom["rail_cw"]
            results["layout_metrics"] = geom

            # 3. Reload persistence of boot guard + view
            page.reload(wait_until="networkidle", timeout=15000)
            page.wait_for_timeout(800)
            results["reload_ok"] = page.evaluate(
                "() => document.documentElement.dataset.rt19boot === '1' && !document.getElementById('runtime19View').hidden"
            )

            # 4. Composer visible & interactive
            composer = page.locator("textarea[aria-label='描述你的目標']")
            results["composer_visible"] = composer.is_visible()

            # 5. Zero uncaught JS errors
            results["zero_page_errors"] = len(errors) == 0
            results["page_errors"] = errors
            browser.close()
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
        shutil.rmtree(staging, ignore_errors=True)
        pathlib.Path(log_path).unlink(missing_ok=True)

    print(json.dumps(results, indent=2, ensure_ascii=False))
    assert all(results[k] for k in ("fouc_cold_boot", "view_visible", "layout_ok", "reload_ok", "composer_visible", "zero_page_errors"))
    print("E2E_PLAYWRIGHT_RC1 PASS")


if __name__ == "__main__":
    main()
