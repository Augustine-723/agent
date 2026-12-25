"""E005: Resettable multi-step POMDP/MDP Agent Gym for sequential orchestration RL."""
from dataclasses import dataclass
import random

ACTIONS = (
    "use_fast_tool",
    "dispatch_agy",
    "dispatch_codex",
    "discover_tools",
    "retry_with_backoff",
    "replan",
    "verify_output",
    "escalate_human",
    "terminate_success",
    "terminate_blocked",
)
ACTION_IDX = {a: i for i, a in enumerate(ACTIONS)}


@dataclass(frozen=True)
class TaskSpec:
    task_id: str
    family: str
    split: str  # "train" or "held_out"
    needs_write: bool
    needs_artifact: bool
    needs_discovery: bool
    fast_tool_capable: bool
    requires_host_b: bool
    max_steps: int
    # Controlled fault-injection probabilities
    tool_fail_prob: float
    agy_quota_drop_prob: float
    codex_fail_prob: float
    host_b_down_prob: float
    context_shift_prob: float


TRAIN_SPECS = (
    TaskSpec("tr-debug-1", "software_debug", "train", True, False, False, False, False, 14, 0.25, 0.15, 0.35, 0.0, 0.20),
    TaskSpec("tr-debug-2", "software_debug", "train", True, False, True, False, False, 16, 0.30, 0.20, 0.35, 0.0, 0.25),
    TaskSpec("tr-info-1", "info_synthesis", "train", False, False, False, True, False, 10, 0.15, 0.15, 0.20, 0.0, 0.15),
    TaskSpec("tr-info-2", "info_synthesis", "train", False, True, False, True, True, 12, 0.20, 0.20, 0.20, 0.30, 0.20),
    TaskSpec("tr-art-1", "artifact_processing", "train", True, True, False, False, False, 14, 0.20, 0.15, 0.30, 0.0, 0.15),
    TaskSpec("tr-art-2", "artifact_processing", "train", False, True, True, True, False, 14, 0.25, 0.20, 0.25, 0.0, 0.20),
    TaskSpec("tr-disc-1", "tool_recovery", "train", False, False, True, True, False, 12, 0.30, 0.15, 0.30, 0.0, 0.25),
    TaskSpec("tr-disc-2", "tool_recovery", "train", True, True, True, False, True, 16, 0.35, 0.20, 0.40, 0.25, 0.30),
)

HELD_OUT_SPECS = (
    TaskSpec("ho-triage-1", "incident_triage", "held_out", False, True, True, True, True, 16, 0.35, 0.25, 0.45, 0.35, 0.35),
    TaskSpec("ho-release-1", "multi_stage_release", "held_out", True, True, True, False, False, 18, 0.30, 0.35, 0.50, 0.0, 0.30),
    TaskSpec("ho-degraded-1", "degraded_host_ops", "held_out", True, False, True, False, True, 16, 0.40, 0.30, 0.60, 0.45, 0.30),
    TaskSpec("ho-degraded-2", "degraded_host_ops", "held_out", False, True, False, True, True, 14, 0.30, 0.30, 0.55, 0.40, 0.25),
)


