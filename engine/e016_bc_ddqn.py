"""E016: Hypothesis-driven test — can BC-warm-started Double DQN generalize across unseen structures and outperform the teacher under shifted costs?"""
import collections
import json
import math
import pathlib
import random
import statistics
import time

import numpy as np

import e008_e015_suite as s15
import real_agent_gym_v2 as g2

ACTIONS = g2.ACTIONS
N_ACT = len(ACTIONS)
EVALS_DIR = pathlib.Path(__file__).resolve().parent.parent / "evals"


def _train_bc_mlp(demos, seed=0, epochs=25, lr=8e-3, batch_size=64):
    """Supervised Behavior Cloning with masked softmax cross-entropy on PureNumpyMLP."""
    net = s15.PureNumpyMLP(in_dim=14, h_dim=48, out_dim=N_ACT, seed=seed, lr=lr)
    rng = random.Random(seed)
    data = list(demos)
    for _ in range(epochs):
        rng.shuffle(data)
        for i in range(0, len(data), batch_size):
            batch = data[i:i + batch_size]
            xs = np.asarray([b[0] for b in batch], dtype=np.float32)
            ys = np.asarray([b[1] for b in batch], dtype=np.int32)
            ms = np.asarray([b[2] for b in batch], dtype=np.float32)
            logits, (xc, z1, h1) = net.forward(xs)
            masked = logits + (1.0 - ms) * -1e9
            masked -= np.max(masked, axis=1, keepdims=True)
            exp_l = np.exp(masked) * ms
            probs = exp_l / np.maximum(np.sum(exp_l, axis=1, keepdims=True), 1e-8)
            d_out = probs
            d_out[np.arange(len(batch)), ys] -= 1.0
            d_out /= len(batch)
            dW2 = h1.T @ d_out
            db2 = np.sum(d_out, axis=0)
            dh1 = d_out @ net.W2.T
            dz1 = dh1 * (z1 > 0)
            dW1 = xc.T @ dz1
            db1 = np.sum(dz1, axis=0)
            net.step_adam((dW1, db1, dW2, db2))
    return net


class BCMLPAgent:
    def __init__(self, net):
        self.net = net

    def select(self, env, obs, mask, explore=False):
        x = np.asarray(env.state_features(obs), dtype=np.float32)
        q, _ = self.net.forward(x[None, :])
        valid = [i for i, ok in enumerate(mask) if ok]
        return max(valid, key=lambda a: float(q[0, a]))


def _eval_agent(agent, split, seed, episodes=120, regime="default"):
    env = g2.AgentGymV2(split=split, seed=seed, regime=regime)
    succ, rets, lats, agy_c, codex_c = 0, [], [], 0, 0
    for _ in range(episodes):
        obs = env.reset(); done = False; tr = 0.0; info = {}
        while not done:
            m = env.action_mask()
            a = agent.select(env, obs, m, explore=False)
            if ACTIONS[a] == "dispatch_agy":
                agy_c += 1
            elif ACTIONS[a] == "dispatch_codex":
                codex_c += 1
            obs, r, done, info = env.step(a)
            tr += r
        succ += int(info["success"])
        rets.append(tr)
        lats.append(info["cost"]["latency_s"])
    return {
        "success_rate": round(succ / episodes, 4),
        "mean_return": round(float(statistics.mean(rets)), 4),
        "mean_latency_s": round(float(statistics.mean(lats)), 3),
        "agy_calls_per_ep": round(agy_c / episodes, 3),
        "codex_calls_per_ep": round(codex_c / episodes, 3),
    }


def _pack(rows):
    return {k: s15._ci95([r[k] for r in rows]) for k in rows[0]}


def _train_q_bc_mlp(trans, seed=0, epochs=25, lr=5e-3, batch_size=64):
    """Calibrated Q-space imitation: regress (s, a) onto discounted Monte-Carlo return G_t."""
    net = s15.PureNumpyMLP(in_dim=14, h_dim=48, out_dim=N_ACT, seed=seed, lr=lr)
    rng = random.Random(seed)
    data = list(trans)
    for _ in range(epochs):
        rng.shuffle(data)
        for i in range(0, len(data), batch_size):
            batch = data[i:i + batch_size]
            xs = np.asarray([b[0] for b in batch], dtype=np.float32)
            as_ = np.asarray([b[1] for b in batch], dtype=np.int32)
            gs = np.asarray([b[2] for b in batch], dtype=np.float32)
            q, (xc, z1, h1) = net.forward(xs)
            idx = np.arange(len(batch))
            err = q[idx, as_] - gs
            d_out = np.zeros_like(q)
            d_out[idx, as_] = np.clip(err, -1.0, 1.0) / len(batch)
            # Mild margin push-down on non-teacher actions so argmax prefers demo actions
            dW2 = h1.T @ d_out
            db2 = np.sum(d_out, axis=0)
            dh1 = d_out @ net.W2.T
            dz1 = dh1 * (z1 > 0)
            dW1 = xc.T @ dz1
            db1 = np.sum(dz1, axis=0)
            net.step_adam((dW1, db1, dW2, db2))
    return net


