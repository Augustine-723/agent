# MP-Gated Stock — Phase 0 & Phase 1 Research Plan

## Objective
Translate the asymmetric, edge-gated message-passing intuition of **MP-GatedGCN-RL** (crowd navigation) into an interpretable, strictly point-in-time (PIT) **Taiwanese Stock Relationship Engine** covering 30 representative TWSE/TPEx securities plus `0050` market proxy.

## Baselines Preserved (Unchanged)
- Duo Finance: `fc02ffbcfbdd31f51ce48b43a4202b5f67bfe8b3`
- Discord finance routing candidate: `f0fee9077cb933e595a8b98052f161af195fda57`
- Paired Monte Carlo Q: `9256fcb603126e243392123cf51e971bbdf5e8bf`
- Existing frozen News-Aware Dueling Double DQN checkpoints (`v8_38`, `v8_39_flow`, `v8_43_trend_gated`, `v8_49`) — **NOT modified, NOT retrained**.
- Research gates: **`RI-001 = OPEN`**, **`RI-002 = OPEN`**.

## Literature Grounding (Key Intuitions)
1. **MP-GatedGCN-RL** (Jiang et al., *IEEE T-ITS* 2024, `doi:10.1109/TITS.2023.3343923`): Edge-gated message passing captures asymmetric interaction strengths (human-human vs human-robot) without isotropic averaging. Here: **asymmetric directional lead-lag + market-residual edge gates** capture non-symmetric stock influence.
2. **Relational Stock Ranking / RSR** (Feng et al., *ACM TOIS* 2019, `doi:10.1145/3309547`): Combines industry and supply-chain relations with temporal stock embeddings via relation-aware aggregation.
3. **MASTER** (Li et al., *AAAI* 2024, `arXiv:2312.15235`): Market-guided stock transformer gating cross-stock attention by global market regime. Here: explicit `0050` market-residualization isolates idiosyncratic co-movement from common market beta.
4. **MDGNN** (Qian et al., *AAAI* 2024, `arXiv:2402.07503`): Multi-relational dynamic graph neural network evolving edge weights chronologically over rolling windows. Here: rolling **20 / 60 / 120-session** edge snapshots with strict PIT cutoffs.

## Strict Phase 0/1 Boundaries
- **NO** GNN training or DQN retraining.
- **NO** production deployment or scheduler additions.
- **NO** real orders or brokerage credentials.
- Target stock is **ALWAYS excluded** from its own peer benchmark.
