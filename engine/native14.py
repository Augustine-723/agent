"""Codex edits a disposable copy; Duo verifies and delivers the resulting files."""
import json
import re
from pathlib import Path
import subprocess

import accounts
import implementation113
import research117
import workspace11


def prepare(folder, owner):
    plan=owner['assistant118']['plan']
    targets=plan['target_files']
    implementation113.validate({name:'' for name in targets})
    cfg,entries,_=research117.workspace(owner)
    if cfg.get('action')=='analysis':
        raise ValueError('目前工作區僅授權唯讀分析')
    selected={}
    size=0
    for name,path in entries.items():
        if (Path(name).suffix.lower() not in implementation113.SOURCE or
                workspace11.kind(name)!='text' and name not in targets):
            continue
        length=path.stat().st_size
        if length>512_000 or size+length>16_000_000:
            if name in targets:
                raise ValueError('原始目標檔太大，請拆小工作：'+name)
            continue
        selected[name]=path
        size+=length
    if any(name in entries and name not in selected for name in targets):
        raise ValueError('規劃的原始目標檔未納入隔離副本')
    baseline=workspace11.make_snapshot(selected,folder/'edit-copy')
    request=research117.read_json(folder/'request.json')
    request['native']={'targets':targets,'baseline':baseline}
    research117.atomic(folder/'request.json',request)


def collect(work, settings):
    baseline=settings['baseline']
    targets=set(settings['targets'])
    files={}
    for path in work.rglob('*'):
        if path.is_symlink():
            raise ValueError('候選工作區包含符號連結')
        if path.is_dir():
            continue
        name=path.relative_to(work).as_posix()
        if not path.is_file() or name not in baseline and name not in targets:
            raise ValueError('候選新增未授權檔案：'+name)
        digest=research117.path_hash(path)
        if baseline.get(name)==digest:
            continue
        if name not in targets:
            raise ValueError('候選修改超出規劃：'+name)
        if path.stat().st_size>5_000_000:
            raise ValueError('候選檔案太大：'+name)
        files[name]=path.read_bytes().decode('utf-8')
    if any(not (work/name).is_file() for name in baseline):
        raise ValueError('候選刪除了原始檔案')
    implementation113.validate(files)
    return files


def check_inputs(folder, owner):
    request=research117.read_json(folder/'request.json')
    if not isinstance(request,dict):
        raise ValueError('Herdr 原始請求遺失')
    settings=request.get('native')
    if not settings:
        return
    _,entries,_=research117.workspace(owner)
    baseline=settings['baseline']
    for name,digest in baseline.items():
        if name not in entries or research117.path_hash(entries[name])!=digest:
            raise ValueError('原始專案已變更，請重新規劃：'+name)
    for name in settings['targets']:
        if name not in baseline and name in entries:
            raise ValueError('原本待新增的檔案已存在：'+name)


def edit(folder, request):
    import agent9
    work=folder/'edit-copy'
    _,cmd,env=accounts.resolve('o')
    env={key:value for key,value in env.items() if not key.startswith('HC_')}
    login=subprocess.run(cmd+['login','status'],capture_output=True,cwd=work,env=env,timeout=20)
    message=re.sub(r'\x1b\[[0-9;]*m','',(login.stdout+login.stderr).decode(errors='replace').lower())
    if login.returncode or 'not logged' in message or 'api key' in message or not re.search(
            r'(?m)^\s*logged in (?:with|using) chatgpt\b',message):
        raise ValueError('請先確認 Codex 使用 ChatGPT 訂閱登入')
    model=request['model']
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,95}',model):
        raise ValueError('Codex 模型 ID 無效')
    prompt=(request['prompt']+'\n此模式有隔離的程式副本。直接在目前目錄編輯計畫 target_files；'
            '只使用檔案編輯與閱讀工具，正式測試由 Duo 執行。禁止啟動其他 Agent、修改外部檔案或新增範圍外內容。'
            '最後回傳同一個 action:task 的 JSON，changes 填空物件 {}，Duo 將從實際差異取得 changes。')
    result=subprocess.run(cmd+['exec','--ephemeral','--skip-git-repo-check','--sandbox','workspace-write',
                               '-c','approval_policy="never"','-c','sandbox_workspace_write.network_access=false',
                               '-c','sandbox_workspace_write.writable_roots=[]',
                               '-c','model_reasoning_effort="medium"','--model',model,'-'],
                          input=prompt.encode(),capture_output=True,cwd=work,env=env,timeout=300)
    if result.returncode:
        diagnostic=result.stderr.decode(errors='replace')[-600:]
        if re.search(accounts.QUOTA_ERROR,diagnostic,re.I):
            raise accounts.Exhausted(diagnostic)
        raise ValueError('Codex 原生實作失敗：'+diagnostic)
    decision=agent9.parse_decision(result.stdout.decode(errors='replace').strip())
    if decision['action']!='task':
        raise ValueError('原生實作需提交可執行任務')
    decision['changes']=collect(work,request['native'])
    return json.dumps(decision,ensure_ascii=False)
