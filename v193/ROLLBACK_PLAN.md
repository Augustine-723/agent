# Rollback Plan — DuoAI v19.3

Because `v19.3` introduces **zero database schema changes**, rollback is a clean code-only revert + single-service restart (< 1 second downtime):

```bash
set -euo pipefail
cd ~/DuoAI-v19.2-rc
git reset --hard 798984a
systemctl --user restart duo-engine.service
curl -sf -o /dev/null -w "ROLLBACK_HTTP=%{http_code}\n" http://127.0.0.1:18747/?runtime19=1
```

If any unexpected DB issue occurs, restore the pre-cutover Online Backup copy of `studio.sqlite` (removing stale `-wal`/`-shm`) before restarting `duo-engine.service`.
