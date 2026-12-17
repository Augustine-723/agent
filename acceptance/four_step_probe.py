"""Run only inside the existing isolated executor; no model or network calls."""
import json
from pathlib import Path
import subprocess
import sys

INVALID = {
    "duplicate_id": [{"id": "a", "value": 1}, {"id": "a", "value": 2}],
    "float": [{"id": "a", "value": 1.9}],
    "bool": [{"id": "a", "value": True}],
    "extra_key": [{"id": "a", "value": 2, "extra": 0}],
}
TRIALS = 3
SLOTS = 12
ROWS = sorted([{"id": str(i), "value": i} for i in range(400)], key=lambda row: row["id"])


def main():
    root = Path.cwd()
    candidate = root / "run.py"
    cases = [(name, rows, ["s"]) for name, rows in INVALID.items()]
    cases += [(f"parallel-{i}", ROWS, [f"s{j}" for j in range(SLOTS)]) for i in range(TRIALS)]
    results = {}
    for name, rows, slots in cases:
        folder = root / name
        folder.mkdir()
        (folder / "input.json").write_text(json.dumps(rows), encoding="utf-8")
        children = []
        try:
            for slot in slots:
                children.append(subprocess.Popen(
                    [sys.executable, "-B", str(candidate), "input.json", slot, "3"],
                    cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            results[name] = [child.wait(timeout=15) for child in children]
        finally:
            for child in children:
                if child.poll() is None:
                    child.kill()
                    child.wait()
        (root / "exits.json").write_text(json.dumps(results), encoding="utf-8")


if __name__ == "__main__":
    main()
