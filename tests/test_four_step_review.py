import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "acceptance"))
import review_four_step as review
from four_step_probe import INVALID, ROWS, SLOTS, TRIALS


class ReviewTest(unittest.TestCase):
    def test_exact_source_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            candidate = root / "independent/restart-workspace/run.py"
            candidate.parent.mkdir(parents=True)
            candidate.write_text("print('fixture')")
            (root / "report.json").write_text(json.dumps(dict(
                benchmark="blank-four-step-v1", status="PASS",
                candidate_sha256=review.research117.path_hash(candidate))))
            self.assertEqual(review.source(root)[1], candidate)
            candidate.write_text("print('changed')")
            with self.assertRaises(ValueError):
                review.source(root)

    def test_grade_requires_all_slots_and_correct_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exits = {}
            for name, rows in INVALID.items():
                folder = root / name
                folder.mkdir()
                (folder / "input.json").write_text(json.dumps(rows))
                exits[name] = [1]
            for i in range(TRIALS):
                name = f"parallel-{i}"
                folder = root / name
                (folder / "out").mkdir(parents=True)
                (folder / "input.json").write_text(json.dumps(ROWS))
                slots = [f"s{j}" for j in range(SLOTS)]
                state = dict(slots=slots, snapshots={s: ROWS for s in slots}, notices=slots[:1])
                (folder / "out/state.json").write_text(json.dumps(state))
                exits[name] = [0]*SLOTS
            (root / "exits.json").write_text(json.dumps(exits))
            self.assertTrue(all(c["passed"] for c in review.grade(root)))
            exits["bool"] = [0]
            exits["parallel-0"][0] = False
            (root / "exits.json").write_text(json.dumps(exits))
            results = {r["case"]: r for r in review.grade(root)}
            self.assertFalse(results["bool"]["passed"])
            self.assertFalse(results["parallel-0"]["passed"])
            self.assertEqual(results["parallel-0"]["saved"], SLOTS)

    def test_real_subprocess_probe_without_docker_for_trusted_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            candidate = root / "independent/restart-workspace/run.py"
            candidate.parent.mkdir(parents=True)
            candidate.write_text("import sys\nsys.exit(1)\n")
            (root / "report.json").write_text(json.dumps(dict(
                benchmark="blank-four-step-v1", status="PASS", model="test", provider="fixture",
                candidate_sha256=review.research117.path_hash(candidate))))
            out = root / "review"
            env = dict(backend="native", python=sys.executable, gpu=False)
            with patch.object(review.execution11, "choose", return_value=env):
                result = review.review(root, out)
            self.assertEqual(result["status"], "FAIL")
            self.assertEqual(result["model_calls"], 0)
            self.assertEqual(result["saved_slots"], 0)
            self.assertEqual(len(result["checks"]), len(INVALID)+TRIALS)
            self.assertEqual(review.source(root)[0]["status"], "PASS")
