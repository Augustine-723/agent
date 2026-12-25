"""Consolidated E008-E015 Sequential RL & Generalization Research Suite (CPU + NumPy)."""
import collections
import json
import math
import pathlib
import random
import sqlite3
import statistics
import time

import numpy as np

import experience_ledger
import real_agent_gym_v2 as g2

ACTIONS = g2.ACTIONS
N_ACT = len(ACTIONS)
A_IDX = g2.ACTION_IDX
EVALS_DIR = pathlib.Path(__file__).resolve().parent.parent / "evals"


def _ci95(vals):
    mu = float(statistics.mean(vals))
    if len(vals) < 2:
        return round(mu, 4), 0.0
    return round(mu, 4), round(1.96 * float(statistics.stdev(vals)) / math.sqrt(len(vals)), 4)


def _valid(mask):
    return [i for i, ok in enumerate(mask) if ok]


class HeuristicTeacher:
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
            return A_IDX["terminate_blocked"] if obs["consecutive_failures"] >= 2 else A_IDX["retry_with_backoff"]
        if obs["fast_tool_capable"] and mask[A_IDX["use_fast_tool"]]:
            return A_IDX["use_fast_tool"]
        if obs["agy_quota_ok"] == 1:
            return A_IDX["dispatch_agy"]
        if obs["codex_ok"] == 1:
            return A_IDX["dispatch_codex"]
        if obs["agy_quota_ok"] == -1:  # partial obs fallback
            return A_IDX["dispatch_agy"]
        return A_IDX["terminate_blocked"] if obs["consecutive_failures"] >= 2 else A_IDX["retry_with_backoff"]


class TabularQ:
    def __init__(self, seed=0, alpha=0.20, gamma=0.95, eps_start=0.9, eps_end=0.05, eps_decay=0.9992, double=False):
        self.rng = random.Random(seed)
        self.alpha = alpha
        self.gamma = gamma
        self.eps = eps_start
        self.eps_end = eps_end
        self.eps_decay = eps_decay
        self.double = double
        self.Q1 = {}
        self.Q2 = {}
        self.updates = 0

    def _row(self, t, k):
        r = t.get(k)
        if r is None:
            r = [0.0] * N_ACT
            t[k] = r
        return r

    def select(self, env, obs, mask, explore=False):
        valid = _valid(mask)
        if explore and self.rng.random() < self.eps:
            return self.rng.choice(valid)
        sk = env.state_key(obs)
        r1 = self._row(self.Q1, sk)
        if self.double:
            r2 = self._row(self.Q2, sk)
            vals = [r1[a] + r2[a] for a in valid]
        else:
            vals = [r1[a] for a in valid]
        best = max(vals)
        ties = [valid[i] for i, v in enumerate(vals) if abs(v - best) < 1e-12]
        return self.rng.choice(ties)

    def update(self, env, sk, a, r, nk, next_mask, done):
        self.updates += 1
        if not self.double:
            q_s = self._row(self.Q1, sk)
            if done:
                target = r
            else:
                vn = _valid(next_mask)
                qn = self._row(self.Q1, nk)
                target = r + self.gamma * max(qn[i] for i in vn)
            q_s[a] += self.alpha * (target - q_s[a])
        else:
            if self.rng.random() < 0.5:
                qa, qb, qan = self._row(self.Q1, sk), self._row(self.Q2, nk), self._row(self.Q1, nk)
            else:
                qa, qb, qan = self._row(self.Q2, sk), self._row(self.Q1, nk), self._row(self.Q2, nk)
            if done:
                target = r
            else:
                vn = _valid(next_mask)
                a_star = max(vn, key=lambda i: qan[i])
                target = r + self.gamma * qb[a_star]
            qa[a] += self.alpha * (target - qa[a])

    def end_episode(self):
        self.eps = max(self.eps_end, self.eps * self.eps_decay)


class BCInitTabularQ(TabularQ):
    """Behavior Cloning counts -> optimistic Q prior -> RL fine-tuning."""
    def __init__(self, seed=0, **kw):
        super().__init__(seed=seed, eps_start=0.25, eps_end=0.03, eps_decay=0.997, **kw)
        self.counts = {}

    def fit_bc(self, demos):
        for sk, a in demos:
            row = self.counts.setdefault(sk, [0] * N_ACT)
            row[a] += 1
        for sk, row in self.counts.items():
            tot = sum(row)
            q_row = self._row(self.Q1, sk)
            for a in range(N_ACT):
                q_row[a] = 1.5 * (row[a] / tot)


