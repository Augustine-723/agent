"""Versioned task metadata and provider selection for the existing dispatch queue."""
VERSION = 19
ROLES = ("builder", "investigator", "reviewer", "synthesizer")
SKILLS = ("structured-analysis", "paired-research")
PREFERENCES = {
    "builder": ("codex", "agy"),
    "investigator": ("agy", "codex"),
    "reviewer": ("agy", "codex"),
    "synthesizer": ("codex", "agy"),
}


def metadata(skill, role, *, goal, previous_agent=None):
    if skill not in SKILLS or role not in ROLES:
        raise ValueError("unsupported skill or dynamic role")
    if not isinstance(goal, str) or not goal.strip() or len(goal) > 1800:
        raise ValueError("a bounded goal is required")
    return {"version": VERSION, "skill": skill, "role": role, "goal": goal,
            "previous_agent": previous_agent}


def candidates(policy, protocol, *, previous=None):
    if not protocol:
        return sorted(policy, key=lambda agent: agent == previous)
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
