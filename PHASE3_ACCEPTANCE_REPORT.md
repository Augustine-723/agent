# Phase 3: Live Orca Integration & Autonomous Research Acceptance Report

**Branch:** `feat/orca-research-phase3` (based on `feat/orca-research-phase2 @ ca54149`)  
**Installed Orca:** `orca-ide 1.4.313` (`runtimeState: ready`, `runtimeReachable: true`, `graphState: ready`)  
**Orca Config Backup:** `~/duo-backups/orca-phase3-20261221-131222/`

## 1. Native Orca Registration (Verified Live)
- **MCP config:** `~/.config/orca/mcp-servers/.orca/bot-tools.json`
  - `duo-research` (`20d53e47-a7ca-4c18-b9a0-02f18d5def2c`) — verified via `orca-ide mcp list`
  - `duo-memory` (`719e8ef8-0e98-4bab-a486-2323ea5968b0`) — verified via `orca-ide mcp list`
- **Skills (reversible symlinks in `~/.codex/skills/`):**
  - `ml-experiment-preflight (f8c176a16f2e862d)` — verified via `orca-ide skills installed`
  - `research-hypothesis (23e2c30c797dc964)` — verified via `orca-ide skills installed`
- **Zero Orca Core patches, zero standalone web server, zero duplicate scheduler.**

## 2. Evidence Matrix by Verification Tier

| Tier | Status | Evidence |
|---|---|---|
| `UNIT_TESTED` | **PASS** | `test_dual_host15.py` (8/8), `test_orca_phase1.py` (3/3), `test_release_gate.py` (2/2) |
| `MOCKED_INTEGRATION` | **PASS** | `test_orchestrator16.py` (13/13), `test_runtime19.py` (12/12) — incl. Host B `wsl_standby`, quota exhaustion/fallback, `reconcile()` mismatch rejection |
| `LIVE_MCP_STDIO` | **PASS** | Real stdio MCP subprocess executed `list_tools`, `research_hypothesis`, `research_preflight`, `research_dispatch`, `research_watch`, `research_reconcile`, `research_verify_artifact`, `research_evaluate` (`test_duo_research_mcp.py` 1/1 OK) |
| `LIVE_ORCA_AGENT` | **PARTIAL** | Orca `1.4.313` live runtime recognizes both MCP servers (`orca-ide mcp list`) and both skills (`orca-ide skills installed`); `desktopWindowStatus: blocked` prevented GUI-driven conversation initiation from headless automation. |
| `LIVE_MULTI_AGENT_RESEARCH` | **PARTIAL** | Previously verified Codex (`gpt-6.2-sol`) + Gemini (`gemini-4-neon-high`) + `duo-memory-acceptance` MCP handoff in `wuwa-mainquest-assist`; not re-run inside Orca GUI chat in Phase 3. |
| `REAL_CPU_EXPERIMENT` | **PASS** | 3 consecutive Ridge regression iterations via `duo_research_mcp` + detached `tmux` across 5 fixed held-out seeds `[101..105]` (see Section 3). |
| `REAL_DUAL_HOST_GPU` | **PARTIAL (Host A PASS / Host B BLOCKED)** | Host A (`RTX 2060 SUPER`, PyTorch `2.15.0+cu132`) **PASS** with real CUDA matmul, checkpoint SHA-256 verification, and concurrent GPU lock contention block. Host B (`rtx4060-worker`, `100.72.84.53`) **BLOCKED** — Windows host `desktop-olm7j9b` active on Tailscale, WSL2 Linux offline (last seen 9h ago), SSH port 22 timed out. |
| `RESTART_AND_RECOVERY` | **PASS (unit + MCP)** | `reconcile()` re-attaches matching `boot_id` + `lease_token`, rejects mismatched tokens, transitions offline hosts to `HOST_OFFLINE` without re-launch, and deduplicates wake events via `PRIMARY KEY(run_id, state)`. |

## 3. Three-Iteration CPU Research Results & Scientific Audit
Protocol: frozen `protocol.json` (`eval_seeds: [101, 102, 103, 104, 105]`, `n_train: 80`, `n_test: 40`, `noise_std: 0.25`, `n_features: 6`).

| Iter | Run ID | $\lambda$ | Mean Held-Out MSE | Std MSE | Artifact SHA-256 | Evaluator Verdict | Lease Token |
|---|---|---:|---:|---:|---|---|---|
| 1 | `p3-cpu-1797830026-1` | `0.0` | `0.063922` | `0.012087` | `0f0e6a77f11a` | baseline | `10e1f47bcf31e75ec83eb744` |
| 2 | `p3-cpu-1797830026-2` | `1.0` | `0.063170` | `0.012988` | `e59c2023b107` | `IMPROVED` | `9dc5c8a5cc45190b4bf7e773` |
| 3 | `p3-cpu-1797830026-3` | `5.0` | `0.089795` | `0.034404` | `47d383e334ba` | `REGRESSED` | `d8f0261e1761b24422e83f82` |

> **Scientific Validation Audit:** Although Iter 2 ($\lambda=1.0$) returned `IMPROVED` ($\Delta = -0.000752$), that difference is **much smaller than 1 standard deviation (`0.012988`)** across the 5 held-out seeds. Therefore it is **NOT** sufficient evidence for promotion on its own — a larger seed set or paired significance test is required. Iter 3 ($\lambda=5.0$) clearly regressed (`+0.026625`).

## 4. Physical Host A GPU Acceptance (`RTX 2060 SUPER`)
- **Run ID:** `p3-gpu-1797830026` (`state: COMPLETE`)
- **Framework:** PyTorch `2.15.0+cu132`, `NVIDIA GeForce RTX 2060 SUPER` (`512×512` fp32 CUDA matmul, `matmul_norm = 11557.673828`, `vram_allocated_mb = 3.0`)
- **Lock exclusivity:** Concurrent second GPU dispatch `p3-gpu-1797830026-b` **rejected (`contention_blocked: true`)**
- **Checkpoints & receipts:** `summary_sha_verified: true`, `ckpt_sha_verified: true` (`ckpt.pt` SHA-256 `3de14db77982fcfe9c979d2d5acf19546a9a336d6303a9d2396b2e6d4f9c1db3`)
- **Lease & Boot ID:** `boot_id = 2079fbee-2aec-45dd-b079-50230ee6a31b`, `lease_token = 6cb865eb5b8c28838098fe02`
- **Active external workloads:** `agy-research` tmux session and `final_CC_2026` untouched; production `18747` and preview `18772` untouched.

## 5. Remaining Blockers
1. **Host B (`rtx4060-worker`) physical GPU validation:** requires WSL2 on `desktop-olm7j9b` to be started and reachable over Tailscale SSH.
2. **Orca desktop GUI conversation initiation:** `orca-ide status` reported `desktopWindowStatus: blocked` in this headless environment; open Orca desktop normally to run an interactive agent chat invoking `duo-research` and `duo-memory`.
3. **Statistical promotion gate:** `research_evaluate` currently checks mean delta; add paired seed uncertainty / t-interval gating before autonomous model promotion.
