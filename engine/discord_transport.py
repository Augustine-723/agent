"""Secure Discord transport adapter & read-only channel privacy verifier.

Never prints or logs bot tokens or approval secrets.
"""
import asyncio
import json
import os
from pathlib import Path

import discord_companion as dc

DEFAULT_CONFIG_FILE = Path.home() / ".duo-research" / "discord_companion.env"
DEFAULT_LUNA_ENV = Path.home() / "midnight-luna" / ".env"
_TOKEN_KEYS = ("DISCORD_TOKEN", "DISCORD_BOT_TOKEN", "BOT_TOKEN", "LUNA_TOKEN", "TOKEN")


def _read_env_file(path: Path):
    out = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def read_bot_token(luna_env: Path = DEFAULT_LUNA_ENV):
    for k in _TOKEN_KEYS:
        if os.environ.get(k):
            return os.environ[k]
    vals = _read_env_file(luna_env)
    for k in _TOKEN_KEYS:
        if vals.get(k):
            return vals[k]
    return None


def load_auth_config(config_file: Path = DEFAULT_CONFIG_FILE):
    vals = _read_env_file(config_file)
    owner = os.environ.get("DUO_OWNER_DISCORD_ID") or vals.get("DUO_OWNER_DISCORD_ID", "")
    chan = os.environ.get("DUO_LUNA_CHANNEL_ID") or vals.get("DUO_LUNA_CHANNEL_ID", "")
    secret = os.environ.get("DUO_DISCORD_APPROVAL_SECRET") or vals.get("DUO_DISCORD_APPROVAL_SECRET", "")
    return dc.DiscordAuthConfig(
        owner_user_ids=frozenset({owner.strip()}) if owner.strip() else frozenset(),
        allowed_channel_ids=frozenset({chan.strip()}) if chan.strip() else frozenset(),
        approval_secret=secret,
        allow_dm=False,
    )


def inspect_channel_privacy(channel, owner_id: str):
    """Evaluate effective guild channel permissions for @everyone, roles, and non-owner members."""
    guild = getattr(channel, "guild", None)
    if guild is None:
        return {"ok": False, "reason": "not_a_guild_channel"}
    default_role = guild.default_role
    everyone_perms = channel.permissions_for(default_role)
    everyone_can_view = bool(everyone_perms.view_channel)

    non_owner_allowed_roles = []
    non_owner_allowed_members = []
    owner_can_view = False
    owner_int = int(owner_id) if str(owner_id).isdigit() else None

    for target, overwrite in channel.overwrites.items():
        if getattr(target, "id", None) == default_role.id:
            continue
        if overwrite.view_channel is True:
            if hasattr(target, "bot") and target.bot:
                continue  # bot itself needs access
            if owner_int is not None and target.id == owner_int:
                owner_can_view = True
            elif hasattr(target, "members") and not hasattr(target, "bot"):
                non_owner_allowed_roles.append(target.name)
            else:
                non_owner_allowed_members.append(str(target.id))

    owner_member = guild.get_member(owner_int) if owner_int is not None else None
    if owner_member is not None:
        owner_can_view = owner_can_view or bool(channel.permissions_for(owner_member).view_channel)

    is_private = (not everyone_can_view) and (not non_owner_allowed_roles) and (not non_owner_allowed_members)
    return {
        "ok": is_private,
        "channel_id": str(channel.id),
        "channel_name": str(channel.name),
        "guild_name": str(guild.name),
        "everyone_can_view": everyone_can_view,
        "owner_explicit_or_effective_view": owner_can_view,
        "non_owner_overwrite_roles": non_owner_allowed_roles,
        "non_owner_overwrite_member_ids": non_owner_allowed_members,
        "total_members_cached": len(getattr(guild, "members", ())),
        "note": "Effective guild visibility checked; uncached members with Administrator permission can always view guild channels in Discord.",
    }


async def probe_channel_privacy():
    """Read-only live Discord API probe of DUO_LUNA_CHANNEL_ID permissions (sends zero messages)."""
    cfg = load_auth_config()
    if not cfg.allowed_channel_ids or not cfg.owner_user_ids:
        return {"ok": False, "reason": "missing_config"}
    token = read_bot_token()
    if not token:
        return {"ok": False, "reason": "bot_token_not_found"}
    channel_id = int(next(iter(cfg.allowed_channel_ids)))
    owner_id = next(iter(cfg.owner_user_ids))

    import discord
    intents = discord.Intents.none()
    intents.guilds = True
    result = {}

    class ProbeClient(discord.Client):
        done = False

        async def on_ready(self):
            if self.done:
                return
            self.done = True
            try:
                ch = self.get_channel(channel_id) or await self.fetch_channel(channel_id)
                result.update(inspect_channel_privacy(ch, owner_id))
            except Exception as exc:
                result.update({"ok": False, "error": type(exc).__name__, "detail": str(exc)})
            finally:
                await self.close()

    async with ProbeClient(intents=intents, allowed_mentions=discord.AllowedMentions.none()) as client:
        await asyncio.wait_for(client.start(token, reconnect=False), timeout=30)
    return result


if __name__ == "__main__":
    print(json.dumps(asyncio.run(probe_channel_privacy()), indent=2, ensure_ascii=False))
