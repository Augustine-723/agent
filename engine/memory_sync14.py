"""Explicitly enabled Git sync for append-only generated Markdown entries."""
import json
from pathlib import Path
import subprocess
from shared_memory14 import Vault, _text


def autosync(vault, remote="origin"):
    root=vault.root
    def git(*args):
        reply=subprocess.run(["git","-C",str(root),*args],capture_output=True,text=True,
                             encoding="utf-8",errors="replace",timeout=30,check=False)
        if reply.returncode:
            raise RuntimeError("git "+args[0]+" failed; check vault locally")
        return reply.stdout
    try:
        if Path(git("rev-parse","--show-toplevel").strip()).resolve()!=root:
            return {"status":"review-required","reason":"Vault needs dedicated Git repository"}
        lock=Path(git("rev-parse","--absolute-git-dir").strip())/"duo-memory-sync.lock"
        try:
            lock.mkdir()
        except FileExistsError:
            return {"status":"busy"}
        try:
            paths=[]
            for row in git("status","--porcelain=v1","-z","--untracked-files=all").split("\0"):
                if not row:
                    continue
                if not row.startswith("?? "):
                    return {"status":"review-required","reason":"Tracked/index changes need operator review"}
                rel=Path(row[3:])
                path=root/rel
                try:
                    raw=vault._read(path).decode("utf-8")
                    meta=json.loads(raw.splitlines()[0][10:-4])
                    project=meta["project"]
                    if (path!=vault.folder(project,"entries")/(meta["id"]+".md")
                            or meta["kind"] not in ("progress","handoff","proposal")):
                        raise ValueError("not generated entry")
                    entry=next(e for e in vault.entries(project) if e["id"]==meta["id"])
                    _text(entry["text"])
                except (ValueError,OSError,KeyError,StopIteration,TypeError,IndexError):
                    return {"status":"review-required","reason":"Unreviewed or invalid vault files"}
                paths.append(rel.as_posix())
            if paths:
                git("add","--",*paths)
                git("commit","-m","Duo: save shared memory entries","--",*paths)
            from shared_memory_cli14 import sync
            return sync(root,remote)
        finally:
            lock.rmdir()
    except (RuntimeError,OSError,ValueError,subprocess.TimeoutExpired):
        return {"status":"local-only","reason":"Sync unavailable; local data retained. Inspect Git status."}
