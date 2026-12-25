"""Bidirectional Discord Companion runner connected to the canonical DuoAI HTTP API.

Safety invariants:
- Never prints or logs bot tokens or approval secrets.
- Uses its own SQLite DB ONLY for approval nonces & inbound message deduplication
  (never touches production studio.sqlite write locks directly).
- Routes submit/control/workspace calls over localhost HTTP to the authorized DuoAI /runtime19 API
  so Discord commands hit the exact same live runtime as the web UI (no disconnected task system).
- Does NOT touch or modify duo-luna.service / duo-luna.timer (which uses guilds-only oneshot polling).
- Sends replies strictly with discord.AllowedMentions.none().
"""
import argparse
import asyncio
import io
import json
from pathlib import Path
import time
import urllib.error
import urllib.parse
import urllib.request

import discord_companion as dc
import discord_transport as dt
import runtime19


class HttpRuntimeClient:
    """Thin localhost HTTP adapter implementing the runtime19 methods used by DiscordCompanion."""

    def __init__(self, base_url="http://127.0.0.1:18747", timeout_s=15.0):
        self.base_url = base_url.rstrip("/")
        self.timeout_s = float(timeout_s)

    def _call(self, payload):
        url = f"{self.base_url}/runtime19"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={
                "Content-Type": "application/json",
                "Origin": self.base_url,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")[:240]
            raise RuntimeError(f"runtime HTTP {exc.code}: {detail}") from exc
        if "error" in body and body["error"]:
            raise RuntimeError(str(body["error"]))
        return body.get("answer")

    def workspace(self, project_id=None):
        return self._call({"action": "workspace", "project_id": project_id})

    def submit(self, project_id, instruction, *, request_id, system_inspection=False, allow_readonly_tools=False):
        return self._call({
            "action": "submit",
            "project_id": project_id,
            "instruction": instruction,
            "request_id": request_id,
            "system_inspection": bool(system_inspection),
            "allow_readonly_tools": bool(allow_readonly_tools),
        })

    def control(self, project_id, task, operation):
        return self._call({
            "action": "control",
            "project_id": project_id,
            "task": task,
            "operation": operation,
        })

    def deliverables(self, project_id):
        try:
            res = self._call({"action": "deliverables", "project_id": project_id})
            return res if isinstance(res, list) else (res.get("deliverables", []) if isinstance(res, dict) else [])
        except Exception:
            return []

    def fetch_artifact_bytes(self, project_id, name, *, max_bytes=8 * 1024 * 1024):
        """Fetch a verified safe deliverable over localhost HTTP with strict name & size caps."""
        safe = str(name or "").strip()
        if not self._safe_deliverable_name(safe):
            return None
        qs = urllib.parse.urlencode({"project": str(project_id), "name": safe})
        url = f"{self.base_url}/artifact?{qs}"
        req = urllib.request.Request(url, headers={"Origin": self.base_url}, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                data = resp.read(max_bytes + 1)
            if len(data) > max_bytes:
                return None
            return data
        except Exception:
            return None

    @staticmethod
    def _safe_deliverable_name(name):
        return runtime19._safe_deliverable_name(name)


_TERMINAL_STATES = frozenset({"COMPLETED", "FAILED", "CANCELLED", "CANCELED", "BLOCKED", "TIMED_OUT"})


async def send_readiness_notice(base_url: str, db_path: Path):
    """Send one concise readiness notification once the live runtime connection is verified."""
    cfg = dt.load_auth_config()
    if not cfg.allowed_channel_ids or not cfg.owner_user_ids:
        return {"ok": False, "reason": "missing_config"}
    token = dt.read_bot_token()
    if not token:
        return {"ok": False, "reason": "bot_token_not_found"}
    rt = HttpRuntimeClient(base_url=base_url)
    ws = rt.workspace("system-inspection")
    task_count = len(ws.get("tasks", [])) if isinstance(ws, dict) else 0

    channel_id = int(next(iter(cfg.allowed_channel_ids)))
    store = dc.SQLiteApprovalStore(db_path)
    comp = dc.DiscordCompanion(cfg, runtime_mod=rt, approval_store=store)
    note = comp.format_notification(
        event_key=f"ready-{int(time.time())}",
        level="milestone",
        summary=(
            f"DuoAI Discord Companion is live (connected to {base_url}/runtime19, "
            f"{task_count} system-inspection tasks visible). "
            "Try: `/status system-inspection` or ask for a read-only system check. "
            "Production DuoAI & Luna services remain unchanged."
        ),
    )

    import discord
    intents = discord.Intents.none()
    intents.guilds = True
    result = {}

    class NoticeClient(discord.Client):
        done = False

        async def on_ready(self):
            if self.done:
                return
            self.done = True
            try:
                ch = self.get_channel(channel_id) or await self.fetch_channel(channel_id)
                sent = await ch.send(note, allowed_mentions=discord.AllowedMentions.none())
                result.update({"ok": True, "channel_id": str(ch.id), "message_id": str(sent.id), "tasks_visible": task_count})
            except Exception as exc:
                result.update({"ok": False, "error": type(exc).__name__, "detail": str(exc)})
            finally:
                await self.close()

    async with NoticeClient(intents=intents, allowed_mentions=discord.AllowedMentions.none()) as client:
        await asyncio.wait_for(client.start(token, reconnect=False), timeout=30)
    return result


async def run_listener(base_url: str, db_path: Path):
    """Run the bidirectional Discord Companion listener wired to the live DuoAI HTTP API."""
    cfg = dt.load_auth_config()
    token = dt.read_bot_token()
    if not token:
        raise SystemExit("bot token not found")
    rt = HttpRuntimeClient(base_url=base_url)
    store = dc.SQLiteApprovalStore(db_path)
    dedup = dc.SQLiteMessageDedup(db_path)
    watcher = dc.SQLiteWatchedTasks(db_path)
    comp = dc.DiscordCompanion(cfg, runtime_mod=rt, approval_store=store)

    import discord
    intents = discord.Intents.none()
    intents.guilds = True
    intents.messages = True
    intents.message_content = True

    class CompanionClient(discord.Client):
        _watch_task = None

        async def _deliver_loop(self):
            await self.wait_until_ready()
            while not self.is_closed():
                try:
                    pending = watcher.list_pending()
                    if pending:
                        ws_cache = {}
                        for item in pending:
                            proj = item["project_id"]
                            tid = item["task_id"]
                            if proj not in ws_cache:
                                ws_cache[proj] = await asyncio.to_thread(rt.workspace, proj)
                            tasks = (ws_cache[proj] or {}).get("tasks", [])
                            match = next((t for t in tasks if t.get("task_id") == tid), None)
                            if not match:
                                continue
                            state = str(match.get("state") or "UNKNOWN").upper()
                            if state not in _TERMINAL_STATES:
                                if state != item["last_state"]:
                                    watcher.update_state(tid, state)
                                continue
                            # Extract concise redacted finding + safe deliverable names
                            res_obj = match.get("result") or {}
                            if isinstance(res_obj, str):
                                try:
                                    res_obj = json.loads(res_obj)
                                except Exception:
                                    res_obj = {"finding": res_obj}
                            full_finding = str(res_obj.get("finding") or match.get("reason") or "")
                            summary_body, full_report_bytes = dc.prepare_report_summary_and_attachment(full_finding)
                            raw_arts = res_obj.get("artifacts") if isinstance(res_obj, dict) else []
                            art_names = [
                                (a.get("name") if isinstance(a, dict) else str(a))
                                for a in (raw_arts or [])
                            ]
                            level = "completed" if state == "COMPLETED" else "blocker"
                            zh = dc._is_zh(full_finding or match.get("prompt", ""))
                            state_label = dc.friendly_state(state, zh=zh)
                            summary = (
                                (f"{state_label}。" if zh else f"{state_label}.")
                                + (f"\n{summary_body}" if summary_body else "")
                            )
                            note = comp.format_notification(
                                event_key=f"done-{tid}",
                                level=level,
                                summary=summary,
                                task_id=tid,
                                artifacts=art_names,
                                show_task_id=False,
                            )
                            if note:
                                ch = self.get_channel(int(item["channel_id"])) or await self.fetch_channel(int(item["channel_id"]))
                                files = []
                                if full_report_bytes is not None:
                                    files.append(discord.File(io.BytesIO(full_report_bytes), filename="report.md"))
                                for aname in art_names[:2]:
                                    if not rt._safe_deliverable_name(aname):
                                        continue
                                    blob = await asyncio.to_thread(rt.fetch_artifact_bytes, proj, aname)
                                    if blob is not None:
                                        files.append(discord.File(io.BytesIO(blob), filename=aname))
                                await ch.send(note, files=files, allowed_mentions=discord.AllowedMentions.none())
                            watcher.mark_delivered(tid, state)
                except Exception as exc:
                    print(f"watch_loop error: {type(exc).__name__}: {exc}", flush=True)
                await asyncio.sleep(15)

        async def on_ready(self):
            print(
                f"DuoAI DiscordCompanion READY base_url={base_url} channels={sorted(cfg.allowed_channel_ids)}",
                flush=True,
            )
            if self._watch_task is None or self._watch_task.done():
                self._watch_task = asyncio.create_task(self._deliver_loop())

        async def on_message(self, message):
            if message.author.bot:
                return
            is_dm = isinstance(message.channel, discord.DMChannel)
            ok, _ = comp.authorize_event(
                user_id=message.author.id,
                channel_id=message.channel.id,
                is_dm=is_dm,
            )
            if not ok:
                return
            if not dedup.claim(message.id):
                return  # restart-safe duplicate suppression
            res = await asyncio.to_thread(
                comp.handle_message,
                user_id=message.author.id,
                channel_id=message.channel.id,
                text=message.content,
                is_dm=is_dm,
                request_id=f"discord-{message.id}",
            )
            if res.get("ok") and res.get("action") == "submit" and res.get("task_id"):
                watcher.watch(res["task_id"], res.get("project_id", "system-inspection"), message.channel.id, message.id)
            await message.reply(res["reply"], allowed_mentions=discord.AllowedMentions.none())

    async with CompanionClient(intents=intents, allowed_mentions=discord.AllowedMentions.none()) as client:
        await client.start(token)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:18747")
    ap.add_argument("--db", default=str(Path.home() / ".duo-research" / "discord_companion_state.sqlite"))
    ap.add_argument("--send-ready", action="store_true")
    ap.add_argument("--listen", action="store_true")
    args = ap.parse_args()
    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if args.send_ready:
        print(json.dumps(asyncio.run(send_readiness_notice(args.base_url, db_path)), indent=2, ensure_ascii=False))
    elif args.listen:
        asyncio.run(run_listener(args.base_url, db_path))
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
