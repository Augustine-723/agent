"""Agent-native CLI over Duo's existing loopback API. No second scheduler or state DB."""
import argparse
import base64
import json
import os
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError,URLError
import sys

BASE='http://127.0.0.1:18747'

# The catalogue is also the dispatch table; no arbitrary endpoint or shell input.
COMMANDS={
    'topics':('/chat114','topics',(), '列出研究主題'),
    'jobs':('/agent9','list',('topic',),'列出同主題任務'),
    'status':('/agent9','get',('id',),'讀取工作與實際證據狀態'),
    'dashboard':('/agent9','research-dashboard',('topic',),'讀取驗收要求及證據'),
    'collect':('/agent9','collect14',('topic','tool','slot'),'對已授權端點排入免模型定時收集'),
    'capabilities':('/agent9','tool-catalogue',('topic',),'查詢專案可用工具'),
    'workspace':('/workspace11','get',('topic',),'讀取工作區索引與設定'),
    'submit':('/agent9','new',('topic','goal'),'交辦新任務，使用既有 Agent 排程'),
    'pause':('/agent9','pause',('id',),'暫停任務'),
    'resume':('/agent9','continue',('id',),'續跑同一任務'),
    'answer':('/agent9','answer',('id','question_id','answer'),'回答既有待決策問題'),
    'export':('/agent9','export',('id','output'),'下載完整證據 ZIP'),
    'arena':('/agent9','arena-report',('topic',),'讀取有實測證據的模型績效'),
    'memory-status':('/personal','shared-memory-status',('topic',),'讀取共用記憶狀態'),
    'notices':('/personal','luna-list',(),'列出重要事件（無對話內容）'),
    'ack-notice':('/personal','luna-ack',('id',),'確認已送達的重要事件'),
}


def request(endpoint,payload,base=BASE):
    req=Request(base+endpoint,data=json.dumps(payload).encode(),headers={
        'Content-Type':'application/json','Origin':base},method='POST')
    try:
        with urlopen(req,timeout=30) as response:
            return json.load(response)['answer']
    except HTTPError as exc:
        try:
            message=json.load(exc).get('error',str(exc))
        except ValueError:
            message=str(exc)
        raise ValueError(message) from exc
    except URLError as exc:
        raise ValueError('無法連線至 Duo：'+str(exc.reason)) from exc