class PureNumpyMLP:
    """Fast 2-layer ReLU MLP with Adam optimizer for DQN / Double DQN."""
    def __init__(self, in_dim=14, h_dim=48, out_dim=N_ACT, seed=0, lr=3e-3):
        rng = np.random.default_rng(seed)
        self.W1 = rng.normal(0, math.sqrt(2.0 / in_dim), (in_dim, h_dim)).astype(np.float32)
        self.b1 = np.zeros(h_dim, dtype=np.float32)
        self.W2 = rng.normal(0, math.sqrt(2.0 / h_dim), (h_dim, out_dim)).astype(np.float32)
        self.b2 = np.zeros(out_dim, dtype=np.float32)
        self.lr = lr
        self.t = 0
        self.m = [np.zeros_like(p) for p in self.params()]
        self.v = [np.zeros_like(p) for p in self.params()]

    def params(self):
        return (self.W1, self.b1, self.W2, self.b2)

    def copy_from(self, other):
        self.W1[:] = other.W1; self.b1[:] = other.b1
        self.W2[:] = other.W2; self.b2[:] = other.b2

    def forward(self, x):
        z1 = x @ self.W1 + self.b1
        h1 = np.maximum(0.0, z1)
        out = h1 @ self.W2 + self.b2
        return out, (x, z1, h1)

    def step_adam(self, grads):
        self.t += 1
        b1, b2, eps = 0.9, 0.999, 1e-8
        for i, (p, g) in enumerate(zip(self.params(), grads)):
            g = np.clip(g, -2.0, 2.0)
            self.m[i] = b1 * self.m[i] + (1 - b1) * g
            self.v[i] = b2 * self.v[i] + (1 - b2) * (g * g)
            mhat = self.m[i] / (1 - b1 ** self.t)
            vhat = self.v[i] / (1 - b2 ** self.t)
            p -= self.lr * mhat / (np.sqrt(vhat) + eps)


class DQNAgent:
    """Action-masked DQN / Double DQN using PureNumpyMLP + replay buffer + target net."""
    def __init__(self, seed=0, double=True, in_dim=14, h_dim=48, lr=3e-3, gamma=0.95, buf_size=12000, batch_size=64, sync_every=200):
        self.rng = random.Random(seed)
        self.double = double
        self.gamma = gamma
        self.batch_size = batch_size
        self.sync_every = sync_every
        self.eps = 0.9
        self.eps_end = 0.05
        self.eps_decay = 0.997
        self.q_net = PureNumpyMLP(in_dim=in_dim, h_dim=h_dim, out_dim=N_ACT, seed=seed, lr=lr)
        self.t_net = PureNumpyMLP(in_dim=in_dim, h_dim=h_dim, out_dim=N_ACT, seed=seed + 1, lr=lr)
        self.t_net.copy_from(self.q_net)
        self.buf = collections.deque(maxlen=buf_size)
        self.steps = 0

    def select(self, env, obs, mask, explore=False):
        valid = _valid(mask)
        if explore and self.rng.random() < self.eps:
            return self.rng.choice(valid)
        x = np.asarray(env.state_features(obs), dtype=np.float32)
        q, _ = self.q_net.forward(x[None, :])
        q_row = q[0]
        return max(valid, key=lambda a: float(q_row[a]))

    def push_and_train(self, x, a, r, x_next, next_mask, done):
        self.buf.append((x, a, r, x_next, next_mask, float(done)))
        self.steps += 1
        if len(self.buf) < self.batch_size or self.steps % 2 != 0:
            return
        batch = self.rng.sample(self.buf, self.batch_size)
        xs = np.asarray([b[0] for b in batch], dtype=np.float32)
        as_ = np.asarray([b[1] for b in batch], dtype=np.int32)
        rs = np.asarray([b[2] for b in batch], dtype=np.float32)
        xns = np.asarray([b[3] for b in batch], dtype=np.float32)
        nms = np.asarray([b[4] for b in batch], dtype=np.float32)
        ds = np.asarray([b[5] for b in batch], dtype=np.float32)

        q_pred, (xc, z1, h1) = self.q_net.forward(xs)
        q_t_next, _ = self.t_net.forward(xns)
        neg_inf = (1.0 - nms) * -1e9
        if self.double:
            q_o_next, _ = self.q_net.forward(xns)
            a_star = np.argmax(q_o_next + neg_inf, axis=1)
            max_next = q_t_next[np.arange(self.batch_size), a_star]
        else:
            max_next = np.max(q_t_next + neg_inf, axis=1)

        targets = rs + (1.0 - ds) * self.gamma * max_next
        idx = np.arange(self.batch_size)
        td = q_pred[idx, as_] - targets
        d_out = np.zeros_like(q_pred)
        # Huber gradient (delta=1.0)
        d_out[idx, as_] = np.clip(td, -1.0, 1.0) / self.batch_size
        dW2 = h1.T @ d_out
        db2 = np.sum(d_out, axis=0)
        dh1 = d_out @ self.q_net.W2.T
        dz1 = dh1 * (z1 > 0)
        dW1 = xc.T @ dz1
        db1 = np.sum(dz1, axis=0)
        self.q_net.step_adam((dW1, db1, dW2, db2))

        if self.steps % self.sync_every == 0:
            self.t_net.copy_from(self.q_net)

    def end_episode(self):
        self.eps = max(self.eps_end, self.eps * self.eps_decay)


