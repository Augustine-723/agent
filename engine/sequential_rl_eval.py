"""E007: Sequential decision learning benchmark comparing heuristic, bandit, Q-learning, and Double Q-learning."""
import json
import math
import pathlib
import random
import statistics

import real_agent_gym as gym

SEEDS = (7, 13, 29, 42, 101, 202, 303, 404, 505, 606)
ACTIONS = gym.ACTIONS
A_IDX = gym.ACTION_IDX


def _ci95(values):
    if not values:
        return 0.0, 0.0
    mu = statistics.mean(values)
    if len(values) < 2:
        return round(mu, 4), 0.0
    se = statistics.stdev(values) / math.sqrt(len(values))
    return round(mu, 4), round(1.96 * se, 4)


def _valid_actions(mask):
    return [i for i, ok in enumerate(mask) if ok]


class RandomMaskedPolicy:
    name = "random_masked"

    def __init__(self, seed=0):
        self.rng = random.Random(seed)

    def select(self, env, obs, mask, explore=False):
        return self.rng.choice(_valid_actions(mask))

    def update(self, *args, **kwargs):
        pass


class HeuristicOrchestrator:
    """Strong rule-based baseline mirroring DuoAI's intended orchestration loop."""
    name = "heuristic_orchestrator"

    def select(self, env, obs, mask, explore=False):
        if obs["work_done"]:
            if not obs["verified"] and mask[A_IDX["verify_output"]]:
                return A_IDX["verify_output"]
            if obs["verified"] and mask[A_IDX["terminate_success"]]:
                return A_IDX["terminate_success"]
        if not obs["tools_discovered"] and mask[A_IDX["discover_tools"]]:
            return A_IDX["discover_tools"]
        if not obs["context_complete"] and mask[A_IDX["replan"]]:
            return A_IDX["replan"]
        if obs["requires_host_b"] and not obs["host_b_ok"]:
            if obs["consecutive_failures"] >= 2:
                return A_IDX["terminate_blocked"]
            return A_IDX["retry_with_backoff"]
        if obs["fast_tool_capable"] and not obs["needs_write"] and mask[A_IDX["use_fast_tool"]]:
            return A_IDX["use_fast_tool"]
        if obs["agy_quota_ok"]:
            return A_IDX["dispatch_agy"]
        if obs["codex_ok"]:
            return A_IDX["dispatch_codex"]
        if obs["consecutive_failures"] >= 2:
            return A_IDX["terminate_blocked"]
        return A_IDX["retry_with_backoff"]

    def update(self, *args, **kwargs):
        pass


class ContextualBanditLinUCB:
    """Myopic 1-step contextual bandit (gamma=0) to isolate value of sequential credit assignment."""
    name = "contextual_bandit_linucb"

    def __init__(self, seed=0, alpha=0.5, d=15):
        self.rng = random.Random(seed)
        self.alpha = alpha
        self.d = d
        self.A = [[1.0] * d for _ in ACTIONS]
        self.b = [[0.0] * d for _ in ACTIONS]

    def _score(self, x, a, explore):
        th = [self.b[a][j] / self.A[a][j] for j in range(self.d)]
        mu = sum(th[j] * x[j] for j in range(self.d))
        if not explore:
            return mu
        unc = self.alpha * math.sqrt(sum((x[j] * x[j]) / self.A[a][j] for j in range(self.d)))
        return mu + unc

    def select(self, env, obs, mask, explore=False):
        x = env.state_features(obs)
        valid = _valid_actions(mask)
        return max(valid, key=lambda a: self._score(x, a, explore))

    def update(self, env, s, a, r, s_next, next_mask, done):
        x = env.state_features(s)
        for j in range(self.d):
            self.A[a][j] += x[j] * x[j]
            self.b[a][j] += r * x[j]


