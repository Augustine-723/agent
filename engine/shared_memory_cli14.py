"""User-only review and Git sync; not exposed in MCP tool list."""
import argparse
import hashlib
import json
import sqlite3
import subprocess
from pathlib import Path
from shared_memory14 import Vault


def sync(root, remote="origin"):
    root=Path(root).expanduser().resolve()
    def git(*args):
        proc=subprocess.run(["git","-C",str(root),*args],capture_output=True,text=True,timeout=120,check=False)
        if proc.returncode:
            raise RuntimeError(f"git {args[0]} failed: {proc.stderr[-1000:]}")
        return proc.stdout.strip()
    if Path(git("rev-parse","--show-toplevel")).resolve()!=root:
        raise ValueError("vault must be its own Git repository")
    if git("status","--porcelain"):
        raise ValueError("commit reviewed Markdown changes before sync")
    if not remote.isalnum() and remote!="origin":
        raise ValueError("invalid remote name")
    branch=git("symbolic-ref","--short","HEAD")
    git("fetch",remote)
    # No reset, force push, automatic conflict resolution or credential copying.
    git("merge","--no-edit",f"{remote}/{branch}")
    git("push",remote,branch)
    return {"status":"synced","revision":git("rev-parse","HEAD")}


def legacy_preview(db):
    path=Path(db).expanduser().resolve()
    with sqlite3.connect(path.as_uri()+"?mode=ro",uri=True) as c:
        return [dict(project=topic or None,key=label,text=body,revision=revision)
                for topic,label,body,revision in c.execute(
                    "SELECT topic,label,body,revision FROM duo_memory14 WHERE body<>'' ORDER BY topic,name")]


def legacy_import(vault, db):
    """Non-destructive import into pending proposals; never copy tombstones or credentials."""
    report={"imported":0,"existing":0,"rejected":[]}
    for row in legacy_preview(db):
        key="legacy-"+hashlib.sha256(row["key"].casefold().encode()).hexdigest()[:24]
        text=f"Legacy memory: {row['key']}\n\n{row['text']}"
        try:
            if any(e["kind"]=="proposal" and e["key"]==key and e["text"]==text
                   for e in vault.entries(row["project"])):
                report["existing"]+=1
                continue
            vault.save(row["project"],text,"proposal",key)
            report["imported"]+=1
        except ValueError as exc:
            report["rejected"].append({"project":row["project"],"key":row["key"],"reason":str(exc)})
    return report


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--vault",default="~/Duo-Memory")
    parser.add_argument("--project")
    sub=parser.add_subparsers(dest="action",required=True)
    sub.add_parser("status")
    sub.add_parser("audit", help="Inspect all vault namespaces without changing files")
    sync_p=sub.add_parser("sync")
    sync_p.add_argument("--remote",default="origin")
    review=sub.add_parser("review")
    review.add_argument("ref")
    review.add_argument("decision",choices=("accept","reject"))
    resolve=sub.add_parser("resolve")
    resolve.add_argument("key")
    resolve.add_argument("file",type=Path)
    resolve.add_argument("refs",nargs="+")
    handoff=sub.add_parser("resolve-handoff")
    handoff.add_argument("file",type=Path)
    handoff.add_argument("refs",nargs="+")
    migration=sub.add_parser("legacy-preview")
    migration.add_argument("db")
    migration_import=sub.add_parser("legacy-import")
    migration_import.add_argument("db")
    args=parser.parse_args()
    vault=Vault(args.vault)
    if args.action=="status":
        result=dict(status=vault.status(args.project),decisions=vault.decisions(args.project))
    elif args.action=="audit":
        result=vault.audit()
    elif args.action=="sync":
        result=sync(args.vault,args.remote)
    elif args.action=="legacy-preview":
        result=legacy_preview(args.db)
    else:
        # Keep approval actions outside MCP. The user must run this interactively.
        if input("Confirm that you reviewed the original records (type APPROVE): ")!="APPROVE":
            raise SystemExit("No changes saved.")
        if args.action=="legacy-import":
            result=legacy_import(vault,args.db)
        elif args.action=="review":
            result=vault.review_proposal(args.project,args.ref,args.decision=="accept")
        elif args.action=="resolve":
            result=vault.resolve_decision(args.project,args.key,args.file.read_text(encoding="utf-8"),args.refs)
        else:
            result=vault.resolve_handoff(args.project,args.file.read_text(encoding="utf-8"),args.refs)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