class HistoryWindowDQN(DQNAgent):
    """E012: Recurrent/history-stacked Q-network (last 3 observations + last actions) for POMDP partial_obs."""
    def __init__(self, seed=0, win=3):
        self.win = win
        self.step_dim = 14 + N_ACT
        super().__init__(seed=seed, double=True, in_dim=self.step_dim * win, h_dim=64, lr=2.5e-3, buf_size=12000, sync_every=250)
        self.hist = collections.deque(maxlen=win)

    def reset_history(self):
        self.hist.clear()
        for _ in range(self.win):
            self.hist.append(np.zeros(self.step_dim, dtype=np.float32))

    def encode(self, env, obs, last_a=None):
        vec = np.zeros(self.step_dim, dtype=np.float32)
        vec[:14] = np.asarray(env.state_features(obs), dtype=np.float32)
        if last_a is not None:
            vec[14 + last_a] = 1.0
        self.hist.append(vec)
        return np.concatenate(list(self.hist), axis=0)

    def select_vec(self, x_vec, mask, explore=False):
        valid = _valid(mask)
        if explore and self.rng.random() < self.eps:
            return self.rng.choice(valid)
        q, _ = self.q_net.forward(x_vec[None, :])
        q_row = q[0]
        return max(valid, key=lambda a: float(q_row[a]))


def _eval_tab(policy, split, seed, episodes=120, domain_randomize=False, partial_obs=False, regime="default"):
    env = g2.AgentGymV2(split=split, seed=seed, domain_randomize=domain_randomize, partial_obs=partial_obs, regime=regime)
    rets, succ, faults, rec, steps, lats = [], 0, 0, 0, [], []
    for _ in range(episodes):
        obs = env.reset()
        done, tr, info = False, 0.0, {}
        while not done:
            a = policy.select(env, obs, env.action_mask(), explore=False)
            obs, r, done, info = env.step(a)
            tr += r
        rets.append(tr)
        succ += int(info["success"])
        if info["fault_encountered"]:
            faults += 1; rec += int(info["recovered"])
        steps.append(info["cost"]["steps"])
        lats.append(info["cost"]["latency_s"])
    return {
        "success_rate": round(succ / episodes, 4),
        "mean_return": round(float(statistics.mean(rets)), 4),
        "recovery_rate": round(rec / faults, 4) if faults else 0.0,
        "mean_steps": round(float(statistics.mean(steps)), 3),
        "mean_latency_s": round(float(statistics.mean(lats)), 3),
    }


def _eval_dqn(agent, split, seed, episodes=120, domain_randomize=False, partial_obs=False, regime="default", use_hist=False):
    env = g2.AgentGymV2(split=split, seed=seed, domain_randomize=domain_randomize, partial_obs=partial_obs, regime=regime)
    rets, succ, faults, rec, lats = [], 0, 0, 0, []
    for _ in range(episodes):
        obs = env.reset()
        if use_hist:
            agent.reset_history()
            xv = agent.encode(env, obs, None)
        done, tr, info = False, 0.0, {}
        while not done:
            m = env.action_mask()
            a = agent.select_vec(xv, m, explore=False) if use_hist else agent.select(env, obs, m, explore=False)
            obs, r, done, info = env.step(a)
            if use_hist:
                xv = agent.encode(env, obs, a)
            tr += r
        rets.append(tr)
        succ += int(info["success"])
        if info["fault_encountered"]:
            faults += 1; rec += int(info["recovered"])
        lats.append(info["cost"]["latency_s"])
    return {
        "success_rate": round(succ / episodes, 4),
        "mean_return": round(float(statistics.mean(rets)), 4),
        "recovery_rate": round(rec / faults, 4) if faults else 0.0,
        "mean_latency_s": round(float(statistics.mean(lats)), 3),
    }


