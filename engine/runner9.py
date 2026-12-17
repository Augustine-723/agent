"""Bounded, no host mounts. Only use the trusted bootstrap inside the container."""
import json, subprocess, uuid
import lab, tempfile, shutil, zip91

PROFILES={'standard':'python:3.12-slim','sumo':'duo-sumo:6','torch':'duo-torch:6'}
BOOT=r"""
import pathlib,sys,json,subprocess,os,re,stat
root=pathlib.Path('/tmp/work')
root.mkdir()
os.chdir(root)
source=sys.stdin.buffer
files,sizes,*entry=json.loads(source.readline())
for name,length in sizes.items():
    path=pathlib.Path(name)
    path.parent.mkdir(exist_ok=True,parents=True)
    with path.open('wb') as f:
        while length:
            block=source.read(min(length,262144))
            if not block:raise ValueError('Missing data')
            f.write(block)
            length-=len(block)
for name,body in files.items():
    path=pathlib.Path(name)
    path.parent.mkdir(exist_ok=True,parents=True)
    path.write_text(body,encoding='utf8')
work=(root/(entry[0] if entry else 'run.py')).parent
os.chdir(work)
out=work/'out'
out.mkdir()
proc=subprocess.Popen([sys.executable,'-B','-u','run.py'],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
log=proc.stdout.read(65537)
if len(log)>65536:
    proc.kill()
    log=log[:65536]+b'\nOutput limit exceeded'
rc=proc.wait()
files={}
total=0
if not out.is_symlink() and out.is_dir():
    for path in out.iterdir():
        if not re.fullmatch(r'[\w -][\w .-]{0,96}\.(csv|txt|json|md)',path.name,re.I):continue
        if not stat.S_ISREG(path.lstat().st_mode) or path.resolve().parent!=out:continue
        total+=path.stat().st_size
        if total>2000000 or len(files)>=20:raise ValueError('Output size limit')
        files[path.name]=path.read_text(encoding='utf-8-sig')
print(json.dumps(dict(exit=rc,log=log.decode('utf8','replace'),files=files)))
"""
def run(files,profile,assets=None,entry='run.py'):
    if entry not in files or entry.split('/')[-1]!='run.py':raise ValueError('執行入口錯誤')
    assets=assets or {}
    zip91.validate_assets(assets)
    lab.local_docker()
    name='duo9-'+uuid.uuid4().hex
    cmd=['docker','run','--rm','--pull=never','--name',name,'--network=none','--read-only',
         '--cap-drop=ALL','--security-opt=no-new-privileges','--memory=1536m','--cpus=2',
         '--pids-limit=64','--user=65534:65534','--log-driver=none','--tmpfs=/tmp:rw,noexec,nosuid,size=128m',
         '--workdir=/tmp','-i',PROFILES[profile],'python','-IB','-c',BOOT]
    try:
        with tempfile.TemporaryFile() as data:
            sizes={n:zip91.asset(k).stat().st_size for n,k in assets.items()}
            data.write((json.dumps([files,sizes,entry])+'\n').encode())
            for key in assets.values():
                with zip91.asset(key).open('rb') as src:shutil.copyfileobj(src,data)
            data.seek(0)
            p=subprocess.run(cmd,stdin=data,capture_output=True,timeout=600)
    except subprocess.TimeoutExpired:
        subprocess.run(['docker','rm','-f',name],capture_output=True,timeout=15)
        raise ValueError('Docker 超過 10 分鐘，請縮小實驗')
    if p.returncode:
        raise ValueError('請確認本機映像或輸出格式。'+p.stderr.decode(errors='replace')[-450:])
    try:return json.loads(p.stdout)
    except ValueError:raise ValueError('Docker 回傳格式錯誤')
