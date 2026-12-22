# Deployment Plan — DuoAI v19.3

> **Note**: This plan is for future execution **only after explicit user authorization**. v19.3 has NOT been merged into `release/v19.2-rc` or deployed to port `18747`.

## 1. Pre-Flight
- Confirm zero active `agent9` and `dispatch17` tasks.
- Back up `studio.sqlite` via SQLite Online Backup API into a `chmod 700` local directory.
- Back up `duo-engine.service` and record current production commit (`798984a`).
- Confirm **no schema migration** is required (`v19.3` adds zero tables or columns).

## 2. Cutover Steps
1. Merge `develop/v19.3` into authorized release branch (`--no-ff`) and verify remote SHA consistency.
2. Restart only `duo-engine.service` (preserves port `18747`, DB, env vars, timers).
3. Verify `GET http://127.0.0.1:18747/?runtime19=1` returns `HTTP 200`.
4. Verify `POST /orchestrator16` (`dashboard`) returns `Content-Encoding: gzip` when `Accept-Encoding: gzip` is sent.
5. Verify `final_cc_2026` remains `read_only` / `antigravity` and `submit` / `configure-models` return `400`.
6. Check `duo-scheduler.timer` and `duo-luna.timer` remain `active`.
