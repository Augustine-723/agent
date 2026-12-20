# Dual-host candidate acceptance

Base: ae2555b54e22af1500700baa375789730b689164 (main).
Incremental integration: additive SQLite tables, opt-in CLI and scheduler kind;
no production configuration or state modified.

## Local evidence

- `cd engine && python -m unittest test_dual_host15 test_scheduler15 -v`:
  15 tests passed (8 new, 7 existing).
- Initial full engine regression: 286 tests, 285 passed, 1 failed
  (`test_v9.AgentTests.test_pause`, mock invoke called twice).
  Reproduced that exact failure independently on an unmodified archive of the
  base commit; existing failure, not evidence of a new regression. The full
  run preceded two additional targeted tests and final small changes; final
  targeted suite passed. No claim of a fully green regression suite.
- Real local subprocess tested success/nonzero/missing output; kernel lock
  tested in a separate Python process. Remote transport and Wake API simulated;
  offline → original run recovery, event duplication, hash mismatch and
  scheduler integration tested. No real model calls.
- Python syntax checked; host does not have tmux or nvidia-smi.
  No real SSH/GPU/Conda, tmux launch, Odoo production database or model wake
  test, and no physical deployment. Promotion rules remain separate from COMPLETE.

## Required real-host gate

Verify exact host paths, SSH identity, GPU physical ordinal and framework
visibility. Run a tiny approved profile on both hosts using unique IDs;
confirm normal tmux detachment, heartbeat and outputs. Attempt concurrent
GPU work and verify exclusive lock, including from a second controller process.
Interrupt SSH, verify tracking and no duplicate launches, restore connectivity.
Test worker failure and existing parent-job Wake once; test lost controller
restart against persistent SQLite. Transfer and hash-check model artifacts.
Only enable permanent dispatch once all real-host gates pass.
