"""Read-only environment inventory and deliberately conservative Docker blueprint."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys

MANIFESTS=("Dockerfile","compose.yaml","docker-compose.yml","requirements.txt",
           "requirements.lock","pyproject.toml","uv.lock","poetry.lock",
           "environment.yml","environment.yaml","package.json","package-lock.json",
           "Cargo.toml","Cargo.lock","go.mod","go.sum")
TOOLS=("docker","git","codex","agy","claude","sumo","ros2","ffmpeg","nvidia-smi","codebase-memory-mcp","orca-ide")
BASE=re.compile(r"[a-zA-Z0-9._/:-]+@sha256:[a-f0-9]{64}")


def _hash(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>8_000_000:
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(workspace, python=sys.executable):
    root=Path(workspace).expanduser().resolve()
    if not root.is_dir():
        raise ValueError("workspace does not exist")
    # Explicitly selected interpreter; do not source environments, import project code or install.
    interpreter=str(Path(python).expanduser().absolute())
    if not Path(interpreter).is_file():
        raise ValueError("Python interpreter not found")
    code=("import sys,json,importlib.metadata as m;"
          "print(json.dumps({'python':sys.version.split()[0],"
          "'packages': sorted([(d.metadata.get('Name',''),d.version) for d in m.distributions()])}))")
    proc=subprocess.run([interpreter,"-I","-c",code],capture_output=True,text=True,timeout=20,check=False)
    if proc.returncode!=0:
        raise ValueError("Python inventory failed (no packages installed)")
    versions=json.loads(proc.stdout)
    # No URLs, environment variables, paths to credentials or pip freeze VCS URLs.
    versions["packages"]=[p for p in versions["packages"] if re.fullmatch(r"[A-Za-z0-9_.-]+",p[0])
                          and re.fullmatch(r"[A-Za-z0-9_.+!-]+",p[1])]
    gpu={"status":"not-detected"}
    if shutil.which("nvidia-smi"):
        try:
            result=subprocess.run(["nvidia-smi","--query-gpu=name,driver_version,memory.total",
                                   "--format=csv,noheader"],capture_output=True,text=True,timeout=8)
            gpu={"status":"reported" if result.returncode==0 else "probe-failed",
                 "devices":result.stdout.strip().splitlines()[:16] if result.returncode==0 else []}
        except (OSError,subprocess.TimeoutExpired):
            gpu={"status":"probe-failed"}
    return {"schema":1,"host":{"system":platform.system(),"architecture":platform.machine(),
                               "gpu":gpu,"tools":{x:bool(shutil.which(x)) for x in TOOLS}},
            "python":versions,"manifests":{name:d for name in MANIFESTS if (d:=_hash(root/name))},
            "notes":["Inventory only; GPU framework operations and licenses need target-host verification.",
                     "Do not sync OAuth, license files, environment variables or private credentials."]}


def docker_blueprint(base, lock):
    """Only produce a candidate with a pinned image and a hash-locked requirements file.
    Never overwrite a project's existing Dockerfile or install on the host."""
    if not BASE.fullmatch(base):
        raise ValueError("base must be explicitly pinned by sha256 digest")
    path=Path(lock)
    if path.name!="requirements.lock" or not _hash(path):
        raise ValueError("provide an existing requirements.lock")
    rows=[line.strip() for line in path.read_text(encoding="utf-8").splitlines()
          if line.strip() and not line.lstrip().startswith("#")]
    # Narrow supported format. Reject URL/VCS/local paths, index/installer options and unpinned entries.
    rule=r"[A-Za-z0-9_.-]+==[A-Za-z0-9_.+!-]+(?:\s+--hash=sha256:[a-f0-9]{64})+"
    if not rows or any(not re.fullmatch(rule,line) for line in rows):
        raise ValueError("lock must contain exact version and sha256 hashes on each non-comment line")
    return (f"FROM {base}\nWORKDIR /app\nCOPY requirements.lock /tmp/requirements.lock\n"
            "RUN python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r /tmp/requirements.lock\n"
            "RUN mkdir -p /app && chown 65534:65534 /app\nUSER 65534:65534\n")


def main():
    p=argparse.ArgumentParser();p.add_argument("workspace")
    p.add_argument("--python",default=sys.executable);p.add_argument("--base")
    args=p.parse_args()
    data=inventory(args.workspace,args.python)
    if args.base:
        data["dockerfile_candidate"]=docker_blueprint(args.base,Path(args.workspace)/"requirements.lock")
    print(json.dumps(data,ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()