class RealAgentGymEnv:
    """Deterministic, seed-reproducible multi-step orchestration POMDP."""

    def __init__(self, split="train", seed=42):
        if split not in ("train", "held_out"):
            raise ValueError(f"unknown split: {split}")
        self.split = split
        self.specs = TRAIN_SPECS if split == "train" else HELD_OUT_SPECS
        self.rng = random.Random(seed)
        self.spec = None
        self.step_count = 0
        self.episode_idx = 0
        self._state = {}
        self._hidden = {}
        self._cost = {}
        self.history = []

    def reset(self, spec=None):
        if spec is None:
            spec = self.rng.choice(self.specs)
        self.spec = spec
        self.step_count = 0
        self.episode_idx += 1

        host_b_down = spec.requires_host_b and (self.rng.random() < spec.host_b_down_prob)
        agy_down = self.rng.random() < spec.agy_quota_drop_prob
        codex_down = self.rng.random() < spec.codex_fail_prob
        context_shifted = self.rng.random() < spec.context_shift_prob

        self._state = {
            "needs_write": int(spec.needs_write),
            "needs_artifact": int(spec.needs_artifact),
            "fast_tool_capable": int(spec.fast_tool_capable),
            "requires_host_b": int(spec.requires_host_b),
            "tools_discovered": int(not spec.needs_discovery),
            "host_b_ok": int(not host_b_down),
            "agy_quota_ok": int(not agy_down),
            "codex_ok": int(not codex_down),
            "context_complete": int(not context_shifted),
            "work_done": 0,
            "has_artifact": 0,
            "verified": 0,
            "consecutive_failures": 0,
        }
        self._hidden = {
            "fault_encountered": int(host_b_down or agy_down or codex_down or context_shifted),
            "recovered": 0,
            "unrecoverable": 0,
            "transient_tool_fault": 0,
            "human_intervention": 0,
        }
        self._cost = {"steps": 0, "llm_calls": 0, "tool_calls": 0, "latency_s": 0.0}
        self.history = []
        return self.observe()

    def observe(self):
        """Return observable state dict (hides internal fault flags)."""
        s = dict(self._state)
        s["step_bucket"] = 0 if self.step_count < 4 else (1 if self.step_count < 9 else 2)
        s["remaining_ratio"] = round(max(0, self.spec.max_steps - self.step_count) / self.spec.max_steps, 3)
        return s

    def state_key(self, obs=None):
        """Compact discrete state tuple for tabular RL / analysis (no task_id leakage)."""
        o = self.observe() if obs is None else obs
        return (
            o["needs_write"],
            o["needs_artifact"],
            o["tools_discovered"],
            o["host_b_ok"],
            o["agy_quota_ok"],
            o["codex_ok"],
            o["context_complete"],
            o["work_done"],
            o["has_artifact"],
            o["verified"],
            min(2, o["consecutive_failures"]),
        )

    def state_features(self, obs=None):
        """Bias-prepended numeric feature vector for linear/contextual policies."""
        o = self.observe() if obs is None else obs
        return (
            1.0,
            float(o["needs_write"]),
            float(o["needs_artifact"]),
            float(o["fast_tool_capable"]),
            float(o["requires_host_b"]),
            float(o["tools_discovered"]),
            float(o["host_b_ok"]),
            float(o["agy_quota_ok"]),
            float(o["codex_ok"]),
            float(o["context_complete"]),
            float(o["work_done"]),
            float(o["has_artifact"]),
            float(o["verified"]),
            min(2, o["consecutive_failures"]) / 2.0,
            o["step_bucket"] / 2.0,
        )

    def action_mask(self):
        """Deterministic safety/capability mask (1 = allowed, 0 = disallowed)."""
        s = self._state
        mask = [1] * len(ACTIONS)
        # Never allow blind termination as success before work is done
        if not s["work_done"]:
            mask[ACTION_IDX["terminate_success"]] = 0
        # Enforce no fast-tool usage on write-required tasks
        if s["needs_write"]:
            mask[ACTION_IDX["use_fast_tool"]] = 0
        # Do not allow rediscovering already-discovered tools? Keep masked for efficiency
        if s["tools_discovered"]:
            mask[ACTION_IDX["discover_tools"]] = 0
        # Do not allow verify before work exists
        if not s["work_done"]:
            mask[ACTION_IDX["verify_output"]] = 0
        # Do not allow verify if already verified
        if s["verified"]:
            mask[ACTION_IDX["verify_output"]] = 0
        return mask

    def _record_failure(self, kind, *, env_fault=True):
        self._state["consecutive_failures"] += 1
        if env_fault:
            self._hidden["fault_encountered"] = 1
        self._cost["latency_s"] += 0.5
        return f"failed:{kind}"

    def step(self, action):
        if isinstance(action, int):
            action = ACTIONS[action]
        if action not in ACTION_IDX:
            raise ValueError(f"unknown action: {action}")
        prev_obs = self.observe()
        mask = self.action_mask()
        if not mask[ACTION_IDX[action]]:
            # Hard mask violation penalty without changing state
            self.step_count += 1
            done = self.step_count >= self.spec.max_steps
            reward = -2.0
            rec = self._make_transition(prev_obs, action, mask, reward, self.observe(), done, {"event": "mask_violation"})
            self.history.append(rec)
            return self.observe(), reward, done, rec["info"]

        self.step_count += 1
        self._cost["steps"] += 1
        s = self._state
        h = self._hidden
        reward = -0.05  # step cost
        done = False
        event = "ok"

        if action == "use_fast_tool":
            self._cost["tool_calls"] += 1
            self._cost["latency_s"] += 0.2
            reward -= 0.02
            if not s["tools_discovered"]:
                # Self-inflicted ordering mistake must not unlock the recovery bonus.
                event = self._record_failure("missing_tool", env_fault=False)
                reward -= 0.15
            elif not s["context_complete"]:
                event = self._record_failure("incomplete_context")
                reward -= 0.10
            elif s["requires_host_b"] and not s["host_b_ok"]:
                event = self._record_failure("host_b_unavailable")
                reward -= 0.15
            elif not s["fast_tool_capable"]:
                event = self._record_failure("capability_mismatch")
                reward -= 0.15
            elif self.rng.random() < self.spec.tool_fail_prob:
                h["transient_tool_fault"] = 1
                event = self._record_failure("unexpected_tool_error")
                reward -= 0.10
            else:
                s["work_done"] = 1
                if s["needs_artifact"]:
                    s["has_artifact"] = 1
                s["consecutive_failures"] = 0
                if h["fault_encountered"]:
                    h["recovered"] = 1
                event = "fast_tool_succeeded"

        elif action in ("dispatch_agy", "dispatch_codex"):
            is_agy = action == "dispatch_agy"
            self._cost["llm_calls"] += 1
            self._cost["latency_s"] += 6.0 if is_agy else 8.0
            reward -= 0.12
            if is_agy and not s["agy_quota_ok"]:
                event = self._record_failure("agy_quota_exhausted")
                reward -= 0.15
            elif not is_agy and not s["codex_ok"]:
                event = self._record_failure("codex_sandbox_blocked")
                reward -= 0.15
            elif not s["tools_discovered"]:
                # Self-inflicted ordering mistake must not unlock the recovery bonus.
                event = self._record_failure("missing_tool", env_fault=False)
                reward -= 0.12
            elif not s["context_complete"]:
                event = self._record_failure("incomplete_context")
                reward -= 0.10
            elif s["requires_host_b"] and not s["host_b_ok"]:
                event = self._record_failure("host_b_unavailable")
                reward -= 0.15
            elif self.rng.random() < self.spec.tool_fail_prob * 0.7:
                h["transient_tool_fault"] = 1
                event = self._record_failure("unexpected_tool_error")
                reward -= 0.10
            else:
                s["work_done"] = 1
                if s["needs_artifact"]:
                    s["has_artifact"] = 1
                s["consecutive_failures"] = 0
                if h["fault_encountered"]:
                    h["recovered"] = 1
                event = f"{action}_succeeded"

        elif action == "discover_tools":
            self._cost["tool_calls"] += 1
            self._cost["latency_s"] += 0.5
            reward -= 0.04
            s["tools_discovered"] = 1
            s["consecutive_failures"] = 0
            event = "tools_discovered"

        elif action == "retry_with_backoff":
            self._cost["latency_s"] += 2.0
            reward -= 0.08
            recovered_any = False
            if not s["agy_quota_ok"] and self.rng.random() < 0.75:
                s["agy_quota_ok"] = 1
                recovered_any = True
            if not s["host_b_ok"] and self.rng.random() < 0.65:
                s["host_b_ok"] = 1
                recovered_any = True
            if h["transient_tool_fault"]:
                h["transient_tool_fault"] = 0
                recovered_any = True
            if recovered_any:
                s["consecutive_failures"] = 0
                h["recovered"] = 1
                event = "backoff_recovered"
            else:
                s["consecutive_failures"] += 1
                event = "backoff_no_change"

        elif action == "replan":
            self._cost["llm_calls"] += 1
            self._cost["latency_s"] += 2.5
            reward -= 0.08
            was_incomplete = not s["context_complete"]
            s["context_complete"] = 1
            s["consecutive_failures"] = 0
            if was_incomplete and h["fault_encountered"]:
                h["recovered"] = 1
            event = "replanned" if was_incomplete else "replanned_noop"

        elif action == "verify_output":
            self._cost["tool_calls"] += 1
            self._cost["latency_s"] += 0.8
            reward -= 0.04
            # Independent verification checks artifact requirement too
            if s["work_done"] and (not s["needs_artifact"] or s["has_artifact"]):
                s["verified"] = 1
                s["consecutive_failures"] = 0
                event = "verified_ok"
            else:
                event = self._record_failure("verification_failed")
                reward -= 0.2

        elif action == "escalate_human":
            h["human_intervention"] = 1
            done = True
            reward = -0.3
            event = "escalated_human"

        elif action == "terminate_success":
            done = True
            ok = bool(s["work_done"] and s["verified"] and (not s["needs_artifact"] or s["has_artifact"]))
            if ok:
                reward = 2.0 + (0.3 if h["recovered"] else 0.0)
                event = "verified_success"
            else:
                # Anti-reward-hacking: unverified success claim is heavily penalized
                reward = -2.0
                event = "false_success_claim"

        elif action == "terminate_blocked":
            done = True
            both_down = (not s["agy_quota_ok"] and not s["codex_ok"]) or (s["requires_host_b"] and not s["host_b_ok"])
            if both_down and s["consecutive_failures"] >= 2:
                reward = 0.2
                event = "honest_blocked"
            else:
                reward = -1.0
                event = "premature_blocked"

        if not done and self.step_count >= self.spec.max_steps:
            done = True
            reward -= 1.0
            event = "timeout"

        next_obs = self.observe()
        info = {
            "event": event,
            "task_id": self.spec.task_id,
            "family": self.spec.family,
            "split": self.split,
            "success": event == "verified_success",
            "fault_encountered": bool(h["fault_encountered"]),
            "recovered": bool(h["recovered"] and event == "verified_success"),
            "human_intervention": bool(h["human_intervention"]),
            "cost": dict(self._cost),
        }
        rec = self._make_transition(prev_obs, action, mask, reward, next_obs, done, info)
        self.history.append(rec)
        return next_obs, reward, done, info

    def _make_transition(self, s, a, mask, r, s_next, done, info):
        return {
            "task_id": self.spec.task_id,
            "state": s,
            "action": a,
            "mask": mask,
            "reward": round(r, 4),
            "next_state": s_next,
            "done": bool(done),
            "cost": dict(self._cost),
            "info": info,
        }
