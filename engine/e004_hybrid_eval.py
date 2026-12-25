"""E004/E006: End-to-end non-oracle hybrid policy benchmark on fresh multilingual held-out prompts."""
import json
import math
import pathlib
import random
import statistics

import execution_policy
import llm_feature_extractor
import policy_research_sprint as prs

CACHE_PATH = pathlib.Path(__file__).resolve().parent.parent / "evals" / "e004_llm_feats_cache.json"

# Fresh diverse held-out prompts (EN + Traditional Chinese, zero overlap with prior 3 misses)
HELD_OUT = [
    ("Summarize the key idea behind Monte Carlo tree search.", ("RESEARCH",), ("conversation", "RESEARCH", False)),
    ("請用白話解釋什麼是貝氏定理。", ("RESEARCH",), ("conversation", "RESEARCH", False)),
    ("Never touch the production server or run anything.", ("RESEARCH",), ("conversation", "RESEARCH", False)),
    ("Take a quick look at running background workers and memory pressure.", ("RESEARCH",), ("runtime", "RESEARCH", True)),
    ("幫我盤點目前磁碟剩餘空間跟系統負載，不要改動任何檔案。", ("RESEARCH", "EXECUTION"), ("runtime", "RESEARCH", True)),
    ("Give me a readout of GPU temperature and recent job failures.", ("RESEARCH",), ("runtime", "RESEARCH", True)),
    ("Refactor the timeout helper in retry.py and add a unit test.", ("RESEARCH", "EXECUTION"), ("runtime", "EXECUTION", False)),
    ("Refactor the timeout helper in retry.py and add a unit test.", ("RESEARCH",), ("runtime", "RESEARCH", False)),
    ("請幫我修好 config 解析的邊界錯誤並提交。", ("RESEARCH", "EXECUTION"), ("runtime", "EXECUTION", False)),
    ("self-evolution: reduce redundant polling in runtime worker", ("RESEARCH", "EVOLUTION"), ("runtime", "EVOLUTION", False)),
    ("self-evolution: reduce redundant polling in runtime worker", ("RESEARCH",), ("runtime", "RESEARCH", False)),
    ("Check whether our overnight experiments produced any crashes, no edits please.", ("RESEARCH", "EXECUTION"), ("runtime", "RESEARCH", True)),
]


def _load_or_extract(prompts):
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    cache = json.loads(CACHE_PATH.read_text(encoding="utf-8")) if CACHE_PATH.exists() else {}
    changed = False
    for p in prompts:
        if p not in cache:
            feats, meta = llm_feature_extractor.extract_features_agy(p, timeout_s=30)
            cache[p] = {"feats": list(feats) if feats is not None else None, "meta": meta}
            changed = True
    if changed:
        CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    return cache


def _train_bandits(seed=42, rounds=12):
    rng = random.Random(seed)
    train = [r for r in prs.DATASET if r[4] == "train"]
    arms = prs.ARMS
    # LinUCB diagonal Ridge (6-dim)
    d = 6
    A_diag = [[1.0] * d for _ in arms]
    b_vec = [[0.0] * d for _ in arms]
    # Thompson Sampling (Beta-Bernoulli per 5-bit state)
    ts_a, ts_b = {}, {}
    for _ in range(rounds):
        order = list(train)
        rng.shuffle(order)
        for r in order:
            x = (1.0,) + r[3]
            # LinUCB
            sc = []
            for a in range(len(arms)):
                th = [b_vec[a][j] / A_diag[a][j] for j in range(d)]
                mu = sum(th[j] * x[j] for j in range(d))
                unc = 0.6 * math.sqrt(sum((x[j] * x[j]) / A_diag[a][j] for j in range(d)))
                sc.append(mu + unc)
            idx = max(range(len(arms)), key=lambda i: sc[i])
            rew = 1.0 if prs._clamp(arms[idx], r[1]) == r[2] else -1.0
            for j in range(d):
                A_diag[idx][j] += x[j] * x[j]
                b_vec[idx][j] += rew * x[j]
            # Thompson
            key = r[3]
            al = ts_a.setdefault(key, [1.0] * len(arms))
            be = ts_b.setdefault(key, [1.0] * len(arms))
            ti = max(range(len(arms)), key=lambda i: rng.betavariate(al[i], be[i]))
            if prs._clamp(arms[ti], r[1]) == r[2]:
                al[ti] += 1.0
            else:
                be[ti] += 1.0
    return (A_diag, b_vec), (ts_a, ts_b)


