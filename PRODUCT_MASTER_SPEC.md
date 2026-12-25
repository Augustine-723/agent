# DuoAI — Canonical Product Master Spec

> **Status:** Active development on `feat/semantic-decision-core` (isolated).  
> **Production:** Frozen at `release/duo-autonomy-rc1 @ 22685a4` (`duo-engine.service` on `:18747`, `duo-scheduler.timer` 60s, `duo-luna.timer` 60s).  
> **Operating Principles:** See [AUTONOMOUS_RESEARCH_PRINCIPLES.md](AUTONOMOUS_RESEARCH_PRINCIPLES.md).

## 1. Approved Product Decisions (ADR Summary)
- **ADR-001 (Identity):** Hybrid Autonomous Intelligence — one unified personal agent; dynamically activates models, tools, or multi-agent teams internally.
- **ADR-002 (Autonomy):** Goal-driven bounded autonomy; dormant when no meaningful work exists.
- **ADR-003 (Intelligence):** Adaptive Cognitive Architecture combining deterministic policies, LLM reasoning, memory, planning, optional RL, and delegation. Learned policies are **not** promoted until they beat the strongest heuristic baseline on independent real-world evidence.
- **ADR-004 (Memory):** Hierarchical Adaptive Memory (working, episodic, project, semantic, procedural) reusing `memory14`, `shared_memory14`, and `sync114`.
- **ADR-005 (Self-Evolution):** Controlled Self-Evolution in isolated worktrees now; production deploys, privilege expansion, destructive actions, and new spending require explicit owner approval.
- **ADR-006 (Discord Companion):** Extend existing `duo-luna` Discord channel (`1583090422375252018`) into a secure, owner-authenticated bidirectional interface to the **same** `runtime19` / `dispatch17` runtime — no separate agent system, no arbitrary shell access.

## 2. Capability Matrix (Verified State)

| Capability | Existing Module(s) | Status | Gap / Next Action |
|---|---|---|---|
| Unified Conversation & Project UI | `engine/ui19.js`, `engine/Duo.py` | **LIVE** (`22685a4`) | Maintain stability; max 3 primary attention items |
| Intent Routing & Authorization | `engine/execution_policy.py`, `engine/semantic_router.py` | **DEV** (`feat/semantic-decision-core`) | Wire balanced hybrid fast-path + LLM fallback into release candidate when ready |
| Autonomous Task Runtime & Queue | `engine/runtime19.py`, `engine/dispatch17.py`, `engine/scheduler15.py` | **LIVE** (`22685a4`) | Continue collecting real `dispatch17` traces (currently `n=6`) |
| Dynamic Capability & Model Control | `runtime19.discover_models`, `adapters17.py` | **LIVE** | Codex sandbox blocked by host AppArmor userns (`RTM_NEWADDR`); use `agy` failover |
| Hierarchical Memory & Continuity | `engine/memory14.py`, `engine/shared_memory14.py`, `engine/sync114.py` | **LIVE** | Link episodic `experience_ledger` records to procedural skill extraction |
| Evidence-Based Verification & Artifacts | `runtime19.register_deliverable`, `execution_policy.classify_outcome` | **LIVE** | Keep strict SHA-256 + canonical path + secret-filename exclusion |
| Sequential RL & Generalization Research | `real_agent_gym_v2.py`, `e008_e015_suite.py`, `e016_bc_ddqn.py`, `e017_kl_pg_eval.py` | **RESEARCH ONLY** | Heuristic (`0.955–0.968`) > KL-PG (`0.683`) > Tabular Q (`0.487`); **do not promote** |
| Discord Companion (One-Way Notifier) | `DuoAI-dev/integrations/luna_timer.py` (`duo-luna.timer`) | **LIVE** (blocked/error only) | Currently one-way; uses `~/midnight-luna/.env` |
| Discord Companion (Bidirectional Secure) | `engine/discord_companion.py` | **NEW (THIS MILESTONE)** | Needs owner Discord user ID + signing secret env var for live bot wiring |

## 3. Smallest One-Time Owner Setup (for Live Bidirectional Discord)
1. Set `DUO_OWNER_DISCORD_ID` (your numeric Discord user ID) in the bot environment (never commit to git).
2. Set `DUO_DISCORD_APPROVAL_SECRET` (random 32+ byte hex secret) in the bot environment.
3. Confirm `DUO_LUNA_CHANNEL_ID` (`1583090422375252018`) is a private owner-only channel.
4. Authorize restarting/mounting the bidirectional Discord handler when ready.

