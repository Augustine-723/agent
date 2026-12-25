# DHE-002 — Black-Box Runtime Acceptance Gap Audit

> **Verdict: `GAP_IDENTIFIED` (Black-Box Autonomous Recovery NOT Yet Accepted)**  
> Commit `a352d32` (`engine/dhe002_runtime_eval.py`) is reclassified as a **component integration experiment**, not black-box autonomous runtime acceptance.  
> **Do NOT advance to `DHE-003` until `RI-004` below is implemented in the real runtime and verified black-box.**

## 1. What Exists Today (Verified Read-Only)
- **`dispatch17.py`:** Atomic `QUEUED` claiming (`retry_at <= now`), `attempts`/`retry_limit` tracking, `checkpoint` metadata field in `observe()` (`lines 96, 114, 164, 437`).
- **`dual_host15.py`:** Safe launch fencing via `mark_unknown()` (`lines 119, 123, 207, 232`) — prevents blind duplicate launches after SSH drop.
- **`autonomous_dev_loop.py`:** Durable `SQLiteAgentLeaseStore.recover_stale()`, exit-0 sandbox refusal detection, automatic provider failover (`codex ↔ agy`), persistent `~/.duo-research/autodev_memory.sqlite`.

## 2. Genuine Capability Gaps (`RI-004`)
1. **No runtime-owned worker checkpoint protocol:** `dispatch17` stores `checkpoint` only as opaque metadata; it does not standardize, verify (SHA-256), quarantine (on corruption), or pass a verified `resume_from` pointer to a restarted worker.
2. **No automatic mid-task `RUNNING` worker crash recovery without external tick:** When a child worker is `SIGKILL`ed inside a real `dispatch17` job, recovery depends on the 60s external `scheduler15` tick rather than immediate runtime reap + resume.
3. **Host B → Host A auto-reassignment not yet autonomous:** `dual_host15.py` intentionally marks disconnected remote launches `UNKNOWN` (`mark_unknown()`) instead of auto-checkpointing/resuming onto Host A.
4. **No black-box end-to-end harness yet:** Existing `dhe002_runtime_eval.py` directly executes `UPDATE dispatch17` and restarts workers inside the harness; a valid black-box harness may only call `POST /runtime19` (`submit`), inject `SIGKILL` into the isolated worker PID, observe runtime state changes, and verify final artifact SHA-256.

## 3. Required General-Purpose Runtime Fix Before Re-Running DHE-002
1. Add a **generic, workload-agnostic checkpoint contract** to `dispatch17` context (`checkpoint_path`, `checkpoint_sha256`, `quarantine_on_corrupt=True`) — no SUMO-specific rules.
2. Add **runtime-owned stale-`RUNNING` reaper** that checks `expires` + worker liveness, requeues safely without manual intervention, and injects the verified checkpoint metadata into the retry context.
3. Re-run **true black-box DHE-002** via HTTP `POST /runtime19` on an isolated staging `Duo.py` (`--dev-state <empty_tmp> --port 18797`), where the evaluator **never** touches SQLite or launches recovery workers.
