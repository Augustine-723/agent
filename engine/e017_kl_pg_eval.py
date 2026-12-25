"""E017: KL-regularized on-policy PG fine-tuning anchored to BC-MLP prior (vs zero-KL PG, BC-MLP, and HeuristicTeacher)."""
import json
import pathlib
import random
import statistics
import time

import numpy as np

import e008_e015_suite as s15
import e016_bc_ddqn as e16
import real_agent_gym_v2 as g2

ACTIONS = g2.ACTIONS
N_ACT = len(ACTIONS)
EVALS_DIR = pathlib.Path(__file__).resolve().parent.parent / "evals"


def _masked_softmax(logits, mask):
    m = np.asarray(mask, dtype=np.float32)
    z = logits + (1.0 - m) * -1e9
    z -= np.max(z)
    ex = np.exp(z) * m
    return ex / np.maximum(np.sum(ex), 1e-8)


class PolicyAgent:
    def __init__(self, net, seed=0):
        self.net = net
        self.rng = random.Random(seed)

    def select(self, env, obs, mask, explore=False):
        x = np.asarray(env.state_features(obs), dtype=np.float32)
        logits, _ = self.net.forward(x[None, :])
        probs = _masked_softmax(logits[0], mask)
        if not explore:
            valid = [i for i, ok in enumerate(mask) if ok]
            return max(valid, key=lambda a: float(probs[a]))
        r = self.rng.random()
        cdf = 0.0
        for i, p in enumerate(probs):
            cdf += float(p)
            if r <= cdf and mask[i]:
                return i
        return max((i for i, ok in enumerate(mask) if ok), key=lambda a: float(probs[a]))


def _finetune_kl_pg(bc_net, seed, beta_kl=0.15, episodes=1200, lr=1.5e-3, gamma=0.95):
    """On-policy REINFORCE with running-mean baseline and KL penalty to frozen BC prior."""
    net = s15.PureNumpyMLP(in_dim=14, h_dim=48, out_dim=N_ACT, seed=seed, lr=lr)
    net.copy_from(bc_net)
    ref_net = s15.PureNumpyMLP(in_dim=14, h_dim=48, out_dim=N_ACT, seed=seed + 1, lr=lr)
    ref_net.copy_from(bc_net)
    agent = PolicyAgent(net, seed=seed)

    env_def = g2.AgentGymV2("train", seed=seed + 200, domain_randomize=True, regime="default")
    env_cf = g2.AgentGymV2("train", seed=seed + 300, regime="codex_favored")
    ret_hist = []

    for ep in range(episodes):
        env = env_cf if ep % 2 == 0 else env_def
        obs = env.reset()
        traj = []
        done = False
        while not done:
            x = np.asarray(env.state_features(obs), dtype=np.float32)
            m = env.action_mask()
            a = agent.select(env, obs, m, explore=True)
            nobs, r, done, _ = env.step(a)
            traj.append((x, m, a, r))
            obs = nobs

        # Compute discounted returns G_t
        Gs = []
        g = 0.0
        for _, _, _, r in reversed(traj):
            g = r + gamma * g
            Gs.append(g)
        Gs.reverse()
        ret_hist.extend(Gs)
        if len(ret_hist) > 2000:
            ret_hist = ret_hist[-2000:]
        mu = float(np.mean(ret_hist))
        sd = float(np.std(ret_hist)) + 1e-6

        xs = np.asarray([t[0] for t in traj], dtype=np.float32)
        ms = np.asarray([t[1] for t in traj], dtype=np.float32)
        as_ = np.asarray([t[2] for t in traj], dtype=np.int32)
        adv = np.asarray([(G - mu) / sd for G in Gs], dtype=np.float32)

        logits, (xc, z1, h1) = net.forward(xs)
        ref_logits, _ = ref_net.forward(xs)

        T = len(traj)
        d_out = np.zeros_like(logits)
        for t in range(T):
            p = _masked_softmax(logits[t], ms[t])
            p_ref = _masked_softmax(ref_logits[t], ms[t])
            # Policy gradient wrt logits: -(one_hot - p) * adv
            g_pg = p.copy()
            g_pg[as_[t]] -= 1.0
            d_pg = g_pg * adv[t]
            # KL(p || p_ref) gradient wrt logits: p * (log(p/p_ref) - E_p[log(p/p_ref)])
            if beta_kl > 0.0:
                log_ratio = np.where(ms[t] > 0, np.log(np.maximum(p, 1e-8) / np.maximum(p_ref, 1e-8)), 0.0)
                kl_mean = float(np.sum(p * log_ratio))
                d_kl = beta_kl * p * (log_ratio - kl_mean)
            else:
                d_kl = 0.0
            d_out[t] = (d_pg + d_kl) / T

        dW2 = h1.T @ d_out
        db2 = np.sum(d_out, axis=0)
        dh1 = d_out @ net.W2.T
        dz1 = dh1 * (z1 > 0)
        dW1 = xc.T @ dz1
        db1 = np.sum(dz1, axis=0)
        net.step_adam((dW1, db1, dW2, db2))

    return agent


