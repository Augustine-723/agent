"""Deterministic ML experiment preflight for evidence-backed designs."""


def validate(design, resources):
    for key in ("hypothesis", "baseline", "dataset_split", "metric", "promotion_gate"):
        value = design.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"experiment preflight requires {key}")
    seeds = design.get("seeds")
    if not isinstance(seeds, list) or not seeds or any(type(seed) is not int for seed in seeds) or len(set(seeds)) != len(seeds):
        raise ValueError("experiment preflight requires distinct integer seeds")
    if design.get("complexity", 1) not in (1, 2, 3, 4, 5):
        raise ValueError("unsupported experiment complexity")
    if design.get("complexity", 1) > 1 and not design.get("supporting_evidence"):
        raise ValueError("additional complexity requires supporting evidence")
    if type(design.get("budget_seconds")) is not int or design["budget_seconds"] < 1:
        raise ValueError("experiment preflight requires a finite positive time budget")
    if not any(resources.values()):
        raise ValueError("experiment preflight requires a resource reservation")
    return {"design": design, "resources": resources}
