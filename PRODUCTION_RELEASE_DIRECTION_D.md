# DuoAI Direction D — Production Release Report

## Status: **DEPLOYED**

- **Production Branch**: `release/v19.2-rc`
- **Previous Production Commit**: `798984a1f49a3fe2619c4a46d62b75bbaa9cc50a`
- **Merged Candidate**: `feat/direction-d-workspace @ 51c53cc5a0c286593be3d69847b82d7d5a465179`
- **Production Merge Commit**: `d05ae691c167f6b883782defb5845923ae41ad5c` (+ post-cutover CLS/topbar hotfix in this commit)
- **Production Service**: `duo-engine.service` (`http://127.0.0.1:18747/?runtime19=1`, active)
- **Actual Downtime**: `0.245 s` (initial cutover restart) + `~1 s` (CLS/topbar hotfix restart)
- **Timers Preserved**: `duo-scheduler.timer` (`active`), `duo-luna.timer` (`active`)

## Local Backup & Rollback Point
- **Directory**: `/home/augustine/.duo-direction-d-release-backup-20261221-023739` (`chmod 700`)
- **Database**: `studio.sqlite` (`chmod 600`, `50` tables, `integrity_check=ok`, `foreign_key_check=0`)
- **SHA-256**: `be52f0790ad871b68ea939e349f71a1599f617b5edaffdf3a6ac915dae86edce`
- **Schema Migration**: None required (verified zero `CREATE/ALTER/DROP TABLE` diffs).
- **Rollback**:
  ```bash
  git -C /home/augustine/DuoAI-v19.2-rc checkout 798984a
  systemctl --user restart duo-engine.service
  ```

## Production Acceptance Evidence (`prod_direction_d_receipt.json`)
- **DB Integrity**: `50` tables, `integrity_check=ok`, `foreign_key_check=0`
- **Read-Only Isolation**: `final_CC_2026 · Intersection-v0` preserved as `read_only`, owner `antigravity`
- **Persistent `.dw-shell`**: `18/18` (`9` views × Light & Dark)
- **Console / Page Errors**: `0` / `0`
- **Duplicate DOM IDs**: `0`
- **Command Palette (`Ctrl+K` / `Esc`)**: `PASS`
- **Overflow (`1440px` × 18 + `390px`)**: `0`
- **Zero unintended dispatches, paid LLM calls, or GPU jobs**.

## Post-Cutover Live Fix
Visual inspection and live CLS attribution on `18747` caught a real-world layout shift (`CLS 0.653`) triggered when the long production project name (`final_CC_2026 · Intersection-v0`) wrapped `.dw-topbar` onto two rows. Fixed surgically in `engine/ui19.js` (`height: 2.625rem; flex-wrap: nowrap; overflow: hidden;` on desktop, ellipsis truncation + `title` tooltip on rail project buttons), dropping **CLS from `0.653` → `0.0084`**.

## Honest Measured Performance (`18747`, 10 cold + 10 warm, `1440×900`)
| Metric | Target | Isolated Preview (`18769`) | Live Production (`18747`) |
| --- | --- | --- | --- |
| Cold FCP median | `<= 150 ms` | `80.0 ms` | `170.0 ms` (P95 `252 ms`) |
| Warm FCP median | `<= 100 ms` | `70.0 ms` | `266.0 ms` (P95 `376 ms`) |
| Cold / Warm CLS max | `<= 0.1` | `0.0` / `0.0` | **`0.0084` / `0.0084`** |

## Remaining Limitations & Release Freeze
- Live FCP on `18747` measured above the isolated preview target (`170 ms` cold / `266 ms` warm); investigate during 7-day dogfooding if noticeable in daily use.
- Long project names inside the `216px` left rail button can still clip the right-side `RO` tag visually (full name + `read_only` remain visible via `title` tooltip, topbar, and right inspector).
- Physical dual-host GPU execution remains **`BLOCKED`** due to external occupancy.
- **Release Freeze**: Entering 7-day real-world dogfooding. No v20 or speculative features. Isolated previews (`18767`, `18768`, `18769`) preserved without production dispatch ownership.