def run_e016():
    t0 = time.time()
    seeds = (7, 13, 29, 42, 101)
    teacher = s15.HeuristicTeacher()
    t_ft = [_eval_agent(teacher, "final_test", s + 999, 120, "default") for s in seeds]
    t_cf = [_eval_agent(teacher, "final_test", s + 999, 120, "codex_favored") for s in seeds]

    bc_ft, bc_cf = [], []
    ft_rl_ft, ft_rl_cf = [], []
    cal_ft, cal_cf = [], []
    for s in seeds:
        # Collect 600 teacher demos on domain-randomized train (with full MC returns + transitions)
        d_env = g2.AgentGymV2("train", seed=s + 100, domain_randomize=True)
        demos = []
        mc_data = []
        seed_trans = []
        for _ in range(600):
            obs = d_env.reset(); done = False
            ep_steps = []
            while not done:
                x = d_env.state_features(obs)
                m = d_env.action_mask()
                a = teacher.select(d_env, obs, m)
                demos.append((x, a, m))
                nobs, r, done, _ = d_env.step(a)
                nx = d_env.state_features(nobs)
                nm = d_env.action_mask()
                ep_steps.append((x, a, r, nx, nm, float(done)))
                seed_trans.append((x, a, r, nx, nm, float(done)))
                obs = nobs
            G = 0.0
            for x, a, r, _, _, _ in reversed(ep_steps):
                G = r + 0.95 * G
                mc_data.append((x, a, G))

        bc_net = _train_bc_mlp(demos, seed=s, epochs=25, lr=8e-3)
        bc_ag = BCMLPAgent(bc_net)
        bc_ft.append(_eval_agent(bc_ag, "final_test", s + 999, 120, "default"))
        bc_cf.append(_eval_agent(bc_ag, "final_test", s + 999, 120, "codex_favored"))

        # Naive: CE BC-MLP + empty-buffer Double DQN fine-tune
        dqn = s15.DQNAgent(seed=s, double=True, lr=1.2e-3, sync_every=250)
        dqn.q_net.copy_from(bc_net)
        dqn.t_net.copy_from(bc_net)
        dqn.eps = 0.25; dqn.eps_end = 0.04; dqn.eps_decay = 0.996
        rl_env_def = g2.AgentGymV2("train", seed=s + 200, domain_randomize=True, regime="default")
        rl_env_cf = g2.AgentGymV2("train", seed=s + 300, regime="codex_favored")
        for ep in range(1500):
            env = rl_env_cf if ep % 2 == 0 else rl_env_def
            obs = env.reset(); done = False
            while not done:
                x = env.state_features(obs)
                a = dqn.select(env, obs, env.action_mask(), explore=True)
                nobs, r, done, _ = env.step(a)
                dqn.push_and_train(x, a, r, env.state_features(nobs), env.action_mask(), done)
                obs = nobs
            dqn.end_episode()
        ft_rl_ft.append(_eval_agent(dqn, "final_test", s + 999, 120, "default"))
        ft_rl_cf.append(_eval_agent(dqn, "final_test", s + 999, 120, "codex_favored"))

        # Calibrated: Q-space MC return pretrain + pre-seeded replay buffer + low-LR Double DQN fine-tune
        q_init = _train_q_bc_mlp(mc_data, seed=s, epochs=20, lr=5e-3)
        cdqn = s15.DQNAgent(seed=s, double=True, lr=5e-4, sync_every=400)
        cdqn.q_net.copy_from(q_init)
        cdqn.t_net.copy_from(q_init)
        for tr in seed_trans:
            cdqn.buf.append(tr)
        cdqn.eps = 0.15; cdqn.eps_end = 0.03; cdqn.eps_decay = 0.996
        rl_env_def2 = g2.AgentGymV2("train", seed=s + 200, domain_randomize=True, regime="default")
        rl_env_cf2 = g2.AgentGymV2("train", seed=s + 300, regime="codex_favored")
        for ep in range(1500):
            env = rl_env_cf2 if ep % 2 == 0 else rl_env_def2
            obs = env.reset(); done = False
            while not done:
                x = env.state_features(obs)
                a = cdqn.select(env, obs, env.action_mask(), explore=True)
                nobs, r, done, _ = env.step(a)
                cdqn.push_and_train(x, a, r, env.state_features(nobs), env.action_mask(), done)
                obs = nobs
            cdqn.end_episode()
        cal_ft.append(_eval_agent(cdqn, "final_test", s + 999, 120, "default"))
        cal_cf.append(_eval_agent(cdqn, "final_test", s + 999, 120, "codex_favored"))

    report = {
        "elapsed_s": round(time.time() - t0, 2),
        "n_seeds": len(seeds),
        "seeds": list(seeds),
        "hypothesis": "Compare CE BC-MLP vs naive CE->DDQN vs Q-calibrated MC->DDQN (with teacher-seeded replay buffer) on disjoint final_test and shifted codex_favored regimes.",
        "final_test_default": {
            "heuristic_teacher": _pack(t_ft),
            "bc_mlp_only": _pack(bc_ft),
            "bc_ce_plus_ddqn_naive": _pack(ft_rl_ft),
            "bc_q_calibrated_plus_ddqn": _pack(cal_ft),
        },
        "final_test_codex_favored": {
            "heuristic_teacher": _pack(t_cf),
            "bc_mlp_only": _pack(bc_cf),
            "bc_ce_plus_ddqn_naive": _pack(ft_rl_cf),
            "bc_q_calibrated_plus_ddqn": _pack(cal_cf),
        },
    }
    EVALS_DIR.mkdir(parents=True, exist_ok=True)
    (EVALS_DIR / "e016_bc_ddqn_results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    run_e016()