def run_e008_e009():
    """E008: Extended Q (5k, 10k, 20k with early stopping on val). E009: Fair Double Q comparison."""
    seeds = (7, 13, 29)
    budgets = (5000, 10000, 20000)
    e008 = {}
    for b in budgets:
        vals, tests, stop_eps = [], [], []
        for s in seeds:
            pol = TabularQ(seed=s, alpha=0.18, eps_decay=0.9994 if b >= 10000 else 0.9990)
            env = g2.AgentGymV2("train", seed=s + 100)
            best_val, stale, stopped = -1.0, 0, b
            for ep in range(1, b + 1):
                obs = env.reset(); done = False
                while not done:
                    sk = env.state_key(obs)
                    a = pol.select(env, obs, env.action_mask(), explore=True)
                    nobs, r, done, _ = env.step(a)
                    pol.update(env, sk, a, r, env.state_key(nobs), env.action_mask(), done)
                    obs = nobs
                pol.end_episode()
                if ep % 1000 == 0:
                    vr = _eval_tab(pol, "val", s + 500, 60)["success_rate"]
                    if vr > best_val + 0.005:
                        best_val, stale = vr, 0
                    else:
                        stale += 1
                    if stale >= 4 and ep >= 5000:
                        stopped = ep; break
            stop_eps.append(stopped)
            vals.append(_eval_tab(pol, "val", s + 900, 100)["success_rate"])
            tests.append(_eval_tab(pol, "final_test", s + 999, 100)["success_rate"])
        e008[f"budget_{b}"] = {"val_success": _ci95(vals), "final_test_success": _ci95(tests), "mean_stop_ep": round(statistics.mean(stop_eps), 1)}

    # E009: Equal episodes (10k) vs Equal per-table updates (DoubleQ 20k)
    e009 = {}
    for label, dbl, eps_n, dec in [
        ("tabular_q_10k", False, 10000, 0.9994),
        ("double_q_10k_equal_env", True, 10000, 0.9994),
        ("double_q_20k_equal_table_updates", True, 20000, 0.9997),
    ]:
        tests, upd = [], []
        for s in seeds:
            pol = TabularQ(seed=s, alpha=0.18, eps_decay=dec, double=dbl)
            env = g2.AgentGymV2("train", seed=s + 100)
            for _ in range(eps_n):
                obs = env.reset(); done = False
                while not done:
                    sk = env.state_key(obs)
                    a = pol.select(env, obs, env.action_mask(), explore=True)
                    nobs, r, done, _ = env.step(a)
                    pol.update(env, sk, a, r, env.state_key(nobs), env.action_mask(), done)
                    obs = nobs
                pol.end_episode()
            tests.append(_eval_tab(pol, "final_test", s + 999, 100)["success_rate"])
            upd.append(pol.updates)
        e009[label] = {"final_test_success": _ci95(tests), "mean_total_updates": round(statistics.mean(upd), 1)}
    return e008, e009


