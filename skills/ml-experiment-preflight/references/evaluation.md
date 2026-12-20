# Evaluation and RL patterns

Read for validation failure analysis, experiment comparison, split design or promotion decisions.

## Data and split isolation

- Supervised learning: split prior to fitting preprocessing/augmentation, and group correlated samples by subject/source/time to avoid leakage. Fit normalizers on training only. For temporal work use forward time splits and account for leakage across label/feature windows.
- RL: define training environment distributions and seeds independently from held-out scenario/seed pools. Separate validation for checkpoint selection, optional confirmation for locked candidate, and untouched holdout for final reporting. Avoid claiming out-of-distribution generalization from unseen random seeds alone; use separately declared shifted scenarios if relevant.
- Keep evaluation policy settings, wrappers, observation normalization, action mapping, episode length, termination and metric aggregation fixed. Use deterministic or stochastic inference as declared. Do not train during evaluation.

## Evidence gate

Predeclare a practical effect threshold, sample size justified by expected variance/precision and budget, safety constraints, uncertainty method and tie-breaker. Do not use a universal 100-episode rule or universal p-value threshold.

- Report absolute rates and denominators, mean/median where relevant, spread, failure counts and interval estimates.
- Match evaluation scenarios/seeds for paired comparisons where valid. For binary paired outcomes, inspect discordant pairs and use an appropriate paired interval/test; for continuous paired metrics use paired differences or suitable bootstrap. Account for clustering/correlation (same scenario, trajectory, run, or subject); do not treat all transitions or repeated rollouts as independent.
- Distinguish independent training seeds from evaluation rollouts per checkpoint. Multiple evaluation episodes cannot substitute for independent training repeats when claiming algorithm robustness. Use enough training repeats for a credible claim, or label small-budget results provisional.
- Avoid selecting on repeated validation looks without accounting for selection bias. Use an independent confirmation set when necessary. Predeclare adaptive/staged evaluation and stopping rules; do not repeatedly check until significance appears.
- A small point improvement, best episode, or favorable seed is not sufficient for promotion. If uncertain, keep baseline and gather evidence within budget rather than lower the gate after seeing results.

## RL failure diagnosis

Cluster validation failures by observable mechanisms: perception/normalization, exploration or action imbalance, reward loopholes, timeout/termination, traffic/crowd interaction, high-risk maneuvers, replay coverage, OOD scenario, and value instability. Record frequency and examples, then test the most plausible cause. Use existing simulator logs or rollouts first.

Inspect reward components and task metrics, success/collision/timeout rates, per-scenario results, policy entropy/action histogram, TD errors and value scale. Check recurrent hidden-state resets, sequence masks/burn-in, target-network updates and replay sampling when applicable. For image observations test multiple real renders with shape/range/variance and temporal change; flag constant frames. Inspect action/label alignment when using demonstrations.

If supervised pretraining followed by TD fine-tuning degrades performance, test reward/value calibration, smaller updates, demonstration regularization or other justified anchors as separate primary factors in diagnostic mode. Do not assume any one remedy works.

For traffic signal control, compare on matching demand/scenario seeds and time/step budgets; include non-vehicle groups, waiting-time distribution, throughput and relevant fairness/safety guards. For navigation/intersection, use success, collisions, timeout, progress and scenario robustness rather than reward alone; evaluate inference on the actual deployment target. For physical robots, use simulation/bench checks and project-approved real-world safety limits before live execution.
