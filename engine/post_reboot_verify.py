"""One-shot post-reboot recovery verifier for DuoAI Host A.

Checks:
1. All required user systemd services & timers are active.
2. http://127.0.0.1:18747/runtime19 responds HTTP 200.
3. SQLite integrity_check on studio.sqlite, autodev_memory.sqlite, discord_companion_state.sqlite.
4. Host health monitor (confirms /var/run/reboot-required cleared & GPU/NVIDIA driver healthy).
5. Sends ONE concise deduplicated recovery report to Discord and disables itself so it doesn't repeat on future boots.
"""
import json
from pathlib import Path
import sqlite3
import subprocess
import time
import urllib.request

import host_health_monitor as hm

REQUIRED_UNITS = (
    "duo-engine.service",
    "duo-scheduler.timer",
    "duo-luna.timer",
    "duo-discord-companion.service",
    "duo-autodev-tick.timer",
    "duo-host-health.timer",
)


def check_units():
    out = {}
    for u in REQUIRED_UNITS:
        p = subprocess.run(["systemctl", "--user", "is-active", u], capture_output=True, text=True, timeout=5)
        out[u] = (p.stdout or "").strip() or "unknown"
    return out


def check_runtime_http(base_url="http://127.0.0.1:18747", *, max_wait_s=60.0, interval_s=2.0, req_timeout_s=15.0):
    """Bounded readiness polling loop capturing exact HTTP status, attempts, latency, and last error."""
    deadline = time.monotonic() + float(max_wait_s)
    attempts = 0
    last_error = None
    last_code = None
    t0 = time.monotonic()
    while True:
        attempts += 1
        req = urllib.request.Request(
            f"{base_url}/runtime19",
            data=json.dumps({"action": "workspace", "project_id": "system-inspection"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Origin": base_url},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=req_timeout_s) as resp:
                last_code = resp.status
                body = json.loads(resp.read().decode("utf-8"))
                if resp.status == 200 and "answer" in body:
                    return {
                        "ok": True,
                        "http_code": resp.status,
                        "attempts": attempts,
                        "elapsed_s": round(time.monotonic() - t0, 3),
                        "last_error": None,
                    }
                last_error = f"unexpected_body_keys:{sorted(body.keys())}"
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
        if time.monotonic() >= deadline:
            return {
                "ok": False,
                "http_code": last_code,
                "attempts": attempts,
                "elapsed_s": round(time.monotonic() - t0, 3),
                "last_error": last_error,
            }
        time.sleep(interval_s)


def check_sqlite_integrity():
    home = Path.home() / ".duo-research"
    res = {}
    for name in ("studio.sqlite", "autodev_memory.sqlite", "discord_companion_state.sqlite"):
        p = home / name
        if not p.is_file():
            res[name] = "missing"
            continue
        try:
            con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5.0)
            row = con.execute("PRAGMA integrity_check").fetchone()
            con.close()
            res[name] = row[0] if row else "unknown"
        except Exception as exc:
            res[name] = f"error:{type(exc).__name__}"
    return res


def main():
    units = check_units()
    http_res = check_runtime_http()
    http_ok = bool(http_res["ok"])
    db_ok = check_sqlite_integrity()
    snap = hm.collect_snapshot()
    assess = hm.assess_health(snap)

    all_units_ok = all(v == "active" for v in units.values())
    all_db_ok = all(v == "ok" for v in db_ok.values())
    reboot_cleared = not (snap.get("reboot") or {}).get("required")
    gpu_ok = bool((snap.get("gpu") or {}).get("healthy", True))

    overall = all_units_ok and http_ok and all_db_ok and reboot_cleared and gpu_ok
    report = {
        "ts": round(time.time(), 1),
        "overall_ok": overall,
        "units": units,
        "runtime_http_18747": http_ok,
        "runtime_http_detail": http_res,
        "sqlite_integrity": db_ok,
        "reboot_required_cleared": reboot_cleared,
        "gpu_healthy": gpu_ok,
        "remote_admin": snap.get("remote_admin"),
        "tls_metadata": snap.get("tls_metadata"),
        "auth_readiness": snap.get("auth_readiness"),
        "owner_confirmed_access": "requires_owner_verification",
        "uptime_days": snap.get("uptime_days"),
        "urgency": assess.get("urgency"),
    }
    out_p = Path.home() / ".duo-research" / "last_post_reboot_verify.json"
    out_p.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    # Send one concise Discord report
    level = "milestone" if overall else "blocker"
    bad_units = [k for k, v in units.items() if v != "active"]
    summary = (
        f"Host A 重開機後自動恢復驗證：{'全部通過 ✅' if overall else '發現異常 ⚠️'}。"
        f"服務 {sum(1 for v in units.values() if v == 'active')}/{len(units)} 運作中"
        + (f"（異常：{', '.join(bad_units)}）" if bad_units else "")
        + f"，18747 API {'OK' if http_ok else 'FAIL'}，SQLite {'OK' if all_db_ok else db_ok}，"
        f"reboot-required {'已清除' if reboot_cleared else '仍存在'}，GPU {'正常' if gpu_ok else '異常'}。"
    )
    subprocess.run(
        [
            "/home/augustine/midnight-luna/.venv/bin/python",
            "/home/augustine/DuoAI-semantic-core/engine/discord_notify.py",
            "--level", level,
            "--event-key", f"post-reboot-{int(time.time()) // 600}",
            "--summary", summary,
        ],
        cwd="/home/augustine/DuoAI-semantic-core/engine",
        timeout=40,
    )
    # Disable one-shot verifier so it only runs for this maintenance reboot
    subprocess.run(["systemctl", "--user", "disable", "duo-post-reboot-verify.service"], timeout=10)
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
