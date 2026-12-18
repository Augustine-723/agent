"""Optional LUNA adapter. Call from one existing LUNA polling task after opt-in."""
import asyncio
import os
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'engine'))
import duoctl

LABELS={'waiting_user':'等待你的決定','blocked':'工作受阻','error':'工作失敗','done':'工作完成'}


def allowed_states():
    raw=os.environ.get('DUO_LUNA_STATES','').strip()
    if not raw:
        return None
    return {s.strip() for s in raw.split(',') if s.strip()}


def format_notice(event):
    marker='[duo:'+event['id']+']'
    state=event.get('state','')
    reason=(event.get('plain_reason') or event.get('detail') or '任務暫時無法繼續，請打開 Duo 查看細節。').strip()
    if state=='blocked':
        return f"⚠️ **工作受阻**：{reason}\n{marker}"
    if state=='error':
        return f"❌ **工作失敗**：{reason}\n{marker}"
    label=LABELS.get(state,state)
    return f"{label}：{reason}\n{marker}" if reason else f"{label}\n{marker}"

async def poll(bot):
    """Requires opt-in and a private channel; DUO_LUNA_PORT selects loopback only."""
    if os.environ.get('DUO_LUNA_ENABLED')!='1':
        return 0
    port=int(os.environ.get('DUO_LUNA_PORT','18747'))
    if not 1024<=port<=65535:
        raise ValueError('LUNA 的 Duo 連接埠無效')
    base=f'http://127.0.0.1:{port}'
    channel_id=int(os.environ['DUO_LUNA_CHANNEL_ID'])
    channel=bot.get_channel(channel_id)
    if channel is None:
        raise ValueError('LUNA 找不到指定頻道')
    # Prevent unintended permission changes or sending to a public channel.
    guild=getattr(channel,'guild',None)
    if guild is None or channel.permissions_for(guild.default_role).view_channel:
        raise ValueError('LUNA 通知頻道必須限制 @everyone 的檢視權限')
    events=await asyncio.to_thread(duoctl.run,['notices'],base=base)
    allow=allowed_states()
    delivered=0
    for event in events:
        if allow is not None and event.get('state') not in allow:
            await asyncio.to_thread(duoctl.run,['ack-notice',event['id']],base=base)
            continue
        marker='[duo:'+event['id']+']'
        seen=any([message.author.id==bot.user.id and marker in message.content
                  async for message in channel.history(limit=100)])
        if not seen:
            await channel.send(format_notice(event))
        await asyncio.to_thread(duoctl.run,['ack-notice',event['id']],base=base)
        delivered+=1
    return delivered
