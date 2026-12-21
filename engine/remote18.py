"""Explicit opt-in SSH transport for the offline v18 sandbox trial.

DEPRECATED (Orca-first Phase 1): superseded by unified dual_worker15.py / dual_host15.py.
Retained temporarily for backward compatibility with existing v18 tests.
"""
import json
import re
import shlex
import subprocess

import execution11
import training18

REMOTE = r"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

def run(args, **kwargs):
    return subprocess.run(args, text=True, capture_output=True, timeout=8, **kwargs)

def inventory():
    mem = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
    ps = run(["ps", "-eo", "pid=,ppid=,args="])
    processes = {}
    for line in ps.stdout.splitlines():
        fields = line.strip().split(maxsplit=2)
        if len(fields) == 3 and fields[0].isdigit() and fields[1].isdigit():
            processes[int(fields[0])] = (int(fields[1]), fields[2])
    own = set()
    pid = os.getpid()
    while pid in processes and pid not in own:
        own.add(pid)
        pid = processes[pid][0]
    active = ps.returncode != 0 or any(
        re.search(r"final_cc|r2d2|r2d3|e69|train[^ ]*\.py", args, re.I)
        for pid, (_, args) in processes.items() if pid not in own)
    smi = shutil.which("nvidia-smi") or "/usr/lib/wsl/lib/nvidia-smi"
    gpus = {}
    if Path(smi).is_file():
        cards = run([smi, "--query-gpu=uuid,memory.free,utilization.gpu", "--format=csv,noheader,nounits"])
        active_apps = run([smi, "--query-compute-apps=gpu_uuid", "--format=csv,noheader"])
        if cards.returncode == active_apps.returncode == 0:
            for line in cards.stdout.splitlines():
                cols = [col.strip() for col in line.split(",")]
                if len(cols) == 3 and cols[1].isdigit() and cols[2].isdigit():
                    gpus[cols[0]] = {"vram_mib": int(cols[1]), "external_busy": (
                        cols[0] in active_apps.stdout.split() or int(cols[2]) != 0)}
    return {"external_training": active, "boot": Path("/proc/sys/kernel/random/boot_id").read_text().strip(), "cpu": max(0, len(os.sched_getaffinity(0)) - int(os.getloadavg()[0] + 1)),
            "ram_mib": int(mem["MemAvailable"].split()[0]) // 1024,
            "disk_mib": shutil.disk_usage(Path.home()).free // 1048576, "gpus": gpus}

def worker(root):
    job = json.loads((root / "job.json").read_text())
    receipt = root / "receipt.json"
    if receipt.exists():
        return
    if hashlib.sha256((root / "candidate.py").read_bytes()).hexdigest() != job["digest"]:
        raise ValueError("candidate digest mismatch")
    command = job["docker_prefix"]
    name = "duo18-" + root.name
    command += ["--name", name, "-i", "--mount",
                f"type=bind,source={root / 'candidate.py'},target=/candidate.py,readonly",
                "--workdir", "/", job["runtime"], "python", "-B", "-c", job["code"]]
    try:
        completed = subprocess.run(command, input=json.dumps(job["training"]), text=True,
                                   capture_output=True, timeout=job["timeout"], check=True)
        result = {"weights": json.loads(completed.stdout), "runtime": job["runtime"], "commit": job["commit"]}
    except (OSError, ValueError, subprocess.SubprocessError):
        run(["docker", "rm", "-f", name])
        result = {"failure": "remote candidate contract, resource or training failure"}
    temporary = receipt.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, allow_nan=False))
    temporary.replace(receipt)