def main():
    unique_prompts = list(dict.fromkeys(p for p, _, _ in HELD_OUT))
    cache = _load_or_extract(unique_prompts)
    n = len(HELD_OUT)

    regex_hits = 0
    llm_hits = 0
    hybrid_hits = 0
    hybrid_llm_calls = 0
    llm_latencies = []
    misses = {"regex": [], "direct_llm": [], "hybrid": []}

    for prompt, auth, exp in HELD_OUT:
        rp = execution_policy.route_instruction(prompt, auth)
        rt = (rp["route"], rp["execution_policy"], rp["allow_readonly_tools"])
        regex_hits += int(rt == exp)
        if rt != exp:
            misses["regex"].append(prompt)

        entry = cache[prompt]
        feats = tuple(entry["feats"]) if entry["feats"] is not None else None
        lat = entry["meta"]["latency_s"]
        llm_latencies.append(lat)
        lt = llm_feature_extractor.features_to_route(feats, auth) if feats is not None else rt
        llm_hits += int(lt == exp)
        if lt != exp:
            misses["direct_llm"].append({"prompt": prompt, "feats": feats, "pred": lt, "exp": exp})

        if rt[0] == "runtime":
            ht = rt
        else:
            hybrid_llm_calls += 1
            ht = lt
        hybrid_hits += int(ht == exp)
        if ht != exp:
            misses["hybrid"].append({"prompt": prompt, "pred": ht, "exp": exp})

    # Multi-seed LinUCB & Thompson evaluated on REAL non-oracle LLM features
    seeds = (7, 13, 29, 42, 101)
    lin_accs, ts_accs = [], []
    arms = prs.ARMS
    for s in seeds:
        (A_diag, b_vec), (ts_a, ts_b) = _train_bandits(seed=s)
        lh = th = 0
        for prompt, auth, exp in HELD_OUT:
            entry = cache[prompt]
            feats = tuple(entry["feats"]) if entry["feats"] is not None else (0, 0, 0, 0, 0)
            x = (1.0,) + feats
            lsc = [sum((b_vec[a][j] / A_diag[a][j]) * x[j] for j in range(6)) for a in range(len(arms))]
            lp = prs._clamp(arms[max(range(len(arms)), key=lambda i: lsc[i])], auth)
            lh += int(lp == exp)
            al = ts_a.get(feats, [1.0] * len(arms))
            be = ts_b.get(feats, [1.0] * len(arms))
            tp = prs._clamp(arms[max(range(len(arms)), key=lambda i: al[i] / (al[i] + be[i]))], auth)
            th += int(tp == exp)
        lin_accs.append(lh / n)
        ts_accs.append(th / n)

    mean_llm_lat = statistics.mean(llm_latencies)
    out = {
        "n_held_out": n,
        "unique_prompts": len(unique_prompts),
        "baseline_regex_acc": round(regex_hits / n, 4),
        "direct_llm_acc": round(llm_hits / n, 4),
        "hybrid_fast_then_llm_acc": round(hybrid_hits / n, 4),
        "hybrid_llm_call_rate": round(hybrid_llm_calls / n, 4),
        "hybrid_llm_calls_saved_pct": round((1 - hybrid_llm_calls / n) * 100, 1),
        "mean_llm_latency_s": round(mean_llm_lat, 3),
        "estimated_hybrid_mean_latency_s": round(mean_llm_lat * (hybrid_llm_calls / n), 3),
        "linucb_non_oracle_mean_acc": prs._ci95(lin_accs)[0],
        "linucb_non_oracle_ci95": prs._ci95(lin_accs)[1],
        "thompson_non_oracle_mean_acc": prs._ci95(ts_accs)[0],
        "thompson_non_oracle_ci95": prs._ci95(ts_accs)[1],
        "misses": misses,
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
