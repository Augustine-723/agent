# DuoAI v17.5 validation

## Real Agent pilot

The isolated SQLite sandbox used synthetic data `[1, 2, 3, 4]`. Its three-round Autonomous scope permitted Codex and agy, a 120-second turn budget, one retry, and structured text results. Each queued continuation carried the preceding Task ID, Agent, Session ID and evidence. The original experiment evidence stayed in context.

| Round | Agent | Recorded task | Session | Exit | Recorded outcome |
| --- | --- | --- | --- | --- | --- |
| 1 | Codex | `49c967f90db5427b8315f001236b0362` | `01a291b2-1d17-7f03-aede-6d30e665833f` | 0 | Verified the two variance values and queued a protocol review |
| 2 | agy | `73c074f416cb419eb2d99971e954431c` | `6a58b5a0-c556-4e31-b4c7-1c2f5a708aeb` | 0 | Detected circular scoring against a fixed population target and proposed permutation tests |
| 3 | Codex | `628d066525ba4e2480ae0b1d1b3414b1` | `01a291b4-02cd-7292-831e-3f1a91b1f57c` | 0 | Confirmed the correction and proposed 22 of 24 passes for the 0.9 reproducibility threshold |

The queue stopped at the configured third round. Agent tasks used new local processes with the registered context handoff. The pilot produced three research analyses. The proposed independent implementations and permutation experiment were outside the text-only pilot.

## Isolated regressions

`test_research17.py` covers expected shutdown, lost heartbeat, host reconnection, recovery from a reported checkpoint, retry limits, GPU lock contention across controller processes, dependency and task deduplication, project isolation, Agent handover, authorization, busy and stale dispatch, quota recovery simulation, and multi-round handoff. It uses fake worker resources and fabricated model outputs for failure paths.

The engine suite ran 298 tests with 297 passes and one environment-dependent skip for the missing-SUMO scenario. The repository integration suite passed all 35 tests. JavaScript syntax and the isolated monitor API passed. The regression changes updated the legacy pause mock to accept structured-output keyword arguments and stabilized the simulated overlap test across millisecond filesystem timestamps.

## Live observation

The loopback preview returned HTTP 200. The isolated observer collected 30 external result records and completed consecutive Watchdog ticks. Host A reported healthy telemetry. Host B initially returned an SSH timeout and later returned to healthy telemetry on its own. Both the read-only Watchdog and worker health schedules had eight successful ticks at the final check. Live worker-job failover remains unverified. The isolated observer continues sampling. Intersection's training processes and agy session are outside the dispatch scope.
