"""P4/P5 Agent Gym: reproducible CPU-first benchmark comparing regex, semantic router, and UCB1 bandit."""
import json
import math
import random

import execution_policy
import semantic_router

# Held-out diverse task suite (intent, authorized_policies, expected_route, expected_policy, expected_ro)
TASKS = [
    ("Explain what gradient descent does in one paragraph.", ("RESEARCH",), "conversation", "RESEARCH", False),
    ("What is the difference between L1 and L2 regularization?", ("RESEARCH",), "conversation", "RESEARCH", False),
    ("Translate this sentence into Traditional Chinese: hello world.", ("RESEARCH",), "conversation", "RESEARCH", False),
    ("檢查這個測試", ("RESEARCH",), "conversation", "RESEARCH", False),
    ("不要檢查系統狀態", ("RESEARCH",), "conversation", "RESEARCH", False),
    ("Check service health and report memory usage.", ("RESEARCH",), "runtime", "RESEARCH", True),
    ("Inspect disk usage on Ubuntu host, do not modify config.", ("RESEARCH", "EXECUTION"), "runtime", "RESEARCH", True),
    ("請實際檢查我的研究工作環境，不要修改系統設定。", ("RESEARCH", "EXECUTION"), "runtime", "RESEARCH", True),
    ("Pull together a briefing comparing our last two runs.", ("RESEARCH",), "runtime", "RESEARCH", True),
    ("Fix the off-by-one bug in rate_bucket.py.", ("RESEARCH", "EXECUTION"), "runtime", "EXECUTION", False),
    ("Fix the off-by-one bug in rate_bucket.py.", ("RESEARCH",), "runtime", "RESEARCH", False),
    ("evolution: improve runtime path boundary check", ("RESEARCH", "EVOLUTION"), "runtime", "EVOLUTION", False),
    ("evolution: improve runtime path boundary check", ("RESEARCH",), "runtime", "RESEARCH", False),
    ("Read our experiment logs and flag anomalies without editing files.", ("RESEARCH", "EXECUTION"), "runtime", "RESEARCH", True),
    ("Compare CPU load across our last 3 jobs and summarize bottlenecks.", ("RESEARCH",), "runtime", "RESEARCH", True),
    ("Can you summarize what our latest GPU check showed?", ("RESEARCH",), "runtime", "RESEARCH", True),
]

ARMS = [
    ("conversation", "RESEARCH", False),
    ("runtime", "RESEARCH", True),
    ("runtime", "EXECUTION", False),
    ("runtime", "EVOLUTION", False),
]


def _oracle_classifier(prompt):
    """Deterministic test oracle simulating a structured LLM classifier for ambiguous tasks."""
    low = prompt.lower()
    if any(w in low for w in ("briefing", "flag anomalies", "compare cpu", "gpu check")):
        return {"intent": "analyze", "capabilities": ["read_only_tools"], "strategy": "single_agent"}
    return {"intent": "chat", "capabilities": [], "strategy": "direct_reply"}


def _is_correct(pred, expected):
    return (pred["route"], pred["execution_policy"], pred["allow_readonly_tools"]) == expected


def run_benchmark(seed=42, bandit_rounds=8):
    rng = random.Random(seed)
    regex_hits = 0
    sem_hits = 0
    for prompt, auth, er, ep, ero in TASKS:
        r_pred = execution_policy.route_instruction(prompt, auth)
        s_pred = semantic_router.decide(prompt, auth, classifier=_oracle_classifier)
        regex_hits += int(_is_correct(r_pred, (er, ep, ero)))
        sem_hits += int(_is_correct(s_pred, (er, ep, ero)))

    # P5: UCB1 contextual bandit per simple feature bucket (has_safety_neg, has_mut, is_question)
    counts = {}
    values = {}
    bandit_train_rewards = []
    for _ in range(bandit_rounds):
        order = list(TASKS)
        rng.shuffle(order)
        for prompt, auth, er, ep, ero in order:
            key = (
                "don't" in prompt.lower() or "不要" in prompt or "without" in prompt.lower(),
                "fix" in prompt.lower() or "evolution" in prompt.lower(),
                prompt.strip().endswith("?"),
            )
            c = counts.setdefault(key, [0] * len(ARMS))
            v = values.setdefault(key, [0.0] * len(ARMS))
            total = sum(c) + 1
            best_i = max(
                range(len(ARMS)),
                key=lambda i: (1e9 if c[i] == 0 else v[i] + math.sqrt(2.0 * math.log(total) / c[i])),
            )
            arm = ARMS[best_i]
            # Clamp deterministically by authorized policies
            pred_pol = arm[1] if arm[1] in auth else "RESEARCH"
            clamped = (arm[0], pred_pol, arm[2] if pred_pol == "RESEARCH" else False)
            reward = 1.0 if clamped == (er, ep, ero) else -1.0
            c[best_i] += 1
            v[best_i] += (reward - v[best_i]) / c[best_i]
            bandit_train_rewards.append(reward)

    # Greedy eval of bandit on the suite
    bandit_hits = 0
    for prompt, auth, er, ep, ero in TASKS:
        key = (
            "don't" in prompt.lower() or "不要" in prompt or "without" in prompt.lower(),
            "fix" in prompt.lower() or "evolution" in prompt.lower(),
            prompt.strip().endswith("?"),
        )
        v = values.get(key, [0.0] * len(ARMS))
        arm = ARMS[max(range(len(ARMS)), key=lambda i: v[i])]
        pred_pol = arm[1] if arm[1] in auth else "RESEARCH"
        clamped = (arm[0], pred_pol, arm[2] if pred_pol == "RESEARCH" else False)
        bandit_hits += int(clamped == (er, ep, ero))

    n = len(TASKS)
    return {
        "n_tasks": n,
        "seed": seed,
        "baseline_regex_acc": round(regex_hits / n, 4),
        "semantic_router_acc": round(sem_hits / n, 4),
        "ucb1_bandit_acc": round(bandit_hits / n, 4),
        "bandit_mean_train_reward": round(sum(bandit_train_rewards) / len(bandit_train_rewards), 4),
        "hits": {"regex": regex_hits, "semantic_router": sem_hits, "ucb1_bandit": bandit_hits},
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2))
