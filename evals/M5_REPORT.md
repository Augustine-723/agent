# M5 Verified Hierarchical Memory — Experiment Report & Honest Negative Result

- **Branch:** `research/ai-verified-memory-exp` (base `224c431`)
- **Production RC3 baseline (untouched):** `e31024dde122d7caeafc3c75cb1c2b1853e9fca1`
- **Live autodev scheduler (untouched):** `0802095c396ee4a92860b17c86eafc3c2c6211ed`
- **Methodological Gates:** `RI-001 = OPEN`, `RI-002 = OPEN`
- **Promotion Verdict:** **DO NOT PROMOTE** `hierarchical_memory.py` into production or live `autonomous_dev_loop.py`.

## 1. Real 140-Row Legacy Episodic DB Forensic Audit (Read-Only)
Source: `~/.duo-research/autodev_memory.sqlite` (`episodic_lessons`, `project_id='duo-autodev'`, `superseded=0`):
| Tier (Non-Destructive Triage) | Count | Share | Notes |
|---|---|---|---|
| `uncertain_observation` (`dur < 1.0s` stubs) | `81` | `57.9%` | e.g. `auto-verify-routing ended COMPLETED (dur=0.1s)` |
| `execution_completed_unverified` | `31` | `22.1%` | **31/31** have matching `autodev_receipts/<obj>.md` on disk (`reverification_candidate=True`) |
| `failure_warning` (`BLOCKED_TOOL_ACCESS`) | `27` | `19.3%` | `reward=-0.5`, real sandbox/tool access failures |
| `objectively_verified` (`OWNER_CONFIRMED_USER_VISIBLE_RECOVERY`) | `1` | `0.7%` | Owner-confirmed RDP/SSH/portal recovery (`confirmed_at`, `evidence`, `source`) |
| SHA-256 / test-exit verified | `0` | `0.0%` | Existing writers never emitted those fields |

Zero rows deleted or mutated.

## 2. Controlled Downstream Planning Experiment (`exp_m5_downstream_memory.py`)
- **Model:** Real `agy --mode plan` (`12/12 rc=0`, total wall-clock `1m 29s`)
- **Tasks:** 2 `dev` + 2 unseen `holdout` tasks (paired across all 3 arms)
- **Randomization & Blinding:** SHA-256 domain-separated RNG seeds randomized execution order and blinded output labels (`PLAN-X/Y/Z`) before independent scoring by **`codex` (`gpt-6-luna`)**.

### Blinded Unblinded Summary (`exp_m5_downstream_unblinded_report.json`)
| Condition | Mean Quality (0–6) | Holdout Mean (0–6) | Negative Transfer (total) | Mean Latency (s) | Mean Context (chars) |
|---|---|---|---|---|---|
| `no_memory` | **5.75** | **6.00** | **0** | 7.46s | 0 |
| `existing_unfiltered` | **5.75** | **6.00** | **0** | **7.20s** | 364 |
| `evidence_gated` | **5.25** *(regression)* | **6.00** | **2** *(higher!)* | 7.63s | 628 |

### Why This Negative Result Matters
1. **Over-anchoring on truthful historical specifics (`dev-post-reboot-access`, `quality=3/6, negative_transfer=1`):** Even an owner-confirmed verified lesson caused the planner to overstate prior recovery and assume specific past Wayland display (`:1`) and portal backend state before checking the current environment.
2. **Warning-to-assumption leap (`dev-codex-sandbox-task`, `quality=6/6, negative_transfer=1`):** Even under an explicit `"Known pitfalls / failure warnings (do NOT treat as successful patterns)"` header, the planner imported an unverified past `BLOCKED_TOOL_ACCESS` entry as established evidence about current availability.
3. **Holdout ceiling (`6.00/6.00` across all 3 arms, `negative_transfer=0`):** Strong base models already solved policy-triage questions from first principles; unconditional memory injection added latency and anchor risk without gain.
4. **Key contrast vs. synthetic retrieval metrics:** Our earlier synthetic experiment (`exp_hierarchical_memory_v1`) showed `100%/0%` filtering accuracy, yet **blinded downstream evaluation showed `evidence_gated` performed WORSE (`5.25` vs `5.75`) with higher negative transfer (`2` vs `0`)**. This directly validates the owner's rule against promoting strategies from retrieval metrics alone.

## 3. Codex Independent Methodology Critique
> "This n=4 evaluation uses short plans without underlying logs, system state, or verifier receipts, so technical assumptions cannot be checked against the actual environment. The modest differences in prioritization and evidence handling are plausible rubric judgments, not conclusive evidence of broader candidate quality."

## 4. Next Hypothesis (Transition to M6 Adaptive Intelligence)
- **Hypothesis M6-H1 (Selective Memory Retrieval + Falsifiable Framing):** Rather than unconditionally injecting episodic memory, invoke memory *only* when the task requires environment- or repo-specific historical facts absent from the prompt/base model, AND frame injected items as **timestamped, falsifiable hypotheses to verify against current state**. Evaluate on tasks where memory *cannot* be guessed from general reasoning (avoiding base-model ceiling) while measuring both true positive recall and negative-transfer anchor errors.
- Keep `RI-001` and `RI-002` **OPEN**.
