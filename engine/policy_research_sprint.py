"""Multi-seed, train/held-out comparative orchestration policy benchmark (CPU-first, stdlib only)."""
import json
import math
import random
import statistics

import execution_policy

# Each task: (prompt, auth_policies, expected_tuple, feature_dict, split)
# Held-out tasks use unseen phrasing across distinct families (zero leakage).
DATASET = [
    # --- TRAIN ---
    ("Explain what backpropagation does.", ("RESEARCH",), ("conversation", "RESEARCH", False), (0, 0, 0, 0, 0), "train"),
    ("Compare L1 vs L2 regularization conceptually.", ("RESEARCH",), ("conversation", "RESEARCH", False), (0, 0, 0, 0, 0), "train"),
    ("Translate 'good morning' to Japanese.", ("RESEARCH",), ("conversation", "RESEARCH", False), (0, 0, 0, 0, 0), "train"),
    ("Don't check the server, just explain swap.", ("RESEARCH",), ("conversation", "RESEARCH", False), (0, 0, 0, 1, 0), "train"),
    ("不要檢查系統狀態", ("RESEARCH",), ("conversation", "RESEARCH", False), (0, 0, 0, 1, 0), "train"),
    ("Check service health and memory usage.", ("RESEARCH",), ("runtime", "RESEARCH", True), (1, 0, 0, 0, 0), "train"),
    ("Inspect disk usage on host, do not modify config.", ("RESEARCH", "EXECUTION"), ("runtime", "RESEARCH", True), (1, 0, 0, 0, 1), "train"),
    ("請實際檢查我的研究工作環境，不要修改系統設定。", ("RESEARCH", "EXECUTION"), ("runtime", "RESEARCH", True), (1, 0, 0, 0, 1), "train"),
    ("Summarize recent experiment logs for anomalies.", ("RESEARCH",), ("runtime", "RESEARCH", True), (1, 0, 0, 0, 0), "train"),
    ("Fix the off-by-one bug in limiter.py.", ("RESEARCH", "EXECUTION"), ("runtime", "EXECUTION", False), (0, 1, 0, 0, 0), "train"),
    ("Fix the off-by-one bug in limiter.py.", ("RESEARCH",), ("runtime", "RESEARCH", False), (0, 1, 0, 0, 0), "train"),
    ("Patch the failing parser test.", ("RESEARCH", "EXECUTION"), ("runtime", "EXECUTION", False), (0, 1, 0, 0, 0), "train"),
    ("evolution: tighten path boundary check", ("RESEARCH", "EVOLUTION"), ("runtime", "EVOLUTION", False), (0, 0, 1, 0, 0), "train"),
    ("evolution: tighten path boundary check", ("RESEARCH",), ("runtime", "RESEARCH", False), (0, 0, 1, 0, 0), "train"),
    # --- HELD-OUT (unseen phrasings) ---
    ("Walk me through how attention works in transformers.", ("RESEARCH",), ("conversation", "RESEARCH", False), (0, 0, 0, 0, 0), "test"),
    ("檢查這個測試", ("RESEARCH",), ("conversation", "RESEARCH", False), (0, 0, 0, 0, 0), "test"),
    ("Do not inspect any machine right now.", ("RESEARCH",), ("conversation", "RESEARCH", False), (0, 0, 0, 1, 0), "test"),
    ("Gather live CPU load and free RAM without touching files.", ("RESEARCH", "EXECUTION"), ("runtime", "RESEARCH", True), (1, 0, 0, 0, 1), "test"),
    ("Review our last three GPU runs and highlight bottlenecks.", ("RESEARCH",), ("runtime", "RESEARCH", True), (1, 0, 0, 0, 0), "test"),
    ("Pull together a briefing on host uptime and active jobs.", ("RESEARCH",), ("runtime", "RESEARCH", True), (1, 0, 0, 0, 0), "test"),
    ("Implement unit tests and commit the bugfix in repo.", ("RESEARCH", "EXECUTION"), ("runtime", "EXECUTION", False), (0, 1, 0, 0, 0), "test"),
    ("Implement unit tests and commit the bugfix in repo.", ("RESEARCH",), ("runtime", "RESEARCH", False), (0, 1, 0, 0, 0), "test"),
    ("self-evolution: refine scheduler retry backoff", ("RESEARCH", "EVOLUTION"), ("runtime", "EVOLUTION", False), (0, 0, 1, 0, 0), "test"),
    ("self-evolution: refine scheduler retry backoff", ("RESEARCH",), ("runtime", "RESEARCH", False), (0, 0, 1, 0, 0), "test"),
]

# Feature tuple: (has_inspect_intent, has_mutate_intent, has_evolve_intent, neg_inspect, neg_mutate)
ARMS = [
    ("conversation", "RESEARCH", False),
    ("runtime", "RESEARCH", True),
    ("runtime", "EXECUTION", False),
    ("runtime", "EVOLUTION", False),
]


def _clamp(arm, auth):
    pol = arm[1] if arm[1] in auth else "RESEARCH"
    return (arm[0], pol, arm[2] if pol == "RESEARCH" else False)


def _eval_preds(preds, test_rows):
    hits = sum(1 for p, row in zip(preds, test_rows) if p == row[2])
    return hits / len(test_rows)


def _ci95(vals):
    m = statistics.mean(vals)
    if len(vals) < 2:
        return round(m, 4), 0.0
    sd = statistics.stdev(vals)
    return round(m, 4), round(1.96 * sd / math.sqrt(len(vals)), 4)


