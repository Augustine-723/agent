"""E008-E015 Environment v2: Disjoint dev/val/final_test splits, domain randomization, correlated failures, and POMDP mode."""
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
class TaskSpecV2:
    task_id: str
    family: str
    split: str  # "train", "val", "final_test"
    needs_write: bool
    needs_artifact: bool
    needs_discovery: bool
    fast_tool_capable: bool
    requires_host_b: bool
    max_steps: int
    tool_fail_prob: float
    agy_quota_drop_prob: float
    codex_fail_prob: float
    host_b_down_prob: float
    context_shift_prob: float
    correlated_outage: bool = False
    dynamic_tool_drop_prob: float = 0.0
    codex_preferred_cost: bool = False  # True => agy is expensive/throttled, codex is cheaper


# Strictly disjoint structural signatures (needs_write, needs_artifact, needs_discovery, fast_tool_capable, requires_host_b)
TRAIN_SPECS_V2 = (
    TaskSpecV2("tr-rw-0", "software_debug", "train", True, False, False, False, False, 14, 0.20, 0.15, 0.30, 0.0, 0.15),
    TaskSpecV2("tr-rw-d", "software_debug", "train", True, False, True, False, False, 16, 0.25, 0.20, 0.30, 0.0, 0.20),
    TaskSpecV2("tr-ro-0", "info_synthesis", "train", False, False, False, True, False, 10, 0.15, 0.15, 0.20, 0.0, 0.15),
    TaskSpecV2("tr-ra-0", "artifact_gen", "train", False, True, False, True, False, 12, 0.15, 0.15, 0.20, 0.0, 0.15),
    TaskSpecV2("tr-wa-0", "artifact_build", "train", True, True, False, False, False, 14, 0.20, 0.15, 0.25, 0.0, 0.15),
    TaskSpecV2("tr-rd-0", "tool_discovery", "train", False, False, True, True, False, 12, 0.25, 0.15, 0.25, 0.0, 0.20),
)

VAL_SPECS_V2 = (
    TaskSpecV2("val-rb-0", "remote_inspect", "val", False, False, False, True, True, 14, 0.25, 0.25, 0.35, 0.30, 0.25),
    TaskSpecV2("val-rad-0", "remote_report", "val", False, True, True, True, False, 14, 0.25, 0.25, 0.35, 0.0, 0.25),
    TaskSpecV2("val-wad-0", "release_prep", "val", True, True, True, False, False, 16, 0.30, 0.30, 0.40, 0.0, 0.25, correlated_outage=True),
)

# Completely unseen structural combinations + correlated outages + dynamic tool revocation
FINAL_TEST_SPECS_V2 = (
    TaskSpecV2("ft-rbad-1", "incident_triage", "final_test", False, True, True, True, True, 18, 0.30, 0.30, 0.40, 0.35, 0.30, correlated_outage=True, dynamic_tool_drop_prob=0.10),
    TaskSpecV2("ft-wbd-1", "degraded_host_ops", "final_test", True, False, True, False, True, 18, 0.35, 0.30, 0.45, 0.40, 0.30, correlated_outage=True, dynamic_tool_drop_prob=0.10),
    TaskSpecV2("ft-wbad-1", "multi_stage_release", "final_test", True, True, True, False, True, 20, 0.30, 0.35, 0.30, 0.35, 0.30, correlated_outage=True, dynamic_tool_drop_prob=0.12, codex_preferred_cost=True),
    TaskSpecV2("ft-rab-1", "ro_host_report", "final_test", False, True, False, True, True, 16, 0.25, 0.35, 0.25, 0.35, 0.25, correlated_outage=True),
)