def parser():
    root=argparse.ArgumentParser(description=__doc__)
    root.add_argument('--dev-state',help='獨立開發資料目錄')
    root.add_argument('--port',type=int,help='開發服務埠（須與 --dev-state 一併指定）')
    sub=root.add_subparsers(dest='command',required=True)
    workspace=sub.add_parser('workspace-set',help='綁定指定主題的本機工作區')
    workspace.add_argument('topic');workspace.add_argument('path')
    sub.add_parser('tools',help='以 JSON 顯示已註冊命令')
    ci=sub.add_parser('ci-refresh',help='主機操作者查詢精確交付版本的 GitHub CI')
    for field in ('topic','task'):
        ci.add_argument(field)
    ci.add_argument('pr',type=int)
    ci.add_argument('base_branch')
    ci.add_argument('--required',action='append',required=True)
    ci.add_argument('--repair',action='store_true',help='允許失敗時排入本機自主修復（消耗模型額度）')
    ci.add_argument('--reproduce',action='append',default=[],help='修復必須執行的 Python argv JSON，可重複指定')
    sub.add_parser('discover',help='檢查 PATH 中的軟體，不啟動程序、不安裝')
    sub.add_parser('agy-models',help='讀取本機 Antigravity 模型清單，不呼叫模型')
    for name in ('codebase-status','codebase-index','codebase-list','codebase-search','codebase-trace'):
        p=sub.add_parser(name,help='使用已安裝的本機 codebase-memory-mcp；不自動安裝')
        p.add_argument('topic')
        if name in ('codebase-search','codebase-trace'):
            p.add_argument('project');p.add_argument('symbol')
    for name,help_text in [('factory-check','檢查候選結構與語法'),('factory-review','真實 Docker 測試，保存收據')]:
        p=sub.add_parser(name,help=help_text)
        p.add_argument('file')
    p=sub.add_parser('factory-approve',help='核准已通過真實測試的生成工具')
    for field in ('topic','file','sha256'):
        p.add_argument(field)
    review=sub.add_parser('recipe-review',help='檢查候選工具及顯示精確指紋')
    review.add_argument('file')
    approve=sub.add_parser('recipe-approve',help='主機操作者核准固定 HTTPS 工具')
    for field in ('topic','file','sha256'):
        approve.add_argument(field)
    revoke=sub.add_parser('recipe-revoke',help='撤銷指定主題與版本的工具授權')
    for field in ('topic','tool','sha256'):
        revoke.add_argument(field)
    sub.add_parser('schedule-list',help='列出 v15 持久化排程')
    s_add=sub.add_parser('schedule-add',help='新增或更新 v15 排程（collection/quota_monitor/ci_watch/training_monitor/web_watch/research_watchdog）')
    s_add.add_argument('id')
    s_add.add_argument('kind',choices=('collection','quota_monitor','ci_watch','training_monitor','web_watch','research_watchdog'))
    s_add.add_argument('topic')
    s_add.add_argument('--interval',type=int,default=900,help='執行間隔秒數（至少 60）')
    s_add.add_argument('--daily',default=None,help='每日固定時間 HH:MM（24 小時制）')
    s_add.add_argument('--config',default='{}',help='JSON 格式排程參數')
    s_add.add_argument('--disabled',action='store_true')
    s_tog=sub.add_parser('schedule-toggle',help='啟用或停用指定排程')
    s_tog.add_argument('id')
    s_tog.add_argument('state',choices=('enable','disable'))
    s_rm=sub.add_parser('schedule-remove',help='移除指定排程')
    s_rm.add_argument('id')
    s_run=sub.add_parser('schedule-run',help='手動立即執行一次指定排程')
    s_run.add_argument('id')
    s_hist=sub.add_parser('schedule-history',help='查詢排程執行紀錄')
    s_hist.add_argument('--id',default=None)
    s_hist.add_argument('--limit',type=int,default=20)
    sub.add_parser('schedule-tick',help='掃描並執行到期排程（供 systemd timer 呼叫）')
    sub.add_parser('orch-status',help='讀取 Research Orchestrator 總覽狀態')
    o_wd=sub.add_parser('orch-watchdog',help='執行一次零 LLM 雙主機 Watchdog 巡檢')
    o_wd.add_argument('--dispatch',action='store_true',help='允許 managed 專案派發就緒任務')
    o_bs=sub.add_parser('orch-bootstrap',help='以唯讀監控模式註冊 final_CC_2026 與雙主機')
    o_bs.add_argument('--no-schedule',action='store_true')
    sub.add_parser('orch-hosts',help='列出所有運算主機狀態')
    o_q=sub.add_parser('orch-queue',help='列出研究任務佇列')
    o_q.add_argument('--project',default=None)
    o_add=sub.add_parser('orch-task-add',help='新增任務至持久化研究佇列')
    o_add.add_argument('project');o_add.add_argument('title')
    o_add.add_argument('--id',default=None);o_add.add_argument('--priority',type=int,default=50)
    o_add.add_argument('--host',default=None);o_add.add_argument('--lock',default=None)
    o_add.add_argument('--depends',action='append',default=[]);o_add.add_argument('--owner',default='duo',choices=('duo','antigravity','human'))
    o_add.add_argument('--checkpoint',default=None)
    o_lk=sub.add_parser('orch-lock',help='取得單一所有權資源鎖')
    o_lk.add_argument('key');o_lk.add_argument('owner_kind',choices=('duo','antigravity','human'));o_lk.add_argument('owner_id')
    o_lk.add_argument('--note',default='')
    o_ul=sub.add_parser('orch-unlock',help='釋放單一所有權資源鎖')
    o_ul.add_argument('key');o_ul.add_argument('--owner-kind',default=None);o_ul.add_argument('--owner-id',default=None)
    o_ad=sub.add_parser('orch-adapters',help='檢查官方 CLI Agent 介面能力')
    o_ad.add_argument('--force',action='store_true')
    sub.add_parser('orch-quota',help='查詢模型額度與路由狀態')
    o_ev=sub.add_parser('orch-evaluate',help='以決定性規則評估研究專案結果')
    o_ev.add_argument('project');o_ev.add_argument('--auto-discuss',action='store_true')
    o_evs=sub.add_parser('orch-events',help='列出異常紀錄與研究事件')
    o_evs.add_argument('--project',default=None);o_evs.add_argument('--limit',type=int,default=30)
    o_rec=sub.add_parser('orch-recover',help='恢復逾時或主機故障的 Duo 任務（不動外部任務）')
    o_rec.add_argument('--project',default=None);o_rec.add_argument('--stale-seconds',type=int,default=1800)
    o_rt=sub.add_parser('orch-route',help='依難度、額度與 Arena 證據計算自適應模型路由')
    o_rt.add_argument('--difficulty',default='simple',choices=('simple','complex','critical'))
    o_rt.add_argument('--project',default=None);o_rt.add_argument('--manual-provider',default=None)
    sub.add_parser('orch-modes',help='列出五種 AI Research OS 工作模式')
    o_ws=sub.add_parser('orch-workspace',help='檢視專案隔離工作區與共享 OS 服務')
    o_ws.add_argument('project')
    o_ha=sub.add_parser('orch-hyp-add',help='登記研究假設（指紋去重＋複雜度預算）')
    o_ha.add_argument('project');o_ha.add_argument('statement')
    o_ha.add_argument('--complexity',type=int,default=1);o_ha.add_argument('--task',default=None)
    o_hv=sub.add_parser('orch-hyp-advance',help='推進研究循環階段')
    o_hv.add_argument('id');o_hv.add_argument('stage',choices=('hypothesis','design','execute','evaluate','review','decision'))
    o_hv.add_argument('--evidence',default='');o_hv.add_argument('--decision',default=None)
    for name,(_,_,fields,help_text) in COMMANDS.items():
        command=sub.add_parser(name,help=help_text,description=help_text)
        for field in fields:
            command.add_argument(field,type=int if field=='question_id' else str)
    return root


