"""Opt-in Orca terminal transport; Duo retains the only execution journal.

The operator registers a dedicated local Orca workspace on the Ubuntu host.
Never create/delete worktrees, launch a second agent scheduler, or send arbitrary
terminal input. A worker command contains only local executable/file paths.
"""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile


def configuration():
    if os.name != "posix":
        raise ValueError("Orca 執行器須在中央 Linux/macOS 主機使用")
    # On Linux /usr/bin/orca is commonly the GNOME screen reader.
    binary = shutil.which("orca-ide" if sys.platform.startswith("linux") else "orca")
    if not binary:
        raise ValueError("找不到 Orca IDE CLI；請先在 Orca 設定中註冊 CLI")
    raw = os.environ.get("DUO_ORCA_WORKSPACE", "")
    path = Path(raw).expanduser()
    if not raw or not path.is_absolute() or not path.is_dir():
        raise ValueError("請設定 DUO_ORCA_WORKSPACE 為已登錄的獨立本機 Orca 工作區")
    return binary, str(path.resolve())


def launch(folder, name, argv, workspace):
    """Call documented terminal create once; callers own the durable claim."""
    binary, _ = configuration()
    if not Path(workspace).is_absolute() or not Path(workspace).is_dir():
        raise ValueError("原先 Orca 工作區無法使用")
    # An explicit local host and path avoid an active remote worktree. Remove
    # inherited routing selectors; the request folder remains on this host.
    env = {k: v for k, v in os.environ.items() if not k.startswith("ORCA_")}
    command = "cd " + shlex.quote(str(folder.resolve())) + " && exec " + shlex.join(argv)
    args = [binary, "terminal", "create", "--environment", "local", "--worktree",
            "path:" + workspace, "--title", name, "--command", command, "--json"]
    with tempfile.TemporaryFile() as output:
        proc = subprocess.run(args, cwd=workspace, env=env, stdout=output,
                              stderr=subprocess.DEVNULL, timeout=20, check=False)
        output.seek(0)
        raw = output.read(128001)
    if proc.returncode:
        try:
            data = json.loads(raw) if len(raw) <= 128000 else {}
        except ValueError:
            data = {}
        err = data.get("error") if isinstance(data, dict) and data.get("ok") is False else None
        if isinstance(err, dict):
            code = str(err.get("code") or "").strip()[:80]
            msg = str(err.get("message") or "").strip()[:300]
            sent = err.get("data", {}).get("requestSent") if isinstance(err.get("data"), dict) else None
            detail = f"Orca 啟動失敗（{code}）：{msg}" if code and msg else (msg or "Orca launch 未確認；不自動重試")
            out = {"exit": proc.returncode, "detail": detail}
            if code:
                out["code"] = code
            if isinstance(sent, bool):
                out["request_sent"] = sent
            return out
        return {"exit": proc.returncode, "detail": "Orca launch 未確認；不自動重試"}
    try:
        data = json.loads(raw) if len(raw) <= 128000 else {}
        handle = data["result"]["terminal"]["handle"]
        if not isinstance(handle, str) or not 0 < len(handle) <= 500:
            raise ValueError("invalid handle")
    except (ValueError, KeyError, TypeError):
        return {"exit": None, "detail": "Orca terminal handle 未確認；不自動重試"}
    return {"exit": 0, "handle": handle, "detail": "Orca terminal created; worker result pending"}
