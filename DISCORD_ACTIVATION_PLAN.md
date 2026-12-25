# DuoAI Discord Companion — Minimal Safe Activation Plan

## Current Verified State (Zero Production Changes)
- Local secret config: `~/.duo-research/discord_companion.env` (`0o600`, outside git).
- Bot token: reused read-only from `~/midnight-luna/.env` (never printed or committed).
- Channel: `1583090422375252018` (`⌘・notifications｜通知`, `@everyone` blocked; owner confirmed only `880833747887460402` holds `✦ Founder` / `Administrator`).
- Restart-safe SQLite approval store & inbound message deduplication: `engine/discord_companion.py`.
- Existing `duo-luna.service` / `duo-luna.timer` (one-way notifier): **untouched**.

## Why Separate Service (Zero Interference with Luna)
- `duo-luna.timer` is a 60s oneshot polling `duoctl.run(["notices"])` with `reconnect=False`.
- Bidirectional listening uses a dedicated user systemd unit `duo-discord-companion.service` running `engine/discord_live_bot.py --listen` with its own SQLite state DB (`~/.duo-research/discord_companion_state.sqlite`).
- No shared write locks, no duplicate command handling (`SQLiteMessageDedup`), and `duo-luna.timer` stays completely safe during rollout (can be retired only after bidirectional notifications are verified live).

## One-Time Activation Steps (Requires Explicit Owner Approval)
1. Confirm **Message Content Intent** is enabled in the Discord Developer Portal for the Luna bot (required for reading `/status`, `/cancel`, and natural-language tasks).
2. Create `~/.config/systemd/user/duo-discord-companion.service` pointing to the validated commit (`Restart=on-failure`, `EnvironmentFile=%h/.duo-research/discord_companion.env`).
3. Run `systemctl --user daemon-reload && systemctl --user enable --now duo-discord-companion.service`.
4. Send one owner test command (`/status system-inspection`) in `1583090422375252018` and verify the reply.

## Rollback Plan (< 10 seconds)
```bash
systemctl --user disable --now duo-discord-companion.service
```
Production `duo-engine.service`, `duo-scheduler.timer`, `studio.sqlite`, and `duo-luna.timer` are unaffected.