def run(argv=None, *, base=BASE):
    args=vars(parser().parse_args(argv))
    name=args.pop('command')
    path,port=args.pop('dev_state'),args.pop('port')
    if path is not None or port is not None:
        import studio
        if base!=BASE:
            raise ValueError('不可混用開發模式與自訂 API 位址')
        port=studio.configure_development(path,port)
        base=f'http://127.0.0.1:{port}'
    if name.startswith('orch-'):
        import orchestrator16
        if name=='orch-status':
            return orchestrator16.dashboard(include_quota=True,include_adapters=True)
        if name=='orch-watchdog':
            return orchestrator16.watchdog_tick(sync_results=True,dispatch=args['dispatch'])
        if name=='orch-bootstrap':
            return orchestrator16.bootstrap_final_cc_2026(enable_schedule=not args['no_schedule'])
        if name=='orch-hosts':
            return orchestrator16.list_hosts()
        if name=='orch-queue':
            return orchestrator16.list_tasks(args['project'])
        if name=='orch-task-add':
            return orchestrator16.enqueue_task(
                args['project'],args['title'],task_id=args['id'],priority=args['priority'],
                host_id=args['host'],resource_lock=args['lock'],depends_on=args['depends'],
                owner=args['owner'],checkpoint_path=args['checkpoint'],
            )
        if name=='orch-lock':
            return orchestrator16.acquire_lock(args['key'],args['owner_kind'],args['owner_id'],note=args['note'])
        if name=='orch-unlock':
            return orchestrator16.release_lock(args['key'],args['owner_kind'],args['owner_id'])
        if name=='orch-adapters':
            return orchestrator16.probe_adapters(force=args['force'])
        if name=='orch-quota':
            return orchestrator16.quota_status()
        if name=='orch-evaluate':
            return orchestrator16.evaluate_project(args['project'],auto_discuss=args['auto_discuss'])
        if name=='orch-events':
            return orchestrator16.list_events(limit=args['limit'],project_id=args['project'])
        if name=='orch-recover':
            return orchestrator16.recover_stale_tasks(args['project'],stale_seconds=args['stale_seconds'])
        if name=='orch-route':
            return orchestrator16.adaptive_route(
                args['difficulty'],project_id=args['project'],manual_provider=args['manual_provider'],
            )
        if name=='orch-modes':
            return {'working_modes':list(orchestrator16.WORKING_MODES)}
        if name=='orch-workspace':
            return orchestrator16.project_workspace(args['project'])
        if name=='orch-hyp-add':
            return orchestrator16.register_hypothesis(
                args['project'],args['statement'],complexity_level=args['complexity'],linked_task_id=args['task'],
            )
        if name=='orch-hyp-advance':
            return orchestrator16.advance_hypothesis(
                args['id'],args['stage'],evidence_summary=args['evidence'],decision=args['decision'],
            )
    if name.startswith('schedule-'):
        import scheduler15
        if name=='schedule-list':
            return scheduler15.list_schedules()
        if name=='schedule-add':
            return scheduler15.upsert(
                args['id'], args['kind'], args['topic'],
                interval_s=args['interval'], daily_at=args['daily'],
                config=json.loads(args['config']), enabled=not args['disabled']
            )
        if name=='schedule-toggle':
            return scheduler15.set_enabled(args['id'], args['state']=='enable')
        if name=='schedule-remove':
            return scheduler15.remove(args['id'])
        if name=='schedule-run':
            return scheduler15.run_one(args['id'], force=True)
        if name=='schedule-history':
            return scheduler15.history(args['id'], args['limit'])
        if name=='schedule-tick':
            return scheduler15.tick()
    if name=='agy-models':
        import accounts
        result=accounts.agy_models()
        if result is None:raise ValueError('無法確認本機 Antigravity 模型清單')
        return result
    if name=='workspace-set':
        return request('/workspace11',{'action':'configure','topic':args['topic'],
                       'settings':{'path':args['path']}},base)
    if name=='ci-refresh':
        import ci14
        repair=args.pop('repair')
        reproduce=args.pop('reproduce')
        if reproduce and not repair:raise ValueError('--reproduce 需要 --repair')
        return ci14.repair(**args,reproduce=[json.loads(raw) for raw in reproduce]) if repair else ci14.refresh(**args)
    if name.startswith('codebase-'):
        import codebase14
        action=name.removeprefix('codebase-')
        if action=='status':return codebase14.status(args['topic'])
        return codebase14.invoke(args.pop('topic'),action,**args)
    if name in ('discover','factory-check','factory-review','factory-approve'):
        import factory14,tools14,studio
        if name=='discover':
            return factory14.discover()
        if name=='factory-check':
            spec=factory14.read(args['file'])
            return {'id':spec['id'],'sha256':tools14.digest(spec),'syntax_valid':True,'verified':False}
        if name=='factory-review':
            result=factory14.review(studio.ROOT,args['file'])
            if not result['passed']:
                raise ValueError('Docker 測資比對失敗；紀錄：'+result['evidence'])
            return result
        return tools14.approve_factory(studio.ROOT,args['topic'],args['file'],args['sha256'])
    if name in ('recipe-review','recipe-approve','recipe-revoke'):
        import tools14,studio
        if name=='recipe-review':
            spec=tools14.read_proposal(args['file'])
            return {'recipe':spec,'fixture_valid':True,'sha256':tools14.digest(spec),
                    'notice':'僅驗證 fixture；尚未呼叫真實端點'}
        if name=='recipe-revoke':
            return tools14.revoke(studio.ROOT,args['topic'],args['tool'],args['sha256'])
        return tools14.approve(studio.ROOT,args['topic'],args['file'],args['sha256'])
    if name=='tools':
        return [{'name':key,'arguments':list(fields),'description':description,
                 'effect':'read' if key in ('topics','jobs','status','dashboard','workspace','notices','capabilities','arena','memory-status') else
                 'local-file' if key=='export' else 'state-change'}
                for key,(_,_,fields,description) in COMMANDS.items()]
    endpoint,action,_,_=COMMANDS[name]
    output=args.pop('output',None)
    if name=='submit':
        args.update(managed=True,adaptive=True,workflow='duo-agent',prefer='o',
                    gm=os.environ.get('DUO_GEMINI_MODEL','gemini-4-neon-high'),
                    cm=os.environ.get('DUO_CLAUDE_MODEL',''),third=bool(os.environ.get('DUO_CLAUDE_MODEL')))
    result=request(endpoint,{'action':action,**args},base)
    if name=='export':
        data=base64.b64decode(result,validate=True)
        with Path(output).open('xb') as handle:
            handle.write(data)
        return {'output':output,'bytes':len(data)}
    return result


if __name__=='__main__':
    try:
        print(json.dumps({'ok':True,'result':run()},ensure_ascii=False))
    except (ValueError,OSError,KeyError) as exc:
        print(json.dumps({'ok':False,'error':str(exc)},ensure_ascii=False))
        sys.exit(1)
