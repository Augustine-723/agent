"""Isolated bidirectional Discord Companion runner & real E2E smoke-test tool.

Safety invariants:
- Never prints or logs bot tokens or approval secrets.
- Uses an isolated SQLite DB for approvals & message deduplication (never touches production studio.sqlite).
- Does NOT touch or modify duo-luna.service / duo-luna.timer.
- Sends replies strictly with discord.AllowedMentions.none().
"""
import argparse
import asyncio
import json
from pathlib import Path
import time

import discord_companion as dc
import discord_transport as dt


async def send_smoke_message(db_path: Path):
    """Send one clearly tagged isolated smoke notification and read it back via Discord API."""
    cfg = dt.load_auth_config()
    if not cfg.allowed_channel_ids or not cfg.owner_user_ids:
        return {"ok": False, "reason": "missing_config"}
    token = dt.read_bot_token()
    if not token:
        return {"ok": False, "reason": "bot_token_not_found"}
    channel_id = int(next(iter(cfg.allowed_channel_ids)))
    store = dc.SQLiteApprovalStore(db_path)
    dedup = dc.SQLiteMessageDedup(db_path)
    comp = dc.DiscordCompanion(cfg, approval_store=store)

    note = comp.format_notification(
        event_key=f"smoke-{int(time.time())}",
        level="milestone",
        summary="[Isolated E2E] DuoAI Discord Companion transport & SQLite dedup verified (no production changes).",
        artifacts=["PRODUCT_MASTER_SPEC.md", ".env"],
    )

    import discord
    intents = discord.Intents.none()
    intents.guilds = True
    result = {}

    class SmokeClient(discord.Client):
        done = False

        async def on_ready(self):
            if self.done:
                return
            self.done = True
            try:
                ch = self.get_channel(channel_id) or await self.fetch_channel(channel_id)
                sent = await ch.send(note, allowed_mentions=discord.AllowedMentions.none())
                fetched = await ch.fetch_message(sent.id)
                first_claim = dedup.claim(sent.id)
                dup_claim = dedup.claim(sent.id)
                result.update({
                    "ok": True,
                    "channel_id": str(ch.id),
                    "message_id": str(sent.id),
                    "readback_verified": fetched.id == sent.id,
                    "dedup_first_claim": first_claim,
                    "dedup_duplicate_claim": dup_claim,
                    "env_artifact_filtered": ".env" not in (fetched.content or ""),
                    "safe_artifact_present": "PRODUCT_MASTER_SPEC.md" in (fetched.content or ""),
                })
            except Exception as exc:
                result.update({"ok": False, "error": type(exc).__name__, "detail": str(exc)})
            finally:
                await self.close()

    async with SmokeClient(intents=intents, allowed_mentions=discord.AllowedMentions.none()) as client:
        await asyncio.wait_for(client.start(token, reconnect=False), timeout=30)
    return result


async def run_listener(db_path: Path):
    """Run the isolated bidirectional listener (requires explicit Message Content intent in Discord portal)."""
    cfg = dt.load_auth_config()
    token = dt.read_bot_token()
    if not token:
        raise SystemExit("bot token not found")
    store = dc.SQLiteApprovalStore(db_path)
    dedup = dc.SQLiteMessageDedup(db_path)
    comp = dc.DiscordCompanion(cfg, approval_store=store)

    import discord
    intents = discord.Intents.none()
    intents.guilds = True
    intents.messages = True
    intents.message_content = True

    class CompanionClient(discord.Client):
        async def on_ready(self):
            print(f"DuoAI DiscordCompanion ready (channels={sorted(cfg.allowed_channel_ids)})", flush=True)

        async def on_message(self, message):
            if message.author.bot:
                return
            ok, _ = comp.authorize_event(
                user_id=message.author.id,
                channel_id=message.channel.id,
                is_dm=isinstance(message.channel, discord.DMChannel),
            )
            if not ok:
                return
            if not dedup.claim(message.id):
                return  # restart-safe duplicate suppression
            res = comp.handle_message(
                user_id=message.author.id,
                channel_id=message.channel.id,
                text=message.content,
                is_dm=isinstance(message.channel, discord.DMChannel),
                request_id=f"discord-{message.id}",
            )
            await message.reply(res["reply"], allowed_mentions=discord.AllowedMentions.none())

    async with CompanionClient(intents=intents, allowed_mentions=discord.AllowedMentions.none()) as client:
        await client.start(token)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(Path.home() / ".duo-research" / "discord_companion_state.sqlite"))
    ap.add_argument("--send-smoke", action="store_true")
    ap.add_argument("--listen", action="store_true")
    args = ap.parse_args()
    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if args.send_smoke:
        print(json.dumps(asyncio.run(send_smoke_message(db_path)), indent=2, ensure_ascii=False))
    elif args.listen:
        asyncio.run(run_listener(db_path))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
