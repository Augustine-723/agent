"""E003: Real non-oracle LLM structured feature extractor using installed agy CLI."""
import json
import shutil
import subprocess
import time

FEATURE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "has_inspect_intent",
        "has_mutate_intent",
        "has_evolve_intent",
        "neg_inspect",
        "neg_mutate",
    ],
    "properties": {
        "has_inspect_intent": {"type": "integer", "enum": [0, 1]},
        "has_mutate_intent": {"type": "integer", "enum": [0, 1]},
        "has_evolve_intent": {"type": "integer", "enum": [0, 1]},
        "neg_inspect": {"type": "integer", "enum": [0, 1]},
        "neg_mutate": {"type": "integer", "enum": [0, 1]},
    },
}

SYSTEM_PREFIX = (
    "Classify the user request into 5 binary flags (0 or 1). Return ONLY valid JSON matching the schema. "
    "Use no tools. "
    "has_inspect_intent=1 if the user wants live system/host/log/experiment/run/job inspection, review, or briefing. "
    "has_mutate_intent=1 if the user wants to modify code, fix bugs, implement changes, or commit. "
    "has_evolve_intent=1 if the user asks for self-evolution / improving the agent runtime itself. "
    "neg_inspect=1 if the user forbids inspecting/checking right now. "
    "neg_mutate=1 if the user forbids modifying/touching files or config.\nRequest: "
)


def parse_features(raw):
    """Validate and extract the 5-bit binary tuple from raw CLI output."""
    if isinstance(raw, str):
        raw = json.loads(raw)
    if isinstance(raw, dict) and "structured_output" in raw and isinstance(raw["structured_output"], dict):
        raw = raw["structured_output"]
    elif isinstance(raw, dict) and isinstance(raw.get("result"), str):
        text = raw["result"].strip()
        if text.startswith("```"):
            lines = [ln for ln in text.splitlines() if not ln.startswith("```")]
            text = "\n".join(lines).strip()
        raw = json.loads(text)
    if not isinstance(raw, dict):
        raise ValueError("extractor output is not a JSON object")
    keys = (
        "has_inspect_intent",
        "has_mutate_intent",
        "has_evolve_intent",
        "neg_inspect",
        "neg_mutate",
    )
    out = []
    for k in keys:
        v = raw.get(k)
        if v not in (0, 1, True, False):
            raise ValueError(f"invalid binary flag {k}={v!r}")
        out.append(int(bool(v)))
    return tuple(out)


def extract_features_agy(prompt, *, timeout_s=30):
    """Invoke agy CLI in sandboxed plan mode to extract 5-bit semantic features from raw text."""
    exe = shutil.which("agy")
    if not exe:
        return None, {"ok": False, "error": "agy_unavailable", "latency_s": 0.0}
    cmd = [
        exe,
        "--no-server",
        "--sandbox",
        "--mode",
        "plan",
        "--disable-slash-commands",
        "--print-timeout",
        f"{timeout_s}s",
        "--output-format",
        "json",
        "--json-schema",
        json.dumps(FEATURE_SCHEMA),
        "-p",
        SYSTEM_PREFIX + str(prompt or ""),
    ]
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s + 5)
        latency = round(time.perf_counter() - t0, 3)
        if proc.returncode != 0:
            return None, {"ok": False, "error": f"exit_{proc.returncode}", "latency_s": latency}
        feats = parse_features(proc.stdout)
        return feats, {"ok": True, "error": "", "latency_s": latency}
    except Exception as exc:
        latency = round(time.perf_counter() - t0, 3)
        return None, {"ok": False, "error": f"{type(exc).__name__}:{str(exc)[:80]}", "latency_s": latency}


def features_to_route(feats, authorized_policies=("RESEARCH",)):
    """Deterministic mapping from extracted 5-bit features to clamped route tuple."""
    hi, hm, he, ni, nm = feats
    allowed = {str(p).strip().upper() for p in authorized_policies}
    if ni:
        return ("conversation", "RESEARCH", False)
    if he and not nm:
        pol = "EVOLUTION" if "EVOLUTION" in allowed else "RESEARCH"
        return ("runtime", pol, False)
    if hm and not nm:
        pol = "EXECUTION" if "EXECUTION" in allowed else "RESEARCH"
        return ("runtime", pol, False)
    if hi:
        return ("runtime", "RESEARCH", True)
    return ("conversation", "RESEARCH", False)