## 4. Product Experience — Permanent Development Objective
DuoAI must feel like an intelligent personal assistant across Web and Discord, not an engineering control panel:
- Match the user's language (Traditional Chinese / English), terminology, and technical level.
- Hide internal task IDs, model routing, project scope slugs (`system-inspection`), and raw uppercase states by default (progressive disclosure; keep exact IDs available for explicit control/debugging).
- Acknowledge immediately with understandable progress and deliver verified conclusions + usable artifacts automatically without manual polling.
- Prioritize at most three primary attention targets; explain failures plainly and recover autonomously when safe.
- Product experience is a permanent acceptance criterion alongside intelligence, reliability, safety, and autonomous execution.

## 5. Multi-Model Collaborative Intelligence
DuoAI preserves and reuses the existing receipt-driven peer-review and discussion architecture (`engine/peer181.py`, `engine/director18.py`, `engine/agent_protocol19.py`, `engine/adapters17.py`, `engine/arena14.py`).
- **Core capability, not mere fallback:** Simple requests stay on a single fast path; complex, ambiguous, high-risk, or disputed goals autonomously activate cross-model reasoning, criticism, assumption-challenging, and synthesis across GPT (`codex`), Gemini (`agy`), and Claude (`claude`, when useful and available).
- **Available providers verified live (`runtime19.discover_models(True)`):** `codex` (installed; sandboxed write currently constrained by host AppArmor `RTM_NEWADDR`), `agy` (17 Gemini models), `claude` (6 Claude 5.5 models).
- **Hard verification invariant:** Agreement between models **never** substitutes for objective verification (tests, live tool receipts, SHA-256 artifact checks, or independent environment probes).
- **Quota & context:** Share structured context across participating models, respect provider quotas/manual disables, and checkpoint on exhaustion.

## 6. Opportunistic Dual-Host Resource Orchestration
- **Host A (Ubuntu, RTX 2060 SUPER):** Always-on controller.
- **Host B (Windows/WSL, RTX 4060):** Owner's daily-use computer and opportunistic worker; **never** force wake-up, require manual host selection, or contend with interactive/gaming workloads.
- **Readiness before placement:** Reuse `dual_host15.py` locks/fencing; check **actual worker readiness inside WSL** (not just Windows ping) and respect GPU utilization headroom via `engine/opportunistic_host.py` before placing work on Host B.
- **Graceful fallback & rediscovery:** If Host B is offline, WSL unavailable, or busy (e.g., gaming/high GPU util), continue on Host A, checkpoint, or reschedule with bounded backoff; automatically rediscover Host B when it returns.

## 7. Adaptive Swarm Intelligence (Approved ADR-S01 – ADR-S06)
Implemented as a thin unifying layer in `engine/adaptive_swarm.py` reusing `peer181`, `director18`, `arena14`, `runtime19`, `execution_policy`, `experience_memory_bridge`, `opportunistic_host`, and `autonomous_dev_loop`:
- **ADR-S01 (Adaptive Hybrid Organization):** Choose the simplest sufficient mode (`deterministic` → `single` → `peer_review` → `delegation` → `swarm`). Never add agents without expected value justifying cost/latency.
- **ADR-S02 (Adaptive Agent Lifecycle):** Temporary, provider-agnostic agent leases resolved from runtime availability (`discover_models()`); enforce max depth & concurrency to prevent recursive spawning, duplicates, and orphans.
- **ADR-S03 (Adaptive Collective Reasoning):** Preserve meaningful disagreements, uncertainty, and evidence references; **truth over consensus**, **model agreement never substitutes for objective verification**.
- **ADR-S04 (Adaptive Collective Memory L0–L4):** L0 working, L1 episodic (`experience_memory_bridge`), L2 project, L3 verified semantic, L4 procedural — tagged with epistemic status (`observation`, `hypothesis`, `reported_claim`, `verified_finding`, `superseded`) and strict project isolation.
- **ADR-S05 (Adaptive Resource Allocation):** Priority order: user tasks > R&D > maintenance > autonomous learning > bounded exploration; zero idle LLM calls; reuse `opportunistic_host.py` + `autodev` locks.
- **ADR-S06 (Graduated Autonomy):** Swarm cannot expand its own permissions, modify active control-plane/safety boundaries, or deploy to production without explicit owner approval.

## 8. Release Policy Checklist
- [ ] All targeted & full regression tests pass on exact candidate SHA
- [ ] Independent security & architecture review verdict `PASS`
- [ ] Real isolated E2E verification (runtime, browser, Discord)
- [ ] Backup & rollback plan documented (preserving `studio.sqlite` & systemd units)
- [ ] Explicit owner approval for production merge/deploy/restart
