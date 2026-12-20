# DuoAI v18 validation

## Real ML sandbox

Host A trained the baseline and three Agent-produced implementations under a pinned offline Docker image with a one-CPU limit. Each detached tmux run used a distinct Git worktree and an independent controller evaluation on training seeds 24 and 42 paired with held-out seeds 85 and 103. Each non-baseline turn used a fresh Codex engineer and an independent agy reviewer.

| Round | Research intervention | Mean held-out MSE | Decision |
| --- | --- | --- | --- |
| Baseline | Reference batch gradient descent | 1.373143460460 | Reference |
| 1 | Increase the learning rate | 0.050194699940 | Promoted |
| 2 | Standardize features and choose rate from training-set curvature | 0.002609753582 | Promoted |
| 3 | Ablate curvature-dependent learning rate | 0.007305153734 | Retained as evidence |

[Verified receipt hashes, Git revisions, paired scores and Session identifiers](acceptance/duo18_pilot_receipts.json)

The director stopped on its configured round budget. Round two initially received two agy reviews that failed structured validation. The director stopped that stage and preserved the completed training receipt. A bounded review repair reused the original candidate and result, obtained an accepted review in a new session, and permitted round three to proceed. No training replay was needed.

The three intervention labels describe the completed pilot. Round two is one multi-factor candidate. It does not constitute an executed full factorial screen. The design module's full factorial and matched-seed effect calculations are covered by deterministic tests.

## Hosts and faults

- Host A passed the CPU, RAM and disk checks and trained the real pilot. Its GPU preflight showed an active device.
- Host B returned a live, read-only SSH resource probe with one GPU and active external training. The director's remote gate leaves that host unclaimed in this pilot.
- Isolated fault tests cover SSH receipt loss, ledger restart during a launch, model failure and quota pause, conflicting GPU lock claims, and repeated event slots. The SSH fault and quota exhaustion cases were injected. No real connection used by external research was interrupted.
- The isolated service restart during the soak preserved its start time and recognized the already recorded sample slot. The local preview and dashboard contract were verified on loopback.

## Regression

The v17.5 baseline completed 298 engine tests with one environment-dependent skip. The v18 engine suite completed 309 tests with the same skip. All 35 repository integration tests passed. The updated monitor JavaScript passed syntax validation, and the isolated HTTP dashboard showed four completed trials and the five existing work modes.

## Stability gate

The eight-hour CPU soak started at approximately 12:44 Asia/Taipei in the dedicated `duo18-soak.service`. The first hourly baseline completed, and the service continued minute-slot sampling. The result remains pending until eight hours have elapsed. The service writes `soak18-result.json` in its isolated state directory after evaluating its hourly receipts and sample coverage.

Physical dual-host training, live GPU failover, and the full eight-hour stability interval are release gates. The Intersection project and ongoing agy sessions were outside the execution scope.