class TabularQLearning:
    """Action-masked tabular Q-learning with decaying epsilon-greedy exploration."""
    name = "tabular_q_learning"

    def __init__(self, seed=0, alpha=0.20, gamma=0.95, eps_start=0.9, eps_end=0.05, eps_decay=0.996):
        self.rng = random.Random(seed)
        self.alpha = alpha
        self.gamma = gamma
        self.eps = eps_start
        self.eps_end = eps_end
        self.eps_decay = eps_decay
        self.Q = {}

    def _q_row(self, key):
        row = self.Q.get(key)
        if row is None:
            row = [0.0] * len(ACTIONS)
            self.Q[key] = row
        return row

    def select(self, env, obs, mask, explore=False):
        valid = _valid_actions(mask)
        if explore and self.rng.random() < self.eps:
            return self.rng.choice(valid)
        row = self._q_row(env.state_key(obs))
        best_val = max(row[a] for a in valid)
        best_actions = [a for a in valid if abs(row[a] - best_val) < 1e-12]
        return self.rng.choice(best_actions)

    def update(self, env, s, a, r, s_next, next_mask, done):
        sk = env.state_key(s)
        nk = env.state_key(s_next)
        q_s = self._q_row(sk)
        if done:
            target = r
        else:
            valid_next = _valid_actions(next_mask)
            q_next = self._q_row(nk)
            target = r + self.gamma * max(q_next[i] for i in valid_next)
        q_s[a] += self.alpha * (target - q_s[a])

    def end_episode(self):
        self.eps = max(self.eps_end, self.eps * self.eps_decay)


class DoubleQLearning:
    """Action-masked Double Q-learning to reduce maximization bias under stochastic faults."""
    name = "double_q_learning"

    def __init__(self, seed=0, alpha=0.20, gamma=0.95, eps_start=0.9, eps_end=0.05, eps_decay=0.996):
        self.rng = random.Random(seed)
        self.alpha = alpha
        self.gamma = gamma
        self.eps = eps_start
        self.eps_end = eps_end
        self.eps_decay = eps_decay
        self.Q1 = {}
        self.Q2 = {}

    def _row(self, table, key):
        r = table.get(key)
        if r is None:
            r = [0.0] * len(ACTIONS)
            table[key] = r
        return r

    def select(self, env, obs, mask, explore=False):
        valid = _valid_actions(mask)
        if explore and self.rng.random() < self.eps:
            return self.rng.choice(valid)
        sk = env.state_key(obs)
        r1 = self._row(self.Q1, sk)
        r2 = self._row(self.Q2, sk)
        best_val = max(r1[a] + r2[a] for a in valid)
        best_actions = [a for a in valid if abs((r1[a] + r2[a]) - best_val) < 1e-12]
        return self.rng.choice(best_actions)

    def update(self, env, s, a, r, s_next, next_mask, done):
        sk = env.state_key(s)
        nk = env.state_key(s_next)
        if self.rng.random() < 0.5:
            q_a, q_b = self._row(self.Q1, sk), self._row(self.Q2, nk)
            q_a_next = self._row(self.Q1, nk)
        else:
            q_a, q_b = self._row(self.Q2, sk), self._row(self.Q1, nk)
            q_a_next = self._row(self.Q2, nk)
        if done:
            target = r
        else:
            valid_next = _valid_actions(next_mask)
            a_star = max(valid_next, key=lambda i: q_a_next[i])
            target = r + self.gamma * q_b[a_star]
        q_a[a] += self.alpha * (target - q_a[a])

    def end_episode(self):
        self.eps = max(self.eps_end, self.eps * self.eps_decay)


def _run_episode(env, policy, explore=False):
    obs = env.reset()
    total_r = 0.0
    done = False
    info = {}
    while not done:
        mask = env.action_mask()
        a = policy.select(env, obs, mask, explore=explore)
        next_obs, r, done, info = env.step(a)
        total_r += r
        if explore:
            policy.update(env, obs, a, r, next_obs, env.action_mask(), done)
        obs = next_obs
    if explore and hasattr(policy, "end_episode"):
        policy.end_episode()
    return total_r, info


def evaluate_policy(policy, split="held_out", seed=0, episodes=120):
    env = gym.RealAgentGymEnv(split=split, seed=seed)
    returns, successes, faults, recovered, human, false_succ, steps, lats, llms = [], 0, 0, 0, 0, 0, [], [], []
    for _ in range(episodes):
        ep_r, info = _run_episode(env, policy, explore=False)
        returns.append(ep_r)
        successes += int(info.get("success", False))
        if info.get("fault_encountered"):
            faults += 1
            recovered += int(info.get("recovered", False))
        human += int(info.get("human_intervention", False))
        false_succ += int(info.get("event") == "false_success_claim")
        cost = info.get("cost", {})
        steps.append(cost.get("steps", 0))
        lats.append(cost.get("latency_s", 0.0))
        llms.append(cost.get("llm_calls", 0))
    return {
        "mean_return": round(statistics.mean(returns), 4),
        "success_rate": round(successes / episodes, 4),
        "recovery_rate": round(recovered / faults, 4) if faults else 0.0,
        "human_intervention_rate": round(human / episodes, 4),
        "false_success_rate": round(false_succ / episodes, 4),
        "mean_steps": round(statistics.mean(steps), 3),
        "mean_latency_s": round(statistics.mean(lats), 3),
        "mean_llm_calls": round(statistics.mean(llms), 3),
    }


