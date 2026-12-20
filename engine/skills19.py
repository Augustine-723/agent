"""Built-in skill registration and deterministic research proposal ranking."""
import json
import math


def catalogue():
    return {
        "structured-analysis": {"entry": "dispatch17", "effects": ("structured_result",)},
        "paired-research": {"entry": "peer181", "effects": ("review", "approved_cpu_trial")},
    }


def rankings(db, project):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='peer181_completion'").fetchone():
        return []
    expected = {(24, 85), (24, 103), (42, 85), (42, 103)}
    candidates = []
    rows = db.execute(
        """SELECT c.body,t.context FROM peer181_completion c JOIN dispatch17 t
           ON t.project_id=c.project AND t.task_id=c.task
           WHERE c.project=? AND c.iteration>0 AND json_extract(t.context,'$.runtime19.skill')='paired-research'
           ORDER BY c.iteration""", (project,))
    for receipt, context in rows:
        receipt = json.loads(receipt)
        metrics = receipt.get("metrics", {})
        paired = metrics.get("paired", ())
        measures = {(item["train_seed"], item["validation_seed"]): item["mse"] for item in paired}
        if (receipt["status"] != "SUCCEEDED" or not receipt["artifact_paths"] or len(paired) != len(expected)
                or set(measures) != expected or any(type(value) not in (int, float) or not math.isfinite(value)
                                                    or value < 0 for value in measures.values())):
            continue
        score = math.fsum(measures.values()) / len(expected)
        if not math.isclose(score, metrics.get("mean_mse", math.inf), rel_tol=1e-9):
            continue
        candidates.append({"task": receipt["task_id"], "iteration": receipt["iteration_id"],
                           "agent": receipt["agent_id"], "plan": json.loads(context)["plan"],
                           "git_commit": receipt["git_commit"], "mean_mse": score,
                           "paired_count": len(expected)})
    return sorted(candidates, key=lambda candidate: (candidate["mean_mse"], candidate["iteration"]))
