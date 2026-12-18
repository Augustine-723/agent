import asyncio
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT))

import duoctl
from integrations import luna_duo


def read_token():
    keys = ("DISCORD_TOKEN", "DISCORD_BOT_TOKEN", "BOT_TOKEN", "LUNA_TOKEN", "TOKEN")
    for k in keys:
        if os.environ.get(k):
            return os.environ[k]
    env_file = Path.home() / "midnight-luna" / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k in keys and v:
                return v
    return None


async def run():
    port = int(os.environ.get("DUO_LUNA_PORT", "18748"))
    events = await asyncio.to_thread(duoctl.run, ["notices"], base=f"http://127.0.0.1:{port}")
    if not events:
        return
    token = read_token()
    if not token:
        raise SystemExit("LUNA token not found")
    import discord
    intents = discord.Intents.none()
    intents.guilds = True

    class Client(discord.Client):
        ran = False

        async def on_ready(self):
            if self.ran:
                return
            self.ran = True
            try:
                count = await luna_duo.poll(self)
                print("Delivered notices:", count, flush=True)
            finally:
                await self.close()

    async with Client(intents=intents, allowed_mentions=discord.AllowedMentions.none()) as client:
        await asyncio.wait_for(client.start(token, reconnect=False), timeout=60)


if __name__ == "__main__":
    asyncio.run(run())
