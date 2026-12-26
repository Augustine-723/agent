"""Deterministic, read-only proactive host health monitor for DuoAI (zero LLM calls).

Safety invariants:
- Strictly read-only: NEVER reboots, shuts down, installs updates, stops workloads, or alters system settings.
- Evidence-based maintenance decisions (never recommends reboot purely from uptime).
- Checks active dispatch17/shared_objectives workloads before recommending any reboot window.
- Deduplicates alerts via discord_notify.py / SQLite so routine healthy checks produce zero notifications.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time

DEFAULT_HEALTH_DB = Path.home() / ".duo-research" / "autodev_memory.sqlite"
DEFAULT_STUDIO_DB = Path.home() / ".duo-research" / "studio.sqlite"


def _run_ro(cmd, timeout=6):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "").strip()
    except Exception:
        return -1, ""


def _read_reboot_required():
    rr = Path("/var/run/reboot-required")
    pkgs_p = Path("/var/run/reboot-required.pkgs")
    required = rr.is_file()
    pkgs = []
    if required and pkgs_p.is_file():
        pkgs = [x.strip() for x in pkgs_p.read_text(encoding="utf-8", errors="ignore").splitlines() if x.strip()][:12]
    return {"required": required, "packages": pkgs}


def _read_security_updates():
    stamp = Path("/var/lib/update-notifier/updates-available")
    if stamp.is_file():
        txt = stamp.read_text(encoding="utf-8", errors="ignore")
        for line in txt.splitlines():
            if "security" in line.lower():
                return {"summary": line.strip()[:160], "source": "update-notifier"}
    return {"summary": "unknown", "source": "none"}


def _read_mem():
    info = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0] in ("MemTotal:", "MemAvailable:", "SwapTotal:", "SwapFree:"):
                info[parts[0][:-1]] = int(parts[1]) // 1024  # MB
    except Exception:
        pass
    total = info.get("MemTotal", 0)
    avail = info.get("MemAvailable", 0)
    used_pct = round((1.0 - avail / total) * 100.0, 1) if total else 0.0
    return {"total_mb": total, "available_mb": avail, "used_pct": used_pct}


def _read_disk(path="/"):
    try:
        du = shutil.disk_usage(path)
        return {
            "path": path,
            "total_gb": round(du.total / (1024 ** 3), 1),
            "free_gb": round(du.free / (1024 ** 3), 1),
            "used_pct": round((du.used / du.total) * 100.0, 1) if du.total else 0.0,
        }
    except Exception:
        return {"path": path, "total_gb": 0.0, "free_gb": 0.0, "used_pct": 0.0}


def _read_cpu_temp_c():
    temps = []
    for p in Path("/sys/class/thermal").glob("thermal_zone*/temp"):
        try:
            v = int(p.read_text().strip()) / 1000.0
            if 0.0 < v < 120.0:
                temps.append(round(v, 1))
        except Exception:
            pass
    return max(temps) if temps else None


def _read_gpu():
    smi = shutil.which("nvidia-smi")
    if not smi:
        return {"present": False, "healthy": True}
    rc, out = _run_ro([
        smi, "--query-gpu=name,driver_version,temperature.gpu,utilization.gpu,memory.used,memory.total",
        "--format=csv,noheader,nounits",
    ])
    if rc != 0 or not out:
        return {"present": True, "healthy": False, "error": "nvidia_smi_failed"}
    parts = [x.strip() for x in out.splitlines()[0].split(",")]
    if len(parts) < 6:
        return {"present": True, "healthy": False, "error": "nvidia_smi_parse_error"}
    try:
        return {
            "present": True,
            "healthy": True,
            "name": parts[0],
            "driver_version": parts[1],
            "temp_c": float(parts[2]),
            "util_pct": float(parts[3]),
            "mem_used_mb": float(parts[4]),
            "mem_total_mb": float(parts[5]),
        }
    except ValueError:
        return {"present": True, "healthy": False, "error": "nvidia_smi_bad_values"}


def _read_failed_units():
    failed = []
    for scope, cmd in (
        ("user", ["systemctl", "--user", "--failed", "--no-legend", "--plain"]),
        ("system", ["systemctl", "--failed", "--no-legend", "--plain"]),
    ):
        rc, out = _run_ro(cmd)
        if rc == 0 and out:
            for line in out.splitlines():
                unit = line.split()[0] if line.split() else ""
                if unit:
                    failed.append(f"{scope}:{unit}")
    return failed[:20]


def _read_recent_errors():
    rc, out = _run_ro(["journalctl", "--user", "-p", "err", "--since", "1 hour ago", "-n", "5", "--no-pager", "-q"])
    if rc != 0 or not out:
        return []
    return [line[:180] for line in out.splitlines() if line.strip()][:5]


def _read_active_workloads(studio_db=DEFAULT_STUDIO_DB, coord_db=DEFAULT_HEALTH_DB):
    active = []
    if Path(studio_db).is_file():
        try:
            con = sqlite3.connect(f"file:{studio_db}?mode=ro", uri=True, timeout=5.0)
            rows = con.execute("SELECT task_id, project_id, state FROM dispatch17 WHERE state IN ('QUEUED','RUNNING')").fetchall()
            con.close()
            for r in rows:
                active.append(f"dispatch17:{r[1]}/{str(r[0])[:8]}({r[2]})")
        except Exception:
            pass
    if Path(coord_db).is_file():
        try:
            con = sqlite3.connect(f"file:{coord_db}?mode=ro", uri=True, timeout=5.0)
            if con.execute("SELECT 1 FROM sqlite_master WHERE name='shared_objectives'").fetchone():
                rows = con.execute("SELECT objective_id, owner FROM shared_objectives WHERE status='ACTIVE'").fetchall()
                for r in rows:
                    active.append(f"shared_obj:{r[0]}({r[1]})")
            con.close()
        except Exception:
            pass
    return active


def _read_remote_admin():
    """Service-level remote administration availability (NOT owner-confirmed login)."""
    rc_ssh, out_ssh = _run_ro(["systemctl", "is-active", "ssh"])
    rc_grd, out_grd = _run_ro(["systemctl", "is-active", "gnome-remote-desktop.service"])
    rc_ss, out_ss = _run_ro(["ss", "-tln"])
    listening_22 = bool(rc_ss == 0 and any(":22 " in ln or ":22\t" in ln or ln.endswith(":22") for ln in out_ss.splitlines()))
    listening_3389 = bool(rc_ss == 0 and any(":3389 " in ln or ":3389\t" in ln or ln.endswith(":3389") for ln in out_ss.splitlines()))
    return {
        "ssh_service": out_ssh or "unknown",
        "ssh_port_22": listening_22,
        "rdp_service": out_grd or "unknown",
        "rdp_port_3389": listening_3389,
        "service_available": (rc_ssh == 0 and listening_22 and rc_grd == 0 and listening_3389),
        "owner_confirmed_access": "not_checked_by_monitor",
    }


def _read_tls_metadata():
    """Check RDP TLS certificate/key existence & mode ONLY (never reads contents)."""
    out = {}
    for label, path in (
        ("rdp_tls_crt", Path("/etc/gnome-remote-desktop/rdp-tls.crt")),
        ("rdp_tls_key", Path("/etc/gnome-remote-desktop/rdp-tls.key")),
    ):
        try:
            st = path.stat()
            mode = oct(st.st_mode & 0o777)
            world_readable = bool(st.st_mode & 0o004)
            out[label] = {
                "exists": True,
                "size_bytes": st.st_size,
                "mode": mode,
                "world_readable": world_readable,
            }
        except OSError as exc:
            out[label] = {"exists": False, "error": type(exc).__name__}
    return out


def _read_auth_readiness():
    """Check GitHub CLI auth exit code ONLY (never reads or exposes tokens)."""
    gh = shutil.which("gh")
    if not gh:
        return {"gh_installed": False, "gh_authenticated": False, "gh_reboot_persistence": "not_installed"}
    rc, _ = _run_ro([gh, "auth", "status"], timeout=8)
    return {
        "gh_installed": True,
        "gh_authenticated": rc == 0,
        "gh_reboot_persistence": "expected_not_yet_verified_post_relogin" if rc == 0 else "auth_required",
    }


def collect_snapshot():
    uptime_s = 0.0
    try:
        uptime_s = float(Path("/proc/uptime").read_text().split()[0])
    except Exception:
        pass
    return {
        "ts": round(time.time(), 1),
        "uptime_days": round(uptime_s / 86400.0, 2),
        "load1": round(os.getloadavg()[0], 2) if hasattr(os, "getloadavg") else 0.0,
        "reboot": _read_reboot_required(),
        "security_updates": _read_security_updates(),
        "memory": _read_mem(),
        "disk_root": _read_disk("/"),
        "cpu_temp_c": _read_cpu_temp_c(),
        "gpu": _read_gpu(),
        "remote_admin": _read_remote_admin(),
        "tls_metadata": _read_tls_metadata(),
        "auth_readiness": _read_auth_readiness(),
        "failed_units": _read_failed_units(),
        "recent_user_errors": _read_recent_errors(),
        "active_workloads": _read_active_workloads(),
    }


def record_and_check_mem_trend(snapshot, db_path=DEFAULT_HEALTH_DB):
    """Persist snapshot in SQLite and detect sustained memory availability decline (3+ samples)."""
    p = Path(db_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p), timeout=10.0)
    try:
        con.execute(
            """CREATE TABLE IF NOT EXISTS host_health_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts REAL NOT NULL,
                mem_avail_mb INTEGER NOT NULL,
                disk_used_pct REAL NOT NULL,
                gpu_temp_c REAL,
                urgency TEXT NOT NULL
            )"""
        )
        rows = con.execute(
            "SELECT mem_avail_mb FROM host_health_snapshots ORDER BY id DESC LIMIT 4"
        ).fetchall()
        recent_avails = [int(r[0]) for r in reversed(rows)] + [int(snapshot.get("memory", {}).get("available_mb", 0))]
        declining = False
        if len(recent_avails) >= 4:
            # Sustained drop of > 2048 MB across 4 snapshots
            declining = (recent_avails[0] - recent_avails[-1]) >= 2048 and all(
                recent_avails[i] >= recent_avails[i + 1] for i in range(len(recent_avails) - 1)
            )
        return declining, con
    except Exception:
        con.close()
        return False, None


def assess_health(snapshot, *, mem_declining=False):
    """Evidence-based maintenance decision — NEVER recommends reboot from uptime alone."""
    reasons = []
    urgency = "ok"

    def _bump(level):
        nonlocal urgency
        order = {"ok": 0, "info": 1, "warning": 2, "critical": 3}
        if order[level] > order[urgency]:
            urgency = level

    rr = snapshot.get("reboot") or {}
    if rr.get("required"):
        pkgs = ", ".join(rr.get("packages") or [])[:120]
        reasons.append(f"Kernel/system reboot required ({pkgs or 'reboot-required flag present'}).")
        _bump("warning")

    gpu = snapshot.get("gpu") or {}
    if gpu.get("present") and not gpu.get("healthy"):
        reasons.append(f"NVIDIA driver health check failed ({gpu.get('error', 'unknown')}).")
        _bump("critical")
    elif gpu.get("temp_c") is not None and gpu["temp_c"] >= 85.0:
        reasons.append(f"GPU temperature critical ({gpu['temp_c']} C).")
        _bump("critical")
    elif gpu.get("temp_c") is not None and gpu["temp_c"] >= 78.0:
        reasons.append(f"GPU temperature elevated ({gpu['temp_c']} C).")
        _bump("warning")

    disk_pct = (snapshot.get("disk_root") or {}).get("used_pct", 0.0)
    if disk_pct >= 92.0:
        reasons.append(f"Root disk critically full ({disk_pct}%).")
        _bump("critical")
    elif disk_pct >= 85.0:
        reasons.append(f"Root disk usage high ({disk_pct}%).")
        _bump("warning")

    mem = snapshot.get("memory") or {}
    if mem.get("available_mb", 99999) < 1024:
        reasons.append(f"Low available RAM ({mem.get('available_mb')} MB).")
        _bump("critical")
    elif mem_declining:
        reasons.append(f"Sustained declining RAM trend (now {mem.get('available_mb')} MB available).")
        _bump("warning")

    cpu_t = snapshot.get("cpu_temp_c")
    if cpu_t is not None and cpu_t >= 90.0:
        reasons.append(f"CPU temperature critical ({cpu_t} C).")
        _bump("critical")

    failed = snapshot.get("failed_units") or []
    if failed:
        reasons.append(f"Failed systemd units: {', '.join(failed[:5])}.")
        _bump("warning" if any("duo" in u for u in failed) else "info")

    active = snapshot.get("active_workloads") or []
    recommendation = None
    if urgency in ("warning", "critical"):
        if rr.get("required") or (gpu.get("present") and not gpu.get("healthy")):
            window = "Wait until active tasks finish & checkpoint" if active else "Next owner-approved maintenance window (idle now)"
            recovery = "Verify duo-engine, duo-scheduler.timer, duo-luna.timer, duo-discord-companion, and duo-autodev-tick.timer return active after approval-gated reboot."
        else:
            window = "Monitor or inspect during next convenient window"
            recovery = "Inspect affected unit/disk/thermal source before taking action; no automatic reboot or package install performed."
        recommendation = {
            "urgency": urgency,
            "reasons": reasons,
            "affected_workloads": active,
            "recommended_window": window,
            "recovery_plan": recovery,
        }
    return {
        "urgency": urgency,
        "reasons": reasons,
        "needs_notification": urgency in ("warning", "critical"),
        "recommendation": recommendation,
        "fingerprint": hashlib.sha256(json.dumps({"u": urgency, "r": reasons}, sort_keys=True).encode("utf-8")).hexdigest()[:12],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    snap = collect_snapshot()
    mem_dec, con = record_and_check_mem_trend(snap)
    assessment = assess_health(snap, mem_declining=mem_dec)
    if con is not None:
        try:
            con.execute(
                "INSERT INTO host_health_snapshots (ts, mem_avail_mb, disk_used_pct, gpu_temp_c, urgency) VALUES (?, ?, ?, ?, ?)",
                (
                    snap["ts"],
                    int(snap["memory"].get("available_mb", 0)),
                    float(snap["disk_root"].get("used_pct", 0.0)),
                    snap["gpu"].get("temp_c"),
                    assessment["urgency"],
                ),
            )
            con.commit()
        finally:
            con.close()
    print(json.dumps({"snapshot": snap, "assessment": assessment}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