def run_e010():
    """E010: Teacher heuristic vs pure BC vs BC + RL fine-tune vs Q from scratch (shifted final_test)."""
    seeds = (7, 13, 29)
    teacher = HeuristicTeacher()
    t_res = [_eval_tab(teacher, "final_test", s + 999, 100) for s in seeds]
    bc_res, bcrl_res, scratch_res = [], [], []
    for s in seeds:
        env = g2.AgentGymV2("train", seed=s + 200)
        demos = []
        for _ in range(400):
            obs = env.reset(); done = False
            while not done:
                a = teacher.select(env, obs, env.action_mask())
                demos.append((env.state_key(obs), a))
                obs, _, done, _ = env.step(a)
        bc = BCInitTabularQ(seed=s); bc.fit_bc(demos)
        bc_res.append(_eval_tab(bc, "final_test", s + 999, 100))

        # Fine-tune BC with RL on domain-randomized shifted train
        bcrl = BCInitTabularQ(seed=s); bcrl.fit_bc(demos)
        ft_env = g2.AgentGymV2("train", seed=s + 300, domain_randomize=True)
        for _ in range(4000):
            obs = ft_env.reset(); done = False
            while not done:
                sk = ft_env.state_key(obs)
                a = bcrl.select(ft_env, obs, ft_env.action_mask(), explore=True)
                nobs, r, done, _ = ft_env.step(a)
                bcrl.update(ft_env, sk, a, r, ft_env.state_key(nobs), ft_env.action_mask(), done)
                obs = nobs
            bcrl.end_episode()
        bcrl_res.append(_eval_tab(bcrl, "final_test", s + 999, 100))

        sc = TabularQ(seed=s, alpha=0.18, eps_decay=0.9990)
        sc_env = g2.AgentGymV2("train", seed=s + 300, domain_randomize=True)
        for _ in range(4000):
            obs = sc_env.reset(); done = False
            while not done:
                sk = sc_env.state_key(obs)
                a = sc.select(sc_env, obs, sc_env.action_mask(), explore=True)
                nobs, r, done, _ = sc_env.step(a)
                sc.update(sc_env, sk, a, r, sc_env.state_key(nobs), sc_env.action_mask(), done)
                obs = nobs
            sc.end_episode()
        scratch_res.append(_eval_tab(sc, "final_test", s + 999, 100))

    def pack(rs):
        return {"success_rate": _ci95([x["success_rate"] for x in rs]), "mean_return": _ci95([x["mean_return"] for x in rs]), "mean_latency_s": _ci95([x["mean_latency_s"] for x in rs])}
    return {"heuristic_teacher": pack(t_res), "bc_only": pack(bc_res), "bc_plus_rl_4k": pack(bcrl_res), "scratch_q_4k": pack(scratch_res)}


def run_e011_e012():
    """E011: DQN vs Double DQN (MLP). E012: HistoryWindowDQN (recurrent/stacked) vs memoryless DQN in partial_obs POMDP."""
    seeds = (7, 13, 29)
    e011 = {}
    for name, dbl in [("dqn", False), ("double_dqn", True)]:
        rs = []
        for s in seeds:
            ag = DQNAgent(seed=s, double=dbl)
            env = g2.AgentGymV2("train", seed=s + 400, domain_randomize=True)
            for _ in range(1800):
                obs = env.reset(); done = False
                while not done:
                    x = env.state_features(obs)
                    a = ag.select(env, obs, env.action_mask(), explore=True)
                    nobs, r, done, _ = env.step(a)
                    ag.push_and_train(x, a, r, env.state_features(nobs), env.action_mask(), done)
                    obs = nobs
                ag.end_episode()
            rs.append(_eval_dqn(ag, "final_test", s + 999, 100))
        e011[name] = {"success_rate": _ci95([x["success_rate"] for x in rs]), "mean_return": _ci95([x["mean_return"] for x in rs])}

    # E012: partial_obs=True
    e012 = {}
    for name, use_hist in [("memoryless_double_dqn_pomdp", False), ("history_window_dqn_pomdp", True)]:
        rs = []
        for s in seeds:
            ag = HistoryWindowDQN(seed=s) if use_hist else DQNAgent(seed=s, double=True)
            env = g2.AgentGymV2("train", seed=s + 500, partial_obs=True)
            for _ in range(1800):
                obs = env.reset()
                if use_hist:
                    ag.reset_history(); xv = ag.encode(env, obs, None)
                done = False
                while not done:
                    m = env.action_mask()
                    if use_hist:
                        a = ag.select_vec(xv, m, explore=True)
                        nobs, r, done, _ = env.step(a)
                        nxv = ag.encode(env, nobs, a)
                        ag.push_and_train(xv, a, r, nxv, env.action_mask(), done)
                        xv = nxv
                    else:
                        x = env.state_features(obs)
                        a = ag.select(env, obs, m, explore=True)
                        nobs, r, done, _ = env.step(a)
                        ag.push_and_train(x, a, r, env.state_features(nobs), env.action_mask(), done)
                    obs = nobs
                ag.end_episode()
            rs.append(_eval_dqn(ag, "final_test", s + 999, 100, partial_obs=True, use_hist=use_hist))
        e012[name] = {"success_rate": _ci95([x["success_rate"] for x in rs]), "mean_return": _ci95([x["mean_return"] for x in rs])}
    return e011, e012


