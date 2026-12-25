# Host A Maintenance Reboot Plan (`2026-12-26`)

## 1. Evidence Justifying Reboot
- `/var/run/reboot-required` is present (`dbus`, `libc6`).
- All other metrics healthy (`GPU 42°C`, `CPU 54°C`, disk `4.0%`, RAM `9.2 GiB` avail, `0` failed units).
- **Active workloads:** None (`dispatch17`: 0, `shared_objectives`: 0, `agent_leases`: 0, GPU compute: none).

## 2. Pre-Reboot Safeguards Completed
- **New autonomous workloads paused:** `autonomous_dev_loop.py --pause` (`paused=True`).
- **Online SQLite backups verified (`PRAGMA integrity_check == 'ok'`):** `~/.duo-research/backups/pre-reboot-20261226/` (`studio.sqlite`, `autodev_memory.sqlite`, `discord_companion_state.sqlite`).
- **Both dev branches preserved:**
  - `feat/semantic-decision-core` (`da2ce0c`) pushed to `origin` + uncommitted diff saved to backup dir.
  - `feat/autodev-worker` (`4edac72`) pushed to `origin` + uncommitted diff saved to backup dir.
  - Production `release/duo-autonomy-rc1 @ 22685a4` **untouched**.
- **Recurring deterministic health monitoring enabled:** `duo-host-health.timer` (every 30m, zero LLM calls).
- **Post-reboot automatic verification enabled (one-shot):** `duo-post-reboot-verify.service` verifies all 6 units, `18747` API, SQLite integrity, cleared `reboot-required`, and GPU health, then posts one concise Discord report and self-disables.

## 3. Approval Required to Reboot
DuoAI will **not** reboot automatically. When convenient, approve or run:
```bash
sudo systemctl reboot
```
After boot, all enabled services (`Linger=yes`) start automatically and `duo-post-reboot-verify.service` sends the Discord verification report. To resume autonomous dev after verification:
```
/autodev resume
```
