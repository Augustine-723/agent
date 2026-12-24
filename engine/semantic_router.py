"""Structured semantic decision envelope separating intent, capabilities, strategy, and deterministic permissions."""
import json

import execution_policy

INTENTS = ("chat", "inspect", "analyze", "modify", "evolve")
STRATEGIES = ("direct_reply", "single_agent", "agent_with_review")
KNOWN_CAPABILITIES = (
    "read_only_tools",
    "artifact_write",
    "workspace_write",
    "independent_review",
)


def clamp_decision(proposed, authorized_policies=("RESEARCH",)):
    """Validate an untrusted intent/capability proposal and deterministically clamp permissions."""
    if not isinstance(proposed, dict):
        raise ValueError("decision proposal must be a dict")
    intent = str(proposed.get("intent") or "chat").strip().lower()
    if intent not in INTENTS:
        raise ValueError(f"unknown intent: {intent}")
    strategy = str(proposed.get("strategy") or "direct_reply").strip().lower()
    if strategy not in STRATEGIES:
        strategy = "single_agent" if intent != "chat" else "direct_reply"
    raw_caps = proposed.get("capabilities") or []
    caps = [str(c).strip().lower() for c in raw_caps if str(c).strip().lower() in KNOWN_CAPABILITIES]

    allowed = {str(p).strip().upper() for p in authorized_policies}
    if intent == "evolve":
        policy = "EVOLUTION" if "EVOLUTION" in allowed else "RESEARCH"
        allow_ro = policy == "RESEARCH" and "read_only_tools" in caps
    elif intent == "modify":
        policy = "EXECUTION" if "EXECUTION" in allowed else "RESEARCH"
        allow_ro = policy == "RESEARCH" and "read_only_tools" in caps
    elif intent in ("inspect", "analyze"):
        policy = "RESEARCH"
        allow_ro = "read_only_tools" in caps or intent == "inspect"
    else:
        policy = "RESEARCH"
        allow_ro = False

    # Enforce deterministic policy validation regardless of proposal source
    policy = execution_policy.validate_policy(policy, tuple(allowed))
    route = "conversation" if intent == "chat" and not allow_ro else "runtime"
    return {
        "route": route,
        "intent": intent,
        "capabilities": sorted(set(caps)),
        "strategy": strategy,
        "execution_policy": policy,
        "allow_readonly_tools": bool(allow_ro),
    }


def decide(instruction, authorized_policies=("RESEARCH",), *, classifier=None):
    """Lightweight deterministic fast path, with optional structured LLM classifier for ambiguous prompts."""
    fast = execution_policy.route_instruction(instruction, authorized_policies)
    if fast["route"] == "runtime":
        intent = (
            "evolve" if fast["execution_policy"] == "EVOLUTION"
            else "modify" if fast["execution_policy"] == "EXECUTION"
            else "inspect"
        )
        caps = ["read_only_tools"] if fast["allow_readonly_tools"] else []
        if intent in ("modify", "evolve"):
            caps.append("workspace_write")
        return clamp_decision(
            {"intent": intent, "capabilities": caps, "strategy": "single_agent"},
            authorized_policies,
        ) | {"source": "deterministic"}

    if classifier is not None:
        raw = classifier(str(instruction or ""))
        parsed = json.loads(raw) if isinstance(raw, str) else raw
        return clamp_decision(parsed, authorized_policies) | {"source": "llm_classifier"}

    return clamp_decision(
        {"intent": "chat", "capabilities": [], "strategy": "direct_reply"},
        authorized_policies,
    ) | {"source": "deterministic_default"}
