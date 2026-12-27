# Research Backlog Scheduler Integration — Activation Readiness & Rollback Plan

- **Candidate Branch / Worktree:** `research/ai-verified-memory-exp` (`/home/augustine/DuoAI-ai-research`)
- **Production RC3 (UNCHANGED):** `e31024dde122d7caeafc3c75cb1c2b1853e9fca1` (`duo-engine.service`, `duo-discord-companion.service`)
- **Live Autodev Scheduler (UNCHANGED):** `0802095c396ee4a92860b17c86eafc3c2c6211ed` (`duo-autodev-tick.timer` / `duo-autodev-tick.service`)
- **Methodological Gates:** `RI-001 = OPEN`, `RI-002 = OPEN` (no unproven learning policies promoted).

## 1. Operational Hardening Completed
1. **Repository isolation:** `engine/autonomous_dev_loop.py` now resolves `DUO_AUTODEV_REPO` first, then `DUO_AUTODEV_ROOT`, then the legacy default.
2. **Notification isolation:**
   - `DUO_NOTIFY_SINK_FILE` redirects notifications into an isolated JSONL sink (zero live Discord traffic).
   - Non-default `DUO_AUTODEV_STATE_DIR` automatically suppresses live Discord notifications (`suppressed: "isolated_state_dir"`).
   - Unit/integration test runners continue returning `suppressed: "test_env"`.
3. **Shared lock coordination:** `engine/research_backlog_adapter.py` now acquires `autodev.lock` in the target backlog's directory — the **exact same `fcntl.flock` mutex** used by `autonomous_dev_loop.py`.
4. **Approved persistent backlog seed:** `evals/approved_research_backlog.json` (`2` approved read-only objectives).

## 2. Independent Acceptance Evidence
- **Unit & negative-control suite:** `test_autodev_isolation_hardening`, `test_research_backlog_adapter`, `test_autonomous_dev_loop` → **`Ran 25 tests in 4.060s — OK`**.
- **Isolated `systemd-run --user --wait --collect` canary** (`evals/exp_m9_03_systemd_canary_results.json`):
  - Pinned repo: `/home/augustine/DuoAI-ai-research` (`e9d948b`).
  - Tick 1 (`duo-m9-canary-tick-1`): `res-verify-adapter-shared-lock` → `COMPLETED` (`42.23s`, exit `0`, **`head_sha_matches_pinned_repo: true`**, `receipt_exists: true`).
  - Tick 2 (`duo-m9-canary-tick-2`): `res-verify-autodev-repo-isolation` → `COMPLETED` (`19.22s`, exit `0`, **`head_sha_matches_pinned_repo: true`**, `receipt_exists: true`).
  - **`live_discord_sent: false`**, **`shared_lock_exists: true`**.

## 3. Proposed Live Activation (Awaiting Explicit Owner Approval)
1. Back up `~/.config/systemd/user/duo-autodev-tick.service` and `~/.duo-research/autodev_backlog.json` to `~/.duo-research/backups/autodev-research-integ-<ts>/`.
2. Switch `duo-autodev-tick.service` to the exact accepted candidate commit (with `Environment=DUO_AUTODEV_REPO=/home/augustine/DuoAI-ai-research`).
3. Run `research_backlog_adapter.py` (first `--dry-run`, then bounded `max_new=2`) against `~/.duo-research/autodev_backlog.json` under shared `autodev.lock`.
4. Do **not** touch `duo-engine.service`, `duo-discord-companion.service`, or `studio.sqlite`.

## 4. Post-Activation Monitoring Plan (First 2 Hours)
- Verify `systemctl --user status duo-autodev-tick.timer` and `journalctl --user -u duo-autodev-tick.service`:
  - `head_sha` matches pinned research repo commit
  - zero overlapping runs / zero lock errors
  - quota reserves respected (no emergency reserve violations)
  - owner-requested tasks remain prioritized over autodev ticks

## 5. Rollback Procedure
- Restore `~/.config/systemd/user/duo-autodev-tick.service` from `~/.duo-research/backups/autodev-20261227-172955/` (or the new pre-activation backup dir), run `systemctl --user daemon-reload && systemctl --user restart duo-autodev-tick.timer`.
- RC3 production (`e31024d`, rollback `d133ec7`) remains completely unaffected.
