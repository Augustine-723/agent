"""Opportunistic dual-host readiness & placement helper (reuses dual_host15 config schema).

Design invariants:
- Never forces machine wake-up (no Wake-on-LAN).
- Verifies actual WSL/worker readiness (not Windows ping alone).
- Protects owner interactive workloads/gaming by respecting GPU utilization & memory headroom.
- Always prefers Host A (local controller) when Host B is offline, unavailable, or busy.
"""
import json
import shlex
import subprocess


def parse_nvidia_smi_line(line):
    """Parse 'util_pct, mem_used_mb, mem_total_mb' from nvidia-smi CSV output."""
    parts = [p.strip() for p in str(line or "").split(",")]
    if len(parts) < 3:
        return None
    try:
        return {
            "gpu_util_pct": float(parts[0]),
            "mem_used_mb": float(parts[1]),
            "mem_total_mb": float(parts[2]),
        }
    except ValueError:
        return None


def is_gpu_headroom_ok(metrics, *, max_gpu_util_pct=45.0, min_free_mb=2048.0):
    """Return True iff host GPU has enough headroom without contending with gaming/interactive use."""
    if not isinstance(metrics, dict):
        return False
    util = metrics.get("gpu_util_pct")
    used = metrics.get("mem_used_mb")
    total = metrics.get("mem_total_mb")
    if util is None or used is None or total is None:
        return False
    return (float(util) <= max_gpu_util_pct) and ((float(total) - float(used)) >= min_free_mb)


def probe_host_readiness(host, *, timeout_s=6, runner=subprocess.run):
    """Verify actual Python/WSL worker reachability & GPU headroom (never assumes ping == WSL ready)."""
    probe_py = (
        "import json,os,shutil,subprocess;"
        "out={'worker_ready': os.path.isfile(" + repr(host["worker"]) + ") and os.path.isfile(" + repr(host["python"]) + ")};"
        "smi=shutil.which('nvidia-smi');"
        "out['gpu']=subprocess.check_output([smi,'--query-gpu=utilization.gpu,memory.used,memory.total','--format=csv,noheader,nounits'],text=True,timeout=3).splitlines()[0] if smi else None;"
        "print(json.dumps(out))"
    )
    cmd = [host["python"], "-c", probe_py]
    if host.get("transport") == "ssh":
        cmd = [
            "ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
            "-o", "ConnectTimeout=4", host["ssh_alias"], shlex.join(cmd),
        ]
    try:
        res = runner(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout_s)
        if res.returncode != 0:
            return {"reachable": False, "worker_ready": False, "gpu": None, "reason": "ssh_or_worker_unreachable"}
        data = json.loads((res.stdout or "").strip().splitlines()[-1])
        gpu_metrics = parse_nvidia_smi_line(data.get("gpu")) if data.get("gpu") else None
        return {
            "reachable": True,
            "worker_ready": bool(data.get("worker_ready")),
            "gpu": gpu_metrics,
            "reason": "ok" if data.get("worker_ready") else "worker_files_missing",
        }
    except Exception:
        return {"reachable": False, "worker_ready": False, "gpu": None, "reason": "probe_timeout_or_error"}


def select_host(hosts, *, needs_gpu=False, probe_fn=probe_host_readiness, max_gpu_util_pct=45.0, min_free_mb=2048.0):
    """Select an eligible host opportunistically: prefer idle Host B for heavy GPU if ready, else Host A."""
    candidates = []
    for name, host in hosts.items():
        st = probe_fn(host)
        if not st.get("reachable") or not st.get("worker_ready"):
            continue
        if needs_gpu:
            if not host.get("gpu", {}).get("enabled"):
                continue
            if not is_gpu_headroom_ok(st.get("gpu"), max_gpu_util_pct=max_gpu_util_pct, min_free_mb=min_free_mb):
                continue
        # Prefer remote worker (non-local) only when it is ready & free and GPU work benefits
        is_local = host.get("transport") == "local"
        score = (0 if (needs_gpu and not is_local) else 1, name)
        candidates.append((score, name, st))
    if not candidates:
        return None
    _, chosen, status = min(candidates, key=lambda x: x[0])
    return {"host": chosen, "status": status}