def run_e017():
    t0 = time.time()
    seeds = (7, 13, 29, 42, 101)
    teacher = s15.HeuristicTeacher()
    t_ft = [e16._eval_agent(teacher, "final_test", s + 999, 120, "default") for s in seeds]
    t_cf = [e16._eval_agent(teacher, "final_test", s + 999, 120, "codex_favored") for s in seeds]

    bc_ft, bc_cf = [], []
    pg0_ft, pg0_cf = [], []
    kl_ft, kl_cf = [], []
    saved_net = None

    for s in seeds:
        d_env = g2.AgentGymV2("train", seed=s + 100, domain_randomize=True)
        demos = []
        for _ in range(600):
            obs = d_env.reset(); done = False
            while not done:
                m = d_env.action_mask()
                a = teacher.select(d_env, obs, m)
                demos.append((d_env.state_features(obs), a, m))
                obs, _, done, _ = d_env.step(a)

        bc_net = e16._train_bc_mlp(demos, seed=s, epochs=25, lr=8e-3)
        bc_ag = e16.BCMLPAgent(bc_net)
        bc_ft.append(e16._eval_agent(bc_ag, "final_test", s + 999, 120, "default"))
        bc_cf.append(e16._eval_agent(bc_ag, "final_test", s + 999, 120, "codex_favored"))

        pg0 = _finetune_kl_pg(bc_net, seed=s, beta_kl=0.0, episodes=1200)
        pg0_ft.append(e16._eval_agent(pg0, "final_test", s + 999, 120, "default"))
        pg0_cf.append(e16._eval_agent(pg0, "final_test", s + 999, 120, "codex_favored"))

        kl_ag = _finetune_kl_pg(bc_net, seed=s, beta_kl=0.25, episodes=1200)
        kl_ft.append(e16._eval_agent(kl_ag, "final_test", s + 999, 120, "default"))
        kl_cf.append(e16._eval_agent(kl_ag, "final_test", s + 999, 120, "codex_favored"))
        if s == seeds[0]:
            saved_net = kl_ag.net

    EVALS_DIR.mkdir(parents=True, exist_ok=True)
    if saved_net is not None:
        np.savez(
            EVALS_DIR / "e017_kl_pg_policy.npz",
            W1=saved_net.W1, b1=saved_net.b1, W2=saved_net.W2, b2=saved_net.b2,
        )

    report = {
        "elapsed_s": round(time.time() - t0, 2),
        "n_seeds": len(seeds),
        "seeds": list(seeds),
        "hypothesis": "KL-regularized on-policy PG anchored to BC-MLP prevents the OOD Q-value collapse seen in E016 Double DQN while adapting to codex_favored costs.",
        "final_test_default": {
            "heuristic_teacher": e16._pack(t_ft),
            "bc_mlp_only": e16._pack(bc_ft),
            "pg_zero_kl": e16._pack(pg0_ft),
            "pg_kl_anchored_025": e16._pack(kl_ft),
        },
        "final_test_codex_favored": {
            "heuristic_teacher": e16._pack(t_cf),
            "bc_mlp_only": e16._pack(bc_cf),
            "pg_zero_kl": e16._pack(pg0_cf),
            "pg_kl_anchored_025": e16._pack(kl_cf),
        },
    }
    (EVALS_DIR / "e017_kl_pg_results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    run_e017()
