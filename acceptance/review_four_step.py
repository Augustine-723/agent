"""Recheck existing blank-four-step-v1 deliverables, without model calls.

Separate reliability profile, not a replacement for the original acceptance.
Candidate code always runs in the existing no-network Docker executor.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys

from four_step_probe import INVALID, TRIALS, SLOTS, ROWS
from live_benchmark import execution11, research117

PROFILE = "four-step-reliability-v1"


def read_json(path, limit=2_000_000):
    if any(parent.is_symlink() for parent in path.parents) or path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f"missing or invalid evidence: {path.name}")
    return json.loads(path.read_bytes())


def same(a, b):
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def source(run):
    report = read_json(run / "report.json")
    candidate = run / "independent" / "restart-workspace" / "run.py"
    if (not isinstance(report, dict) or report.get("benchmark") != "blank-four-step-v1" or report.get("status") != "PASS"
            or any(parent.is_symlink() for parent in candidate.parents)
            or candidate.is_symlink() or not candidate.is_file()
            or candidate.stat().st_size > 1_000_000
            or research117.path_hash(candidate) != report.get("candidate_sha256")):
        raise ValueError("requires a passed benchmark and its exact candidate SHA256")
    return report, candidate


def grade(work):
    exits = read_json(work / "exits.json")
    if not isinstance(exits, dict):
        raise ValueError("invalid process exits")
    checks = []
    for name, rows in INVALID.items():
        folder = work / name
        codes = exits.get(name)
        unchanged = same(read_json(folder / "input.json"), rows)
        rejected = (isinstance(codes, list) and len(codes) == 1
                    and type(codes[0]) is int and 1 <= codes[0] <= 124
                    and not (folder / "out/state.json").exists()
                    and not (folder / "out/report.json").exists())
        checks.append(dict(case=name, kind="invalid_input", passed=unchanged and rejected, exits=codes))
    for i in range(TRIALS):
        name = f"parallel-{i}"
        folder = work / name
        codes = exits.get(name)
        try:
            state = read_json(folder / "out/state.json")
        except (ValueError, OSError):
            state = {}
        if not isinstance(state, dict):
            state = {}
        slots = state.get("slots")
        snapshots = state.get("snapshots")
        expected = {f"s{j}" for j in range(SLOTS)}
        valid_slots = (isinstance(slots, list) and all(isinstance(s, str) for s in slots))
        saved = len(set(slots) & expected) if valid_slots else 0
        state_ok = (valid_slots and len(slots) == SLOTS and set(slots) == expected
                    and isinstance(snapshots, dict) and set(snapshots) == expected
                    and all(same(snapshots[s], ROWS) for s in expected)
                    and state.get("notices") == slots[:1] and set(state) == {"slots", "snapshots", "notices"})
        exits_ok = (isinstance(codes, list) and len(codes) == SLOTS
                    and all(type(code) is int and code == 0 for code in codes))
        checks.append(dict(case=name, kind="parallel", passed=bool(state_ok and exits_ok
                           and same(read_json(folder / "input.json"), ROWS)),
                           saved=saved, expected=SLOTS, exits=codes))
    return checks


def review(run, output):
    output.mkdir()
    result = dict(profile=PROFILE, status="BLOCKED", model_calls=0, source=str(run))
    try:
        report, candidate = source(run)
        result.update(provider=report["provider"], model=report["model"],
                      candidate_sha256=report["candidate_sha256"], original_status=report["status"])
        work = output / "workspace"
        work.mkdir()
        shutil.copyfile(candidate, work / "run.py")
        shutil.copyfile(Path(__file__).with_name("four_step_probe.py"), work / "probe.py")
        probe_hash = research117.path_hash(work / "probe.py")
        cfg = dict(backend="docker", trusted=False, gpu="cpu", image="python:3.12-slim", timeout=180)
        env = execution11.choose({}, None, cfg, dict(family="python", prefix="", requirements=[], modules=[]),
                                 work, generated=True)
        process = {}
        executed = execution11.run(env, cfg, work, "", "probe.py", [], output / "probe.log",
                                   lambda *_: None, lambda: False, spawned=process.update)
        result.update(process=process, exit=executed["exit"], elapsed_s=executed["elapsed_s"])
        if executed["exit"] != 0:
            result["note"] = "probe did not finish; inspect actual execution log"
        elif (research117.path_hash(work / "run.py") != report["candidate_sha256"]
              or research117.path_hash(work / "probe.py") != probe_hash):
            result["note"] = "candidate or probe bytes changed"
        else:
            checks = grade(work)
            result.update(checks=checks, status="PASS" if all(c["passed"] for c in checks) else "FAIL",
                          saved_slots=sum(c.get("saved", 0) for c in checks),
                          expected_slots=TRIALS*SLOTS)
    except (OSError, ValueError, KeyError, TypeError, execution11.Blocked) as exc:
        result["note"] = str(exc)[:500]
    research117.atomic(output / "report.json", result)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", type=Path, action="append", required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    args.output.mkdir(parents=True)
    results = [review(run.resolve(), args.output / f"candidate-{i}") for i, run in enumerate(args.run)]
    summary = dict(profile=PROFILE, model_calls=0, candidates=results)
    research117.atomic(args.output / "comparison.json", summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if all(r["status"] == "PASS" for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