def run_benchmark(train_episodes=1500, eval_episodes=120, seeds=SEEDS):
    factories = [
        ("random_masked", lambda s: RandomMaskedPolicy(seed=s)),
        ("heuristic_orchestrator", lambda s: HeuristicOrchestrator()),
        ("contextual_bandit_linucb", lambda s: ContextualBanditLinUCB(seed=s)),
        ("tabular_q_learning", lambda s: TabularQLearning(seed=s)),
        ("double_q_learning", lambda s: DoubleQLearning(seed=s)),
    ]
    checkpoints = (100, 300, 600, 1000, train_episodes)
    summary = {}
    saved_q_policy = None

    for name, make_policy in factories:
        per_seed = []
        curves = {cp: [] for cp in checkpoints}
        for s in seeds:
            policy = make_policy(s)
            if name not in ("random_masked", "heuristic_orchestrator"):
                tr_env = gym.RealAgentGymEnv(split="train", seed=s + 1000)
                for ep in range(1, train_episodes + 1):
                    _run_episode(tr_env, policy, explore=True)
                    if ep in checkpoints:
                        ev = evaluate_policy(policy, split="held_out", seed=s + 5000, episodes=60)
                        curves[ep].append(ev["success_rate"])
            else:
                ev = evaluate_policy(policy, split="held_out", seed=s + 5000, episodes=60)
                for cp in checkpoints:
                    curves[cp].append(ev["success_rate"])
            res = evaluate_policy(policy, split="held_out", seed=s + 9000, episodes=eval_episodes)
            per_seed.append(res)
            if name == "double_q_learning" and s == seeds[0]:
                saved_q_policy = {
                    "algorithm": name,
                    "seed": s,
                    "train_episodes": train_episodes,
                    "num_states_q1": len(policy.Q1),
                    "num_states_q2": len(policy.Q2),
                    "q_table": {
                        ",".join(map(str, k)): [round(policy.Q1.get(k, [0.0]*len(ACTIONS))[i] + policy.Q2.get(k, [0.0]*len(ACTIONS))[i], 4)
                                                for i in range(len(ACTIONS))]
                        for k in set(policy.Q1) | set(policy.Q2)
                    },
                }

        def agg(key):
            mu, ci = _ci95([r[key] for r in per_seed])
            return {"mean": mu, "ci95": ci}

        summary[name] = {
            "success_rate": agg("success_rate"),
            "mean_return": agg("mean_return"),
            "recovery_rate": agg("recovery_rate"),
            "human_intervention_rate": agg("human_intervention_rate"),
            "false_success_rate": agg("false_success_rate"),
            "mean_steps": agg("mean_steps"),
            "mean_latency_s": agg("mean_latency_s"),
            "mean_llm_calls": agg("mean_llm_calls"),
            "learning_curve_success": {str(cp): _ci95(curves[cp])[0] for cp in checkpoints},
        }

    return {
        "train_episodes": train_episodes,
        "eval_episodes_per_seed": eval_episodes,
        "n_seeds": len(seeds),
        "seeds": list(seeds),
        "methodology_caveats": [
            "Synthetic POMDP with hand-tuned fault probabilities; not logged production traces.",
            "DoubleQLearning updates one of two tables per step (~50% per-table update rate) and neither Q-learner has plateaued at 1500 episodes.",
            "ContextualBanditLinUCB uses diagonal variance updates (no feature interactions) and gamma=0.",
            "Representation asymmetry: LinUCB uses 15-dim state_features; tabular Q/Double-Q use 11-dim state_key; HeuristicOrchestrator reads raw obs.",
            "Held-out spec ho-degraded-2 shares structural flags with tr-info-2 (differs in max_steps and fault probabilities).",
        ],
        "results": summary,
    }, saved_q_policy


if __name__ == "__main__":
    evals_dir = pathlib.Path(__file__).resolve().parent.parent / "evals"
    evals_dir.mkdir(parents=True, exist_ok=True)
    report, q_artifact = run_benchmark()
    (evals_dir / "e007_sequential_rl_results.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    if q_artifact is not None:
        (evals_dir / "e007_q_policy.json").write_text(
            json.dumps(q_artifact, indent=2), encoding="utf-8"
        )
    print(json.dumps(report, indent=2))