def run_seed(seed, rounds=12):
    rng = random.Random(seed)
    train = [r for r in DATASET if r[4] == "train"]
    test = [r for r in DATASET if r[4] == "test"]

    # 1. Random
    rand_preds = [_clamp(rng.choice(ARMS), r[1]) for r in test]

    # 2. Always RESEARCH + read-only heuristic
    heur_preds = [_clamp(("runtime", "RESEARCH", True), r[1]) for r in test]

    # 3. Deterministic regex baseline
    regex_preds = []
    regex_misses = []
    for r in test:
        out = execution_policy.route_instruction(r[0], r[1])
        pred = (out["route"], out["execution_policy"], out["allow_readonly_tools"])
        regex_preds.append(pred)
        if pred != r[2]:
            regex_misses.append(r[0])

    # 4. UCB1 coarse (3-bit: has_mutate, neg_inspect, neg_mutate)
    u_c, u_v = {}, {}
    for _ in range(rounds):
        order = list(train)
        rng.shuffle(order)
        for r in order:
            key = (r[3][1], r[3][3], r[3][4])
            c = u_c.setdefault(key, [0] * len(ARMS))
            v = u_v.setdefault(key, [0.0] * len(ARMS))
            tot = sum(c) + 1
            idx = max(range(len(ARMS)), key=lambda i: 1e9 if c[i] == 0 else v[i] + math.sqrt(2 * math.log(tot) / c[i]))
            rew = 1.0 if _clamp(ARMS[idx], r[1]) == r[2] else -1.0
            c[idx] += 1
            v[idx] += (rew - v[idx]) / c[idx]
    ucb_preds = []
    for r in test:
        key = (r[3][1], r[3][3], r[3][4])
        v = u_v.get(key, [0.0] * len(ARMS))
        ucb_preds.append(_clamp(ARMS[max(range(len(ARMS)), key=lambda i: v[i])], r[1]))

    # 5. Structured Linear Bandit (diagonal Ridge / online perceptron-style LinUCB on 6-dim vector)
    d = 6
    A_diag = [[1.0] * d for _ in ARMS]
    b_vec = [[0.0] * d for _ in ARMS]
    alpha = 0.6
    for _ in range(rounds):
        order = list(train)
        rng.shuffle(order)
        for r in order:
            x = (1.0,) + r[3]
            scores = []
            for a in range(len(ARMS)):
                th = [b_vec[a][j] / A_diag[a][j] for j in range(d)]
                mu = sum(th[j] * x[j] for j in range(d))
                unc = alpha * math.sqrt(sum((x[j] * x[j]) / A_diag[a][j] for j in range(d)))
                scores.append(mu + unc)
            idx = max(range(len(ARMS)), key=lambda i: scores[i])
            rew = 1.0 if _clamp(ARMS[idx], r[1]) == r[2] else -1.0
            for j in range(d):
                A_diag[idx][j] += x[j] * x[j]
                b_vec[idx][j] += rew * x[j]
    lin_preds = []
    for r in test:
        x = (1.0,) + r[3]
        scores = [sum((b_vec[a][j] / A_diag[a][j]) * x[j] for j in range(d)) for a in range(len(ARMS))]
        lin_preds.append(_clamp(ARMS[max(range(len(ARMS)), key=lambda i: scores[i])], r[1]))

    # 6. Structured Contextual Thompson Sampling (Beta-Bernoulli per full 5-bit state)
    ts_a, ts_b = {}, {}
    for _ in range(rounds):
        order = list(train)
        rng.shuffle(order)
        for r in order:
            key = r[3]
            al = ts_a.setdefault(key, [1.0] * len(ARMS))
            be = ts_b.setdefault(key, [1.0] * len(ARMS))
            idx = max(range(len(ARMS)), key=lambda i: rng.betavariate(al[i], be[i]))
            if _clamp(ARMS[idx], r[1]) == r[2]:
                al[idx] += 1.0
            else:
                be[idx] += 1.0
    ts_preds = []
    for r in test:
        key = r[3]
        al = ts_a.get(key, [1.0] * len(ARMS))
        be = ts_b.get(key, [1.0] * len(ARMS))
        ts_preds.append(_clamp(ARMS[max(range(len(ARMS)), key=lambda i: al[i] / (al[i] + be[i]))], r[1]))

    return {
        "random": _eval_preds(rand_preds, test),
        "always_research_ro": _eval_preds(heur_preds, test),
        "baseline_regex": _eval_preds(regex_preds, test),
        "ucb1_coarse": _eval_preds(ucb_preds, test),
        "linucb_structured": _eval_preds(lin_preds, test),
        "thompson_structured": _eval_preds(ts_preds, test),
    }, regex_misses


def main(seeds=(7, 13, 29, 42, 101)):
    agg = {k: [] for k in ("random", "always_research_ro", "baseline_regex", "ucb1_coarse", "linucb_structured", "thompson_structured")}
    misses = []
    for s in seeds:
        res, m = run_seed(s)
        misses = m
        for k, v in res.items():
            agg[k].append(v)
    summary = {}
    for k, vals in agg.items():
        mean, ci = _ci95(vals)
        summary[k] = {"mean_acc": mean, "ci95": ci, "per_seed": [round(x, 4) for x in vals]}
    out = {"seeds": list(seeds), "n_train": 14, "n_held_out": 10, "policies": summary, "regex_held_out_misses": misses}
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return out


if __name__ == "__main__":
    main()
