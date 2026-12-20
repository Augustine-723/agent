"""Trusted CPU experiment envelope. Candidate code runs only inside an offline container."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import random
import re
import subprocess

import execution11

IMAGE = "python:3.12-slim"
TRAIN_SEEDS = (24, 42)
VALIDATION_SEEDS = (85, 103)
CODE = """import json, math, sys
from candidate import fit
spec = json.load(sys.stdin)
weights = [fit(item["x"], item["y"], item["seed"], spec["steps"]) for item in spec["datasets"]]
sample = spec["datasets"][0]
assert list(fit(sample["x"], sample["y"], sample["seed"], spec["steps"])) == list(weights[0])
assert all(isinstance(w, (tuple, list)) and len(w) == 3 for w in weights)
assert all(type(x) in (float, int) and math.isfinite(x) and abs(x) < 1e6 for w in weights for x in w)
print(json.dumps(weights, allow_nan=False))
"""


def dataset(seed, count):
    rng = random.Random(seed)
    xs = [[rng.uniform(-1, 1), rng.uniform(-1, 1)] for _ in range(count)]
    ys = [2 * x - 3 * y + 0.7 + rng.gauss(0, 0.05) for x, y in xs]
    return {"x": xs, "y": ys, "seed": seed}


def evaluate(weights):
    if (not isinstance(weights, list) or len(weights) != len(TRAIN_SEEDS)
            or any(not isinstance(row, list) or len(row) != 3 for row in weights)
            or any(type(x) not in (int, float) or not math.isfinite(x) or abs(x) >= 1e6
                   for row in weights for x in row)):
        raise ValueError("invalid checkpoint")
    paired = []
    for train_seed, weights_row in zip(TRAIN_SEEDS, weights):
        a, b, bias = weights_row
        for seed in VALIDATION_SEEDS:
            data = dataset(seed, 96)
            losses = [(a * x + b * y + bias - target) ** 2
                      for (x, y), target in zip(data["x"], data["y"])]
            paired.append({"train_seed": train_seed, "validation_seed": seed,
                           "mse": math.fsum(losses) / len(losses)})
    return {"mean_mse": math.fsum(row["mse"] for row in paired) / len(paired), "paired": paired}


def git(worktree, *args):
    env = {"PATH": "/usr/bin:/bin", "HOME": str(worktree), "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "DuoAI Sandbox", "GIT_AUTHOR_EMAIL": "sandbox@localhost",
           "GIT_COMMITTER_NAME": "DuoAI Sandbox", "GIT_COMMITTER_EMAIL": "sandbox@localhost"}
    return subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=worktree,
                          env=env, check=True, capture_output=True, text=True, timeout=15).stdout.strip()


def atomic_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, allow_nan=False), encoding="utf-8")
    temporary.replace(path)


def runtime_image():
    image = subprocess.check_output(["docker", "image", "inspect", "--format", "{{.Id}}", IMAGE],
                                    text=True, timeout=10).strip()
    if not re.fullmatch("sha256:[a-f0-9]{64}", image):
        raise ValueError("invalid runtime image identity")
    return image


def run(job_dir):
    job = json.loads((job_dir / "job.json").read_text())
    candidate = job_dir / "worktree" / "candidate.py"
    expected = job["source_sha256"]
    if hashlib.sha256(candidate.read_bytes()).hexdigest() != expected:
        raise ValueError("candidate does not match staged Git version")
    if git(candidate.parent, "rev-parse", "HEAD") != job["commit"] or git(candidate.parent, "status", "--porcelain"):
        raise ValueError("candidate worktree changed after staging")
    image = job.get("runtime") or runtime_image()
    name = "duo18-" + job["task"]
    command = execution11.docker_base(name, False, image=image, small=True)
    # Mount only the immutable candidate. The worktree metadata and validation data stay on the controller.
    command[-1:-1] = ["-i", "--mount", f"type=bind,source={candidate},target=/candidate.py,readonly",
                       "--workdir", "/"]
    command += ["python", "-B", "-c", CODE]
    spec = {"datasets": [dataset(seed, 64) for seed in TRAIN_SEEDS], "steps": job["steps"]}
    try:
        result = subprocess.run(command, input=json.dumps(spec), text=True, capture_output=True,
                                timeout=job["timeout"], check=False)
    except subprocess.TimeoutExpired:
        execution11.remove_container(name)
        raise ValueError("training timeout") from None
    if result.returncode:
        raise ValueError("candidate contract or training failed (exit %s)" % result.returncode)
    weights = json.loads(result.stdout)
    metrics = evaluate(weights)
    return {"commit": job["commit"], "runtime": image, "checkpoint": weights, "metrics": metrics,
            "training_seeds": TRAIN_SEEDS, "validation_seeds": VALIDATION_SEEDS}


def worker(job_dir):
    # Retain the exclusive marker across worker crashes. Recovery collects the receipt rather than replaying.
    try:
        (job_dir / "started").touch(exist_ok=False)
    except FileExistsError:
        return
    try:
        receipt = {"result": run(job_dir)}
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        receipt = {"failure": str(error)[:250]}
    atomic_json(job_dir / "receipt.json", receipt)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job_dir", type=Path)
    worker(parser.parse_args().job_dir.resolve(strict=True))