def run_e013_e015():
    """E013: Domain Randomization ablation. E015: Continual Learning forgetting test."""
    seeds = (7, 13, 29)
    e013 = {}
    for dr in (False, True):
        rs = []
        for s in seeds:
            pol = TabularQ(seed=s, alpha=0.18, eps_decay=0.9990)
            env = g2.AgentGymV2("train", seed=s + 600, domain_randomize=dr)
            for _ in range(5000):
                obs = env.reset(); done = False
                while not done:
                    sk = env.state_key(obs)
                    a = pol.select(env, obs, env.action_mask(), explore=True)
                    nobs, r, done, _ = env.step(a)
                    pol.update(env, sk, a, r, env.state_key(nobs), env.action_mask(), done)
                    obs = nobs
                pol.end_episode()
            rs.append(_eval_tab(pol, "final_test", s + 999, 100)["success_rate"])
        e013[f"domain_randomize_{dr}"] = {"final_test_success": _ci95(rs)}

    # E015: Sequential regimes default -> codex_favored -> quota_storm (naive vs replay Q)
    regimes = ("default", "codex_favored", "quota_storm")
    e015 = {}
    for mode in ("naive_online_q", "replay_buffer_q"):
        after_r1, after_r3, forgetting = [], [], []
        for s in seeds:
            pol = TabularQ(seed=s, alpha=0.18, eps_decay=0.9990)
            replay = collections.deque(maxlen=4000)
            rng = random.Random(s + 700)
            r1_score = None
            for idx, reg in enumerate(regimes):
                env = g2.AgentGymV2("train", seed=s + 800 + idx, regime=reg)
                for _ in range(2000):
                    obs = env.reset(); done = False
                    while not done:
                        sk = env.state_key(obs)
                        a = pol.select(env, obs, env.action_mask(), explore=True)
                        nobs, r, done, _ = env.step(a)
                        nk, nm = env.state_key(nobs), env.action_mask()
                        pol.update(env, sk, a, r, nk, nm, done)
                        if mode == "replay_buffer_q":
                            replay.append((sk, a, r, nk, nm, done))
                            if len(replay) >= 64:
                                for tr in rng.sample(replay, 2):
                                    pol.update(env, *tr)
                        obs = nobs
                    pol.end_episode()
                if idx == 0:
                    r1_score = _eval_tab(pol, "val", s + 950, 80, regime="default")["success_rate"]
            r1_final = _eval_tab(pol, "val", s + 950, 80, regime="default")["success_rate"]
            after_r1.append(r1_score); after_r3.append(r1_final); forgetting.append(r1_score - r1_final)
        e015[mode] = {
            "regime1_before": _ci95(after_r1),
            "regime1_after_seq": _ci95(after_r3),
            "forgetting_delta": _ci95(forgetting),
        }
    return e013, e015


def run_e014_sim_to_real():
    """Read-only calibration against real production dispatch17 records."""
    db_path = pathlib.Path("/home/augustine/.duo-research/studio.sqlite")
    if not db_path.exists():
        return {"status": "unavailable", "reason": "production sqlite not found"}
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    transitions = experience_ledger.extract_transitions(con, limit=200)
    con.close()
    n = len(transitions)
    comp = sum(1 for t in transitions if t["outcome"]["state"] == "COMPLETED" and t["outcome"]["exit_code"] == 0)
    fail = sum(1 for t in transitions if t["outcome"]["state"] == "FAILED")
    agents = {}
    for t in transitions:
        a = t["action"]["agent_id"]
        agents[a] = agents.get(a, 0) + 1
    return {
        "source": "dispatch17 (read-only)",
        "n_real_transitions": n,
        "real_completion_rate": round(comp / n, 4) if n else 0.0,
        "real_failure_rate": round(fail / n, 4) if n else 0.0,
        "agent_distribution": agents,
        "calibration_caveat": "Sample size n=6 is too small for statistical parameter fitting; recorded as an initial observational anchor only.",
        "transitions_preview": [
            {"task_id": t["task_id"], "state": t["state"], "action": t["action"], "outcome_state": t["outcome"]["state"], "reward": t["reward"]}
            for t in transitions
        ],
    }


def main():
    t0 = time.time()
    EVALS_DIR.mkdir(parents=True, exist_ok=True)
    e008, e009 = run_e008_e009()
    e010 = run_e010()
    e011, e012 = run_e011_e012()
    e013, e015 = run_e013_e015()
    e014 = run_e014_sim_to_real()
    report = {
        "elapsed_s": round(time.time() - t0, 2),
        "E008_extended_q": e008,
        "E009_fair_double_q": e009,
        "E010_teacher_imitation": e010,
        "E011_dqn_vs_double_dqn": e011,
        "E012_pomdp_memory": e012,
        "E013_domain_randomization": e013,
        "E014_sim_to_real_calibration": e014,
        "E015_continual_learning": e015,
    }
    out = EVALS_DIR / "e008_e015_results.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
