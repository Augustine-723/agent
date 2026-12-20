"""Versioned task metadata and provider selection for the existing dispatch queue."""
import json
import re

VERSION = 19
ROLES = ("builder", "investigator", "reviewer", "synthesizer")
SKILLS = ("structured-analysis", "paired-research")
EXECUTION_MODES = ("adaptive", "single", "multi-review")
SAFE_MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")
EFFORTS = {
    "codex": ("low", "medium", "high", "xhigh"),
    "agy": ("none", "low", "medium", "high", "xhigh", "max"),
    "claude": ("low", "medium", "high"),
}
ALL_EFFORTS = ("none", "low", "medium", "high", "xhigh", "max")
PREFERENCES = {
    "builder": ("codex", "agy"),
    "investigator": ("agy", "codex"),
    "reviewer": ("agy", "codex"),
    "synthesizer": ("codex", "agy"),
}


def validate_selection(*, agent=None, model=None, effort=None, execution_mode="adaptive", allowed_agents=None):
    if execution_mode not in EXECUTION_MODES:
        raise ValueError("unsupported execution mode")
    if agent is not None and agent != "":
        if allowed_agents is not None and agent not in allowed_agents:
            raise ValueError(f"provider {agent!r} is disabled for this project")
        if agent not in EFFORTS:
            raise ValueError("unsupported provider")
    else:
        agent = None
    if model is not None and model != "":
        if not isinstance(model, str) or not SAFE_MODEL.fullmatch(model):
            raise ValueError("invalid model identifier")
    else:
        model = None
    if effort is not None and effort != "":
        if effort not in ALL_EFFORTS:
            raise ValueError("unsupported reasoning effort")
        if agent and effort not in EFFORTS[agent]:
            raise ValueError(f"effort {effort!r} is not supported by {agent}")
    else:
        effort = None
    return {"agent": agent, "model": model, "effort": effort, "execution_mode": execution_mode}


def cli_model_args(agent, protocol=None, *, peer_default=False):
    """Build explicit CLI flags for model and reasoning effort without fabricating defaults."""
    protocol = protocol or {}
    model = protocol.get("requested_model")
    effort = protocol.get("requested_effort")
    args = []
    if agent == "codex":
        if model:
            args += ["--model", model]
        if effort and effort in EFFORTS["codex"]:
            args += ["-c", "model_reasoning_effort=" + json.dumps(effort)]
    elif agent == "claude":
        args += ["--model", model or "claude-sonnet-5-5-low"]
        if effort and effort in EFFORTS["claude"]:
            args += ["--effort", effort]
    else:
        if model:
            args += ["--model", model]
        elif peer_default:
            args += ["--model", "gemini-4-hydrogen-low"]
        if effort and effort in EFFORTS["agy"]:
            args += ["--effort", effort]
    return args


def metadata(skill, role, *, goal, previous_agent=None, requested_agent=None,
             requested_model=None, requested_effort=None, execution_mode="adaptive"):
    if skill not in SKILLS or role not in ROLES:
        raise ValueError("unsupported skill or dynamic role")
    if not isinstance(goal, str) or not goal.strip() or len(goal) > 1800:
        raise ValueError("a bounded goal is required")
    if execution_mode not in EXECUTION_MODES:
        raise ValueError("unsupported execution mode")
    data = {"version": VERSION, "skill": skill, "role": role, "goal": goal,
            "previous_agent": previous_agent}
    if requested_agent:
        data["requested_agent"] = requested_agent
    if requested_model:
        data["requested_model"] = requested_model
    if requested_effort:
        data["requested_effort"] = requested_effort
    if execution_mode != "adaptive":
        data["execution_mode"] = execution_mode
    return data


def candidates(policy, protocol, *, previous=None):
    if not protocol:
        return sorted(policy, key=lambda agent: agent == previous)
    explicit = protocol.get("requested_agent")
    if explicit:
        # Strict single-agent override if provider is enabled; fallback only in adaptive mode.
        if protocol.get("execution_mode") == "single":
            return [explicit] if explicit in policy else []
        ordered = [explicit] if explicit in policy else []
        return ordered + [a for a in policy if a != explicit]
    preferences = PREFERENCES[protocol["role"]]
    rank = {agent: index for index, agent in enumerate(preferences)}
    return sorted(policy, key=lambda agent: (agent == previous if previous else False, rank.get(agent, len(rank))))


def research_role(iteration, previous_agent):
    return "builder" if iteration == 0 else "investigator" if previous_agent != "agy" else "synthesizer"


def limit(value, *, minimum, maximum, field):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"invalid {field}")
    return value


def distinguish_quota(available, eligible, busy, quota=None):
    if any(available.get(agent) and agent in busy for agent in eligible):
        return "agent busy"
    if eligible and quota and all(quota.get(agent) is False for agent in eligible):
        return "quota exhausted"
    return "no authorized runner currently available"
