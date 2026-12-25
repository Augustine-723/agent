"""Reusable CLI/module for delivering DuoAI autonomous-development milestones, completions, blockers, and approvals to Discord.

Safety invariants:
- Never prints or logs bot tokens or approval secrets.
- Enforces secret redaction, @everyone/@here neutralization, and safe artifact filtering via DiscordCompanion.
- Deduplicates event keys via SQLiteMessageDedup so retries never spam Discord.
- Always sends with discord.AllowedMentions.none().
"""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path

import discord_companion as dc
import discord_transport as dt


async def send_notice(*, level, summary, event_key=None, task_id=None, artifacts=(), db_path=None):
    allowed_levels = ("milestone", "completed", "blocker", "approval")
    if level not in allowed_levels:
        return {"ok": False, "error": f"invalid_level:{level}"}
    cfg = dt.load_auth_config()
    if not cfg.allowed_channel_ids or not cfg.owner_user_ids:
        return {"ok": False, "error": "missing_config"}
    token = dt.read_bot_token()
    if not token:
        return {"ok": False, "error": "bot_token_not_found"}

    state_db = Path(db_path) if db_path else (Path.home() / ".duo-research" / "discord_companion_state.sqlite")
    state_db.parent.mkdir(parents=True, exist_ok=True)
    dedup = dc.SQLiteMessageDedup(state_db)

    raw_key = event_key or f"{level}:{hashlib.sha256(str(summary).encode('utf-8')).hexdigest()[:16]}"
    if not dedup.claim(f"notify:{raw_key}"):
        return {"ok": True, "suppressed_duplicate": True, "event_key": raw_key}

    comp = dc.DiscordCompanion(cfg)
    note = comp.format_notification(
        event_key=raw_key,
        level=level,
        summary=summary,
        task_id=task_id,
        artifacts=artifacts,
    )
    channel_id = int(next(iter(cfg.allowed_channel_ids)))

    import discord
    intents = discord.Intents.none()
    intents.guilds = True
    result = {}

    class OneShotClient(discord.Client):
        done = False

        async def on_ready(self):
            if self.done:
                return
            self.done = True
            try:
                ch = self.get_channel(channel_id) or await self.fetch_channel(channel_id)
                sent = await ch.send(note, allowed_mentions=discord.AllowedMentions.none())
                fetched = await ch.fetch_message(sent.id)
                result.update({
                    "ok": True,
                    "level": level,
                    "event_key": raw_key,
                    "channel_id": str(ch.id),
                    "message_id": str(sent.id),
                    "readback_verified": fetched.id == sent.id,
                })
            except Exception as exc:
                result.update({"ok": False, "error": type(exc).__name__, "detail": str(exc)})
            finally:
                await self.close()

    async with OneShotClient(intents=intents, allowed_mentions=discord.AllowedMentions.none()) as client:
        await asyncio.wait_for(client.start(token, reconnect=False), timeout=30)
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--level", required=True, choices=("milestone", "completed", "blocker", "approval"))
    ap.add_argument("--summary", required=True)
    ap.add_argument("--event-key", default=None)
    ap.add_argument("--task-id", default=None)
    ap.add_argument("--artifact", action="append", default=[])
    ap.add_argument("--db", default=None)
    args = ap.parse_args()
    out = asyncio.run(send_notice(
        level=args.level,
        summary=args.summary,
        event_key=args.event_key,
        task_id=args.task_id,
        artifacts=args.artifact,
        db_path=args.db,
    ))
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
