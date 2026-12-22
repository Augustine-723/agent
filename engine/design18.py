"""Small, explicit designs and deterministic paired-factor analysis."""
from itertools import combinations, product
import math
import statistics


def matrix(method, control, factors):
    """Generate named cells with explicit factor settings and a reproducible reference."""
    if not isinstance(control, dict) or not isinstance(factors, dict) or not 1 <= len(factors) <= 5:
        raise ValueError("factor designs require one to five declared factors")
    if any(key not in control or factors[key] == control[key] for key in factors):
        raise ValueError("each factor requires different control and treatment values")
    columns = sorted(factors)
    if method == "single_factor":
        if len(columns) != 1:
            raise ValueError("single-factor designs require exactly one factor")
        subsets = [(), tuple(columns)]
    elif method == "multi_factor":
        if len(columns) < 2:
            raise ValueError("screening requires at least two factors")
        subsets = [tuple(name for name, include in zip(columns, bits) if include)
                   for bits in product((0, 1), repeat=len(columns))]
    elif method == "ablation":
        subsets = [tuple(columns)] + [cell for cell in combinations(columns, len(columns) - 1)]
    else:
        raise ValueError("unsupported experimental design")
    return [{"id": "+".join(cell) or "control", "active": cell,
             "settings": control | {name: factors[name] for name in cell}} for cell in subsets]


def paired_effects(cells, scores):
    """Calculate effects on matched observations, retaining seed-aligned contrasts."""
    observations = {cell["id"]: scores[cell["id"]] for cell in cells}
    seed_set = set(next(iter(observations.values()), {}))
    if not seed_set or any(set(row) != seed_set for row in observations.values()):
        raise ValueError("every design cell requires identical seed pairs")
    if any(not math.isfinite(value) for row in observations.values() for value in row.values()):
        raise ValueError("paired observations must be finite")
    names = sorted({name for cell in cells for name in cell["active"]})
    contrasts = {}
    for name in names:
        on = [cell["id"] for cell in cells if name in cell["active"]]
        off = [cell["id"] for cell in cells if name not in cell["active"]]
        if not off or not on:
            raise ValueError("factor contrast requires treatment and reference")
        complete = next((cell["id"] for cell in cells if set(cell["active"]) == set(names)), None)
        if len(cells) == len(names) + 1 and complete and len(names) > 1:
            on = [complete]
        delta = {seed: statistics.mean(observations[key][seed] for key in on)
                 - statistics.mean(observations[key][seed] for key in off) for seed in sorted(seed_set)}
        contrasts[name] = {"paired_delta": delta, "mean_delta": statistics.mean(delta.values())}
    return contrasts