def message(request):
    action = request["action"]
    if action == "probe":
        return inventory()
    uid = request["task"]
    if not re.fullmatch(r"[a-f0-9]{32}", uid):
        raise ValueError("invalid task")
    base = Path.home() / ".duo18-worker"
    root = base / uid
    if action == "receipt":
        path = root / "receipt.json"
        return json.loads(path.read_text()) if path.is_file() else {}
    if action != "submit":
        raise ValueError("invalid remote action")
    if root.exists():
        job = json.loads((root / "job.json").read_text())
        if job["commit"] != request["job"]["commit"] or job["digest"] != request["job"]["digest"]:
            raise ValueError("duplicate task with different identity")
        return {"accepted": True, "replay": True}
    snapshot = inventory()
    if snapshot["external_training"] or any(snapshot[key] < request["requirements"][key]
                                            for key in ("cpu", "ram_mib", "disk_mib")):
        return {"accepted": False, "reason": "remote resources are in use"}
    job = request["job"]
    checked = run(["docker", "image", "inspect", "--format", "{{.Id}}", job["runtime"]])
    if checked.returncode or checked.stdout.strip() != job["runtime"]:
        return {"accepted": False, "reason": "approved image digest unavailable on remote host"}
    if hashlib.sha256(request["source"].encode()).hexdigest() != job["digest"]:
        raise ValueError("candidate digest mismatch")
    base.mkdir(mode=0o700, exist_ok=True)
    root.mkdir(mode=0o700)
    (root / "job.json").write_text(json.dumps(job))
    (root / "candidate.py").write_text(request["source"])
    (root / "worker.py").write_text(request["worker"])
    status = run(["tmux", "new-session", "-d", "-s", "duo18-" + uid, sys.executable,
                  str(root / "worker.py"), "--worker", str(root)])
    return {"accepted": status.returncode == 0, "reason": "tmux launch attempted"}

if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        worker(Path(sys.argv[2]))
    else:
        print(json.dumps(message(json.load(sys.stdin))))
"""


def request(alias, payload):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", alias):
        raise ValueError("SSH target must be an explicitly configured alias")
    command = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
               "-o", "StrictHostKeyChecking=yes", "-o", "ServerAliveInterval=5",
               "-o", "ServerAliveCountMax=1", alias, "python3 -c " + shlex.quote(REMOTE)]
    try:
        output = subprocess.run(command, input=json.dumps(payload), text=True, check=True,
                                capture_output=True, timeout=20)
        return json.loads(output.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ValueError("SSH transport unavailable or remote request rejected") from None


def submit(alias, job_dir, resources):
    job = json.loads((job_dir / "job.json").read_text())
    image = job.get("runtime") or training.runtime_image()
    prefix = execution11.docker_base("ignored", False, image=image, small=True)
    index = prefix.index("--name")
    del prefix[index:index + 2]
    request_body = {"commit": job["commit"], "digest": job["source_sha256"],
                    "runtime": image, "docker_prefix": prefix[:-1], "timeout": job["timeout"],
                    "code": training.CODE, "training": {"steps": job["steps"], "datasets": [
                        training.dataset(seed, 64) for seed in training.TRAIN_SEEDS]}}
    return request(alias, {"action": "submit", "task": job["task"], "job": request_body,
                           "requirements": resources, "worker": REMOTE,
                           "source": (job_dir / "worktree" / "candidate.py").read_text()})


def collect(alias, job_dir, task):
    payload = request(alias, {"action": "receipt", "task": task})
    if not payload:
        return False
    job = json.loads((job_dir / "job.json").read_text())
    if "weights" not in payload:
        receipt = {"failure": payload.get("failure", "remote worker failed")}
    else:
        if payload.get("commit") != job["commit"] or payload.get("runtime") != (job.get("runtime") or training.runtime_image()):
            raise ValueError("remote result does not match the pinned revision and runtime")
        weights = payload["weights"]
        receipt = {"result": {"metrics": training.evaluate(weights), "checkpoint": weights, "commit": job["commit"],
                              "runtime": payload["runtime"], "training_seeds": training.TRAIN_SEEDS,
                              "validation_seeds": training.VALIDATION_SEEDS, "transport": "ssh"}}
    training.atomic_json(job_dir / "receipt.json", receipt)
    return True
