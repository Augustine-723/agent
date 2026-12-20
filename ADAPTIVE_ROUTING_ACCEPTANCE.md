# Adaptive intelligence acceptance

| Level | Live workflow and observed cost |
| --- | --- |
| L0 | Native JSON summary and project-approved public HTTPS read. Zero model calls. Dispatch-to-receipt was 0.265 seconds for the first native request and 0.610 seconds for HTTPS. Both outcomes carry checksummed artifact receipts. |
| L1 | One Codex builder produced the scoped scheduler proposal in 13.492 seconds. The Session and structured response were saved by DuoAI. |
| L2 | The integrated Codex patch received a separate Claude reviewer turn in 15.047 seconds. Its objection was recorded and checked against canonical authorization using deterministic regression. |
| L3 | Codex and Claude submitted independent candidates, then separately cross-reviewed both. The other candidate took 10.716 seconds. Cross reviews took 10.918 and 20.067 seconds. The same pinned test case passed A in 1.133 seconds and failed B in 0.933 seconds. |

The L1 and L2 measurements describe stages of the same maintenance workflow, so they do not double-count the L3 proposal. There were five successful model turns in total, plus one agy attempt that timed out after approximately 150 seconds. Its queued retry was cancelled before execution. Role labels and backend selections were recorded by the existing Runtime. These are observed task timings. The current standalone CLI receipts do not preserve per-turn token estimates, so there is no token consumption claim.

The cross-review result was disagreement. The shared fixture and direct authority audit adjudicated the final choice. The isolated tests then exercised quota-aware routing with injected window and provider failures.