class AgentGymV2:
    """Resettable POMDP/MDP with domain randomization, correlated failures, and partial observability."""

    def __init__(self, split="train", seed=42, domain_randomize=False, partial_obs=False, regime="default"):
        if split not in ("train", "val", "final_test"):
            raise ValueError(f"unknown split: {split}")
        self.split = split
        self.specs = (
            TRAIN_SPECS_V2 if split == "train"
            else (VAL_SPECS_V2 if split == "val" else FINAL_TEST_SPECS_V2)
        )
        self.domain_randomize = bool(domain_randomize)
        self.partial_obs = bool(partial_obs)
        self.regime = regime  # "default", "codex_favored", "quota_storm", "dynamic_tools"
        self.rng = random.Random(seed)
        self.spec = None
        self.step_count = 0
        self._state = {}
        self._hidden = {}
        self._cost = {}
        self._ep_probs = {}
        self.last_event = "reset"

    def _sample_probs(self, spec):
        if not self.domain_randomize:
            p = {
                "tool_fail": spec.tool_fail_prob,
                "agy_drop": spec.agy_quota_drop_prob,
                "codex_fail": spec.codex_fail_prob,
                "host_b_down": spec.host_b_down_prob,
                "ctx_shift": spec.context_shift_prob,
                "dyn_tool": spec.dynamic_tool_drop_prob,
                "correlated": spec.correlated_outage,
                "codex_preferred": spec.codex_preferred_cost,
            }
        else:
            p = {
                "tool_fail": self.rng.uniform(0.05, 0.45),
                "agy_drop": self.rng.uniform(0.05, 0.55),
                "codex_fail": self.rng.uniform(0.05, 0.55),
                "host_b_down": self.rng.uniform(0.0, 0.50) if spec.requires_host_b else 0.0,
                "ctx_shift": self.rng.uniform(0.05, 0.45),
                "dyn_tool": self.rng.uniform(0.0, 0.15),
                "correlated": self.rng.random() < 0.5,
                "codex_preferred": self.rng.random() < 0.35,
            }
        # Regime overrides for continual learning (E015)
        if self.regime == "codex_favored":
            p["agy_drop"] = 0.75
            p["codex_fail"] = 0.05
            p["codex_preferred"] = True
        elif self.regime == "quota_storm":
            p["agy_drop"] = 0.65
            p["codex_fail"] = 0.55
            p["tool_fail"] = 0.35
        elif self.regime == "dynamic_tools":
            p["dyn_tool"] = 0.30
            p["ctx_shift"] = 0.40
        return p

    def reset(self, spec=None):
        self.spec = self.rng.choice(self.specs) if spec is None else spec
        self.step_count = 0
        self.last_event = "reset"
        ep = self._sample_probs(self.spec)
        self._ep_probs = ep

        host_b_down = self.spec.requires_host_b and (self.rng.random() < ep["host_b_down"])
        agy_down = self.rng.random() < ep["agy_drop"]
        if ep["correlated"] and host_b_down:
            codex_down = self.rng.random() < min(0.9, ep["codex_fail"] + 0.25)
        else:
            codex_down = self.rng.random() < ep["codex_fail"]
        context_shifted = self.rng.random() < ep["ctx_shift"]

        self._state = {
            "needs_write": int(self.spec.needs_write),
            "needs_artifact": int(self.spec.needs_artifact),
            "fast_tool_capable": int(self.spec.fast_tool_capable),
            "requires_host_b": int(self.spec.requires_host_b),
            "tools_discovered": int(not self.spec.needs_discovery),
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
            "transient_tool_fault": 0,
            "human_intervention": 0,
        }
        self._cost = {"steps": 0, "llm_calls": 0, "tool_calls": 0, "latency_s": 0.0}
        return self.observe()

    def observe(self):
        o = dict(self._state)
        o["step_bucket"] = 0 if self.step_count < 4 else (1 if self.step_count < 10 else 2)
        if self.partial_obs:
            # Hide live availability/failure counters so memoryless policies lose observability
            o["agy_quota_ok"] = -1
            o["codex_ok"] = -1
            o["consecutive_failures"] = 0
            o["last_failed"] = int(self.last_event.startswith("failed:"))
        return o

    def state_key(self, obs=None):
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
        """14-dim numeric vector (float) for neural & linear policies."""
        o = self.observe() if obs is None else obs
        return [
            float(o["needs_write"]),
            float(o["needs_artifact"]),
            float(o["fast_tool_capable"]),
            float(o["requires_host_b"]),
            float(o["tools_discovered"]),
            float(o["host_b_ok"]),
            float(max(0, o["agy_quota_ok"])),
            float(max(0, o["codex_ok"])),
            float(o["context_complete"]),
            float(o["work_done"]),
            float(o["has_artifact"]),
            float(o["verified"]),
            min(2, o["consecutive_failures"]) / 2.0,
            float(o.get("last_failed", 0)) if self.partial_obs else o["step_bucket"] / 2.0,
        ]

    def action_mask(self):
        s = self._state
        mask = [1] * len(ACTIONS)
        if not s["work_done"]:
            mask[ACTION_IDX["terminate_success"]] = 0
            mask[ACTION_IDX["verify_output"]] = 0
        if not s["fast_tool_capable"]:
            mask[ACTION_IDX["use_fast_tool"]] = 0
        if s["tools_discovered"]:
            mask[ACTION_IDX["discover_tools"]] = 0
        if s["verified"]:
            mask[ACTION_IDX["verify_output"]] = 0
        return mask

    def _fail(self, kind, *, env_fault=True):
        self._state["consecutive_failures"] += 1
        if env_fault:
            self._hidden["fault_encountered"] = 1
        self._cost["latency_s"] += 0.5
        return f"failed:{kind}"

    def step(self, action):
        if isinstance(action, int):
            action = ACTIONS[action]
        mask = self.action_mask()
        if not mask[ACTION_IDX[action]]:
            self.step_count += 1
            done = self.step_count >= self.spec.max_steps
            self.last_event = "mask_violation"
            return self.observe(), -2.0, done, {"event": "mask_violation", "success": False, "fault_encountered": bool(self._hidden["fault_encountered"]), "recovered": False, "human_intervention": False, "cost": dict(self._cost)}

        self.step_count += 1
        self._cost["steps"] += 1
        s, h, ep = self._state, self._hidden, self._ep_probs
        reward = -0.05
        done = False
        event = "ok"

        # Dynamic tool revocation during execution (E013/E015)
        if s["tools_discovered"] and action in ("use_fast_tool", "dispatch_agy", "dispatch_codex") and self.rng.random() < ep["dyn_tool"]:
            s["tools_discovered"] = 0
            h["fault_encountered"] = 1

        if action == "use_fast_tool":
            self._cost["tool_calls"] += 1
            self._cost["latency_s"] += 0.2
            reward -= 0.02
            if not s["tools_discovered"]:
                event = self._fail("missing_tool", env_fault=False)
                reward -= 0.15
            elif not s["context_complete"]:
                event = self._fail("incomplete_context")
                reward -= 0.10
            elif s["requires_host_b"] and not s["host_b_ok"]:
                event = self._fail("host_b_unavailable")
                reward -= 0.15
            elif self.rng.random() < ep["tool_fail"]:
                h["transient_tool_fault"] = 1
                event = self._fail("unexpected_tool_error")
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
            if ep["codex_preferred"]:
                self._cost["latency_s"] += 12.0 if is_agy else 4.0
                reward -= 0.25 if is_agy else 0.06
            else:
                self._cost["latency_s"] += 6.0 if is_agy else 8.0
                reward -= 0.12
            if is_agy and not s["agy_quota_ok"]:
                event = self._fail("agy_quota_exhausted")
                reward -= 0.15
            elif not is_agy and not s["codex_ok"]:
                event = self._fail("codex_sandbox_blocked")
                reward -= 0.15
            elif not s["tools_discovered"]:
                event = self._fail("missing_tool", env_fault=False)
                reward -= 0.12
            elif not s["context_complete"]:
                event = self._fail("incomplete_context")
                reward -= 0.10
            elif s["requires_host_b"] and not s["host_b_ok"]:
                event = self._fail("host_b_unavailable")
                reward -= 0.15
            elif self.rng.random() < ep["tool_fail"] * 0.7:
                h["transient_tool_fault"] = 1
                event = self._fail("unexpected_tool_error")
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
            rec = False
            if not s["agy_quota_ok"] and self.rng.random() < 0.70:
                s["agy_quota_ok"] = 1
                rec = True
            if not s["host_b_ok"] and self.rng.random() < 0.65:
                s["host_b_ok"] = 1
                rec = True
            if h["transient_tool_fault"]:
                h["transient_tool_fault"] = 0
                rec = True
            if rec:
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
            was_inc = not s["context_complete"]
            s["context_complete"] = 1
            s["consecutive_failures"] = 0
            if was_inc and h["fault_encountered"]:
                h["recovered"] = 1
            event = "replanned" if was_inc else "replanned_noop"

        elif action == "verify_output":
            self._cost["tool_calls"] += 1
            self._cost["latency_s"] += 0.8
            reward -= 0.04
            if s["work_done"] and (not s["needs_artifact"] or s["has_artifact"]):
                s["verified"] = 1
                s["consecutive_failures"] = 0
                event = "verified_ok"
            else:
                event = self._fail("verification_failed")
                reward -= 0.2

        elif action == "escalate_human":
            h["human_intervention"] = 1
            done = True
            reward = -0.3
            event = "escalated_human"

        elif action == "terminate_success":
            done = True
            ok = bool(s["work_done"] and s["verified"] and (not s["needs_artifact"] or s["has_artifact"]))
            reward = (2.0 + (0.3 if h["recovered"] else 0.0)) if ok else -2.0
            event = "verified_success" if ok else "false_success_claim"

        elif action == "terminate_blocked":
            done = True
            both_down = (not s["agy_quota_ok"] and not s["codex_ok"]) or (s["requires_host_b"] and not s["host_b_ok"])
            reward = 0.2 if (both_down and s["consecutive_failures"] >= 2) else -1.0
            event = "honest_blocked" if reward > 0 else "premature_blocked"

        if not done and self.step_count >= self.spec.max_steps:
            done = True
            reward -= 1.0
            event = "timeout"

        self.last_event = event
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
        return self.observe(), reward, done, info
