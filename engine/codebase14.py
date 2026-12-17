"""Optional local adapter to upstream codebase-memory-mcp (no duplicate graph DB).

Only operator commands; never automatically install, index, or let a model
submit graph query language or arbitrary executable options.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import studio
import workspace11


def status(topic):
    cfg=workspace11.options(topic)
    path=workspace11.mounted(cfg)
    return {"installed":bool(shutil.which("codebase-memory-mcp")),
            "workspace_bound":path is not None,"cache_exists":cache(topic).is_dir()}


def cache(topic):
    return workspace11.topic_root(topic)/"codebase-cache14"


def invoke(topic, action, *, project=None, symbol=None):
    cfg=workspace11.options(topic)
    root=workspace11.mounted(cfg)
    if not root:
        raise ValueError("先設定主機專案工作區；索引不會自動建立")
    binary=shutil.which("codebase-memory-mcp")
    if not binary:
        raise ValueError("未安裝 codebase-memory-mcp；保留既有檔案索引")
    if action=="index":
        args=["index_repository","--repo-path",str(root)]
        timeout=300
    elif action=="list":
        args=["list_projects"]
        timeout=30
    elif action=="search":
        if not isinstance(project,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,159}",project):
            raise ValueError("請提供 list_projects 回傳的專案名稱")
        if not isinstance(symbol,str) or not re.fullmatch(r"[A-Za-z0-9_.$:]{1,100}",symbol):
            raise ValueError("只接受程式符號，不接受任意正規表達式")
        args=["search_graph","--project",project,"--name-pattern",re.escape(symbol)]
        timeout=30
    else:
        raise ValueError("未授權圖譜操作")
    folder=cache(topic)
    if folder.is_symlink():
        raise ValueError("圖譜快取不能是符號連結")
    folder.mkdir(mode=0o700,exist_ok=True)
    # Avoid forwarding provider API keys. The cache is scoped by topic, not a
    # security boundary against other processes running as the same OS account.
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(
        ("OPENAI_","ANTHROPIC_","GOOGLE_","GEMINI_","AGY_","CODEX_API","CODEX_ACCESS","CBM_"))}
    env["CBM_CACHE_DIR"]=str(folder)
    # Use full JSON envelope, not compact tree text. Limit response before parsing.
    with tempfile.TemporaryFile() as output:
        result=subprocess.run([binary,"cli","--json",*args],cwd=root,env=env,
                              stdout=output,stderr=subprocess.DEVNULL,timeout=timeout,check=False)
        if result.returncode:
            raise ValueError("圖譜操作未成功；核對已安裝版本與索引狀態")
        output.seek(0)
        raw=output.read(128_001)
    if len(raw)>128_000:
        raise ValueError("圖譜回覆超出上限，請縮小符號範圍")
    try:
        data=json.loads(raw)
    except (UnicodeError,ValueError) as exc:
        raise ValueError("圖譜 CLI 未回傳 JSON；核對版本") from exc
    if not isinstance(data,dict) or data.get("isError") or data.get("error"):
        raise ValueError("圖譜工具回傳錯誤或未知格式")
    return {"source":"codebase-memory-mcp","action":action,"result":data,
            "notice":"靜態索引參考資料；需核對原始碼與實際測試，不代表執行證據。"}
