# Phase 2 External Research Brief #1 — AI Agent Memory, Routing & Autonomous Discovery (2025–2026)

- **Date:** 2026-12-28
- **Method:** Read-only public literature sweep (`arXiv`, `OpenReview`, `GitHub`, `Hugging Face`). **Zero external code downloaded or executed.**
- **Methodological Gates:** `RI-001 = OPEN`, `RI-002 = OPEN`.

## 1. Key Findings Connected to DuoAI M5–M9 Evidence

| Topic | Source (2025–2026) | Core Idea | Direct Connection to DuoAI |
|---|---|---|---|
| **Memory negative transfer & provenance** | *Forget to Improve* (`CURATOR`, Wu et al., Jun 2026, arXiv) | Net-value-per-byte eviction balancing future utility against negative transfer and doubtful provenance. | Matches DuoAI M5/M6 empirical finding that stale/unverified entries cause real downstream harm even under warning labels. |
| **Hard-filter vs. resolver error** | *When Should LLM Agents Forget?* (Vinayaka, Aug 2026, arXiv) & *STALE Benchmark* (May 2026, arXiv) | Hard-dropping stale memories can cause query-critical false drops when staleness resolvers err. | Explains M6-exp-02 result: `memory_then_probe` (`10/10`) beat both `memory_only` (`8/10`) and `probe_only` (`7/10`) under probe outages. |
| **Hierarchical graph / tier memory** | `H-MEM` (Jul 2025), `MemoryOS` (May 2025), `G-Memory` (Jun 2025), `HiGram` (Aug 2026) | Multi-tier abstraction reduces flat-memory noise and context bloat. | Supports DuoAI M8/M9 finding: contextual retrieval cut prompt size by `18.8%–31.1%` at matched `8/8` accuracy. |
| **Adaptive routing & compute** | `AgentRouter`, `ODAR`, `BEST-Route` (OpenReview, 2025–2026) | Difficulty- and step-aware routing cuts 60–72% compute vs. static multi-agent/frontier setups. | Aligns with DuoAI M6-exp-03 / M7-exp-01: keep single-agent as default; escalate only on ambiguity/conflict. |
| **Shared evidence failure** | `PEAR`, `SAGE` (OpenReview / arXiv, 2025–2026) | Multiple agents agreeing on flawed shared evidence still fail together. | Matches DuoAI `m6-exp-03` (`5/6` vs `5/6`, traded false positives) and `m7-exp-01`. |
| **Reproducible discovery benchmarks** | `Open-SSI/autonomous-science-bench`, `ScienceAgentBench`, `AI-Scientist-v2`, `ICML-2026-agent-repro/challenge` | Separate **discovery gate** (meaningful hit) from **learning gate** (held-out generalization). | Directly matches DuoAI's `RI-001`/`RI-002` separation and `COMPLETED_UNREVIEWED` vs `objective_verified=True` contract. |

## 2. Two Falsifiable Next Hypotheses (No Architecture Expansion)
1. **H2-1 (STALE-style resolver vs. probe-fallback):** On DuoAI's existing M6-exp-02 fixture extended with *imperfect* staleness tags (false positives/false negatives), compare **soft staleness warning + probe** vs. **hard drop + probe** — predicting soft warning preserves recall on probe outages without increasing stale harm when probes succeed.
2. **H2-2 (Independent evidence diversity vs. same-evidence peer review):** On `m6-exp-03`-style review cases, give the second model a **different deterministic check/input view** (e.g., unit-test output or AST check) rather than the same prose snippet, predicting true defect precision improves where same-evidence cross-model review stalled (`5/6` vs `5/6`).

## 3. Unresolved Questions & Provenance Note
- Search results above are discovery summaries from public redirect links; **direct paper PDF/arXiv ID verification** is required before citing exact numerical claims in any formal benchmark or policy proposal.
- No learning policy promoted; production RC3 (`437bdb4`) and active autodev (`86a33c1`) unchanged.
