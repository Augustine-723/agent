"""Back up the existing Duo database, identify saved jobs and prepare rollback."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys
import time

import studio


def backup(destination):
    root=studio.ROOT
    source=root/'studio.sqlite'
    if not source.is_file():
        raise ValueError('找不到既有資料庫 '+str(source))
    destination=Path(destination) if destination else root/f"studio-before-11.7-{time.strftime('%Y%m%d-%H%M%S')}.sqlite"
    with destination.open('xb'):
        pass
    try:
        with sqlite3.connect(source) as old, sqlite3.connect(destination) as new:
            old.backup(new)
    except (sqlite3.Error,OSError):
        destination.unlink(missing_ok=True)
        raise
    return destination


def jobs():
    source=studio.ROOT/'studio.sqlite'
    if not source.is_file():
        return []
    with sqlite3.connect(source) as c:
        return [{'id':key,'topic':topic,'state':state,'phase':phase,'goal':goal}
                for key,topic,state,phase,goal in c.execute(
                    """SELECT id,json_extract(body,'$.topic'),state,json_extract(body,'$.phase'),
                    json_extract(body,'$.goal') FROM agent9 ORDER BY rowid DESC""")]


def resume(job=None, topic=None, handoff=None):
    import agent9
    matches=[item for item in jobs() if (item['id']==job if job else item['topic']==topic)]
    if not matches and topic:
        raise ValueError('找不到既有主題 '+topic)
    if not matches:
        raise ValueError('找不到既有研究工作')
    if not job and len(matches)>1:
        raise ValueError('同一主題有多筆工作，請以既有 Job ID 指定：'+'、'.join(item['id'] for item in matches[:10]))
    saved=matches[0]
    if saved['state'] in ('queued','busy','waiting') and saved['phase']=='execution117':
        return saved['id']
    if saved['state'] not in ('paused','blocked','error','waiting','done'):
        raise ValueError('目前工作狀態為 '+saved['state']+'，請先在 Duo 檢視')
    opts=dict(action='continue',id=saved['id'],managed=True,execution117=True,workflow='general')
    if handoff:
        opts['handoff117']=Path(handoff).read_text(encoding='utf-8-sig').strip()
    agent9.api(opts)
    return saved['id']


def rollback():
    """Prepare the same state database for 11.6 after the 11.7 web server stops."""
    import agent9
    import controller117
    import research117 as engine

    with studio.db() as c:
        tables={name for (name,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'tasks117' not in tables:
            return 0
        for (payload,) in c.execute("SELECT body FROM tasks117 WHERE status IN ('RUNNING','VALIDATING')"):
            task=json.loads(payload)
            _,live=controller117.journal(task)
            if live.get('status') not in engine.ERROR_STATES|{'ACCEPTED'}:
                raise ValueError('仍有待確認的本機程序 '+task['id']+'。請在 11.7 暫停或等候結束，再執行回退。')
        records=[json.loads(row[0]) for row in c.execute(
            "SELECT body FROM agent9 WHERE json_extract(body,'$.execution117')=1")]
        for owner in records:
            if owner['phase'] in ('execution117','project-review'):
                owner['phase']='think'
            owner.update(state='paused',due=0,note='已保留新版證據與歷史。可在舊版續跑。')
            owner.pop('execution117',None)
            agent9.save(c,owner)
    return len(records)


def main():
    parser=argparse.ArgumentParser()
    commands=parser.add_subparsers(dest='command',required=True)
    save=commands.add_parser('backup')
    save.add_argument('--output')
    commands.add_parser('list')
    commands.add_parser('rollback')
    args=parser.parse_args()
    try:
        if args.command=='backup':
            print(backup(args.output))
        elif args.command=='list':
            print(json.dumps(jobs(),ensure_ascii=False,indent=2))
        else:
            print(f'已準備 {rollback()} 筆工作供舊版讀取')
    except (OSError,sqlite3.Error,ValueError) as error:
        parser.exit(1,str(error)+'\n')


if __name__=='__main__':
    main()
