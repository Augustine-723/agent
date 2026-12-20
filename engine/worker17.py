"""Local, read-only resource sampling for a trusted worker heartbeat."""
import hashlib
import math
import os
from pathlib import Path
import shutil
import subprocess


def _nvidia(arguments):
    smi = shutil.which("nvidia-smi") or "/usr/lib/wsl/lib/nvidia-smi"
    try:
        return subprocess.check_output([smi, *arguments, "--format=csv,noheader,nounits"],
                                       text=True, timeout=5, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None


def sample(scratch_path):
    scratch = Path(scratch_path).resolve(strict=True)
    cpu = len(os.sched_getaffinity(0))
    memory = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
    resources = {
        "cpu": max(0, cpu - math.ceil(os.getloadavg()[0])),
        "ram_mib": int(memory["MemAvailable"].split()[0]) // 1024,
        "disk_mib": shutil.disk_usage(scratch).free // (1024 * 1024),
        "gpus": {},
    }
    devices = _nvidia(["--query-gpu=uuid,memory.free,utilization.gpu"])
    processes = _nvidia(["--query-compute-apps=gpu_uuid"])
    if devices is None or processes is None:
        return resources
    occupied = set(processes.split())
    for line in devices.splitlines():
        fields = [field.strip() for field in line.split(",")]
        if len(fields) == 3 and fields[1].isdigit() and fields[2].isdigit():
            gpu, free, utilization = fields
            resources["gpus"][gpu] = {"vram_mib": int(free),
                                      "external_busy": gpu in occupied or int(utilization) != 0}
    return resources


def checkpoint(scratch_path, relative_path, *, expected_sha256=None):
    root = Path(scratch_path).resolve(strict=True)
    path = (root / relative_path).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("checkpoint must be a regular file inside the worker scratch root")
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        after = os.fstat(stream.fileno())
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("checkpoint changed while verifying it")
    if expected_sha256 is not None and digest != expected_sha256:
        raise ValueError("checkpoint checksum mismatch")
    return {"path": path.relative_to(root).as_posix(), "sha256": digest, "bytes": after.st_size}
