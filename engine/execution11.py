"""Workspace environment selection and bounded, streamed subprocess execution."""
import collections
import contextlib
import json
import os
from pathlib import Path, PurePosixPath
import queue
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid

import workspace11 as ws

IMAGE = {'intersection':'duo-intersection:11','tensorflow':'duo-tensorflow:11',
         'torch':'duo-torch:6','sumo':'duo-sumo:6','gym':'duo-gym:11','python':'python:3.12-slim'}
PACKAGES = {'tensorflow':'tensorflow','tensorflow-cpu':'tensorflow','tensorflow-intel':'tensorflow',
            'highway-env':'highway_env','gymnasium':'gymnasium','gym':'gym','torch':'torch',
            'torchvision':'torchvision','traci':'traci','sumolib':'sumolib','numpy':'numpy'}
FILES_ROOT = Path(__file__).resolve().parent


class Blocked(ValueError):
    def __init__(self,message,code='workspace'):
        super().__init__(message)
        self.code=code


def project_prefix(entries,cfg):
    if cfg.get('entry'):
        prefix=PurePosixPath(cfg['entry']).parent.as_posix()
        return '' if prefix=='.' else prefix
    preferred=[n for n in entries if PurePosixPath(n).name=='test_model.py']
    if not preferred:
        preferred=[n for n in entries if PurePosixPath(n).name=='requirements.txt']
    if not preferred:return ''
    # A runnable course package outranks a code-only copy inside a handoff.
    preferred.sort(key=lambda n:(
        (str(PurePosixPath(n).parent/'submission/models/best_model.keras') not in entries),
        n.count('/'),n.casefold()))
    p=PurePosixPath(preferred[0]).parent.as_posix()
    return '' if p=='.' else p


def relative(prefix,name):
    return f'{prefix}/{name}' if prefix else name


def requirements(entries,prefix):
    path=entries.get(relative(prefix,'requirements.txt'))
    if not path:return []
    lines=[]
    for line in ws.read_text(path,65536).splitlines():
        line=line.split('#',1)[0].strip()
        if not line:continue
        if line.startswith('-') or '@' in line:
            raise Blocked('requirements.txt 使用額外來源、巢狀需求或直接網址。請使用已建立的環境與一般套件需求。','dependencies')
        if re.fullmatch(r'[A-Za-z0-9_.-][A-Za-z0-9_.-]*(?:\[[\w.,-]+\])?(?:[ \t]*[<>=!~].+|[ \t]*;.+)?',line):
            lines.append(line)
        else:raise Blocked('無法辨識 requirements.txt 的一行：'+line[:100],'dependencies')
    return lines


def _scoped_py_files(entries, prefix, scope):
    """Collect .py files in scope plus transitively imported local .py modules."""
    py_by_stem = {}
    for name in entries:
        if not name.endswith('.py') or (prefix and not name.startswith(prefix + '/')):
            continue
        stem = Path(name).stem
        py_by_stem.setdefault(stem, []).append(name)
    queue = [n for n in scope if n in entries and n.endswith('.py')]
    visited = set()
    while queue:
        cur = queue.pop(0)
        if cur in visited:
            continue
        visited.add(cur)
        sample = ws.read_text(entries[cur], 16000)
        for hit in re.finditer(r'(?m)^\s*(?:import|from)\s+([A-Za-z_][A-Za-z0-9_.]*)', sample):
            mod = hit[1].split('.')[0]
            for cand in py_by_stem.get(mod, ()):
                if cand not in visited:
                    queue.append(cand)
    return visited


def identify(entries,cfg,*,scope=None):
    if not entries:raise Blocked('工作區沒有檔案。請指定專案目錄或上傳附件。','files')
    prefix=project_prefix(entries,cfg)
    scoped = None
    if scope:
        scoped = _scoped_py_files(entries, prefix, set(scope))
    use_scope = bool(scoped)
    declared = [] if (use_scope and relative(prefix, 'requirements.txt') not in set(scope)) else requirements(entries, prefix)
    imports=set()
    scan_names = scoped if use_scope else entries.keys()
    for name in scan_names:
        path = entries[name]
        if not name.endswith('.py') or (prefix and not name.startswith(prefix+'/')):continue
        sample=ws.read_text(path,16000)
        for hit in re.finditer(r'(?m)^\s*(?:import|from)\s+(tensorflow|highway_env|torch|gymnasium|gym|traci|sumolib)\b',sample):
            imports.add(hit[1])
    names={re.match(r'[\w.-]+',x)[0].lower().replace('_','-') for x in declared}
    modules=imports|{PACKAGES[name] for name in names if name in PACKAGES}
    intersection = 'highway_env' in modules and (
        relative(prefix,'test_model.py') in entries or any('intersection' in n.lower() for n in entries))
    has_sumocfg = any(n.endswith('.sumocfg') for n in entries)
    if intersection:
        modules.update(('tensorflow','highway_env','gymnasium'))
        family='intersection'
    elif 'tensorflow' in modules:family='tensorflow'
    elif 'torch' in modules:family='torch'
    elif modules.intersection(('traci','sumolib')) or has_sumocfg:family='sumo'
    elif modules.intersection(('gym','gymnasium','highway_env')):family='gym'
    else:family='python'
    return {'prefix':prefix,'requirements':declared,'modules':sorted(modules),'family':family}


PROBE = r'''
import importlib, importlib.metadata, json, shutil, sys
requirements,modules,cpu,family=json.loads(sys.argv[1])
missing=[]
versions={}
gpus={}
if requirements:
    from packaging.requirements import Requirement
    for requirement in requirements:
        req=Requirement(requirement)
        if req.marker and not req.marker.evaluate():continue
        version=None
        alternatives={'tensorflow':['tensorflow-cpu','tensorflow-intel'],'tensorflow-cpu':['tensorflow']}
        for pkg in [req.name]+alternatives.get(req.name,[]):
            try:version=importlib.metadata.version(pkg);break
            except importlib.metadata.PackageNotFoundError:continue
        if not version or (req.specifier and not req.specifier.contains(version,prereleases=True)):
            missing.append(requirement+(f' (installed {version})' if version else ''))
for name in modules:
    try:
        mod=importlib.import_module(name)
        versions[name]=getattr(mod,'__version__','import OK')
        if name=='tensorflow':gpus[name]=[x.name for x in mod.config.list_physical_devices('GPU')]
        if name=='torch':gpus[name]=[mod.cuda.get_device_name(i) for i in range(mod.cuda.device_count())]
    except Exception as exc:missing.append(f'{name}: {exc}')
if family=='sumo' and not shutil.which('sumo'):missing.append('sumo binary')
print('DUO_PROBE='+json.dumps(dict(missing=missing,modules=versions,gpu=gpus,python=sys.version.split()[0])))
'''


def env_for(cfg,home=None):
    # Native execution is reserved for explicitly trusted sources. Avoid inheriting provider secrets.
    keep=('PATH','SYSTEMROOT','WINDIR','COMSPEC','USERPROFILE','HOME','TMP','TEMP','TMPDIR',
          'LANG','LC_ALL','LD_LIBRARY_PATH','CUDA_HOME','CUDA_PATH','NVIDIA_VISIBLE_DEVICES','CUDA_VISIBLE_DEVICES','SUMO_HOME')
    env={k:os.environ[k] for k in keep if k in os.environ}
    if home:
        env.update(HOME=str(home),USERPROFILE=str(home),TMPDIR=str(home),TMP=str(home),TEMP=str(home))
    env.update(PYTHONUNBUFFERED='1',PYTHONNOUSERSITE='1',SDL_VIDEODRIVER='offscreen',SDL_AUDIODRIVER='dummy',
               PYGAME_HIDE_SUPPORT_PROMPT='1',TF_CPP_MIN_LOG_LEVEL='2')
    if cfg['gpu']=='cpu':env['CUDA_VISIBLE_DEVICES']='-1'
    return env


def hardware():
    if not shutil.which('nvidia-smi'):return []
    try:
        p=subprocess.run(['nvidia-smi','--query-gpu=name,driver_version','--format=csv,noheader'],
                         capture_output=True,text=True,timeout=8,check=True)
        return p.stdout.strip().splitlines()[:16]
    except (OSError,subprocess.SubprocessError):return []


def docker_base(name,gpu,*,image=None,small=False):
    cmd=['docker','run','--rm','--pull=never','--name',name,'--network=none','--read-only',
         '--cap-drop=ALL','--security-opt=no-new-privileges','--pids-limit=256','--memory=12g','--shm-size=1g',
         '--tmpfs','/tmp:rw,noexec,nosuid,nodev,size=512m','--env','HOME=/tmp',
         '--env','PYTHONUNBUFFERED=1','--env','SDL_VIDEODRIVER=offscreen','--env','SDL_AUDIODRIVER=dummy',
         '--env','TF_CPP_MIN_LOG_LEVEL=2']
    if small:
        cmd[cmd.index('--pids-limit=256')]='--pids-limit=32'
        cmd[cmd.index('--memory=12g')]='--memory=256m'
        cmd[cmd.index('--shm-size=1g')]='--shm-size=32m'
        cmd[cmd.index('--tmpfs')+1]='/tmp:rw,noexec,nosuid,nodev,size=32m'
        cmd+=['--cpus','1']
    if hasattr(os,'getuid'):cmd+=['--user',f'{os.getuid()}:{os.getgid()}']
    if gpu:cmd+=['--gpus','all']
    else:cmd+=['--env','CUDA_VISIBLE_DEVICES=-1']
    return cmd+([image] if image else [])


def local_docker():
    import lab
    try:lab.local_docker()
    except (ValueError,OSError,subprocess.SubprocessError) as e:raise Blocked('本機 Docker 不可用：'+str(e),'environment') from e


def probe_command(cmd,cfg,cwd,name=None,*,overrides=None):
    try:
        p=subprocess.run(cmd,cwd=cwd,env={**env_for(cfg),**(overrides or {})},capture_output=True,text=True,errors='replace',timeout=90)
    except (OSError,subprocess.SubprocessError) as e:
        if name:remove_container(name)
        raise Blocked('環境檢查無法執行：'+str(e)[:350],'environment') from e
    if p.returncode:raise Blocked('環境檢查失敗：'+(p.stderr or p.stdout)[-550:],'environment')
    for line in reversed(p.stdout.splitlines()):
        if line.startswith('DUO_PROBE='):
            result=json.loads(line[len('DUO_PROBE='):])
            if not result['gpu'].get('tensorflow') and 'tensorflow' in result['modules']:
                result['tensorflow_diagnostic']=p.stderr[-900:]
            return result
    raise Blocked('環境未回報套件資訊','environment')


def cuda_package_paths(python,cfg,cwd):
    """Find CUDA library directories installed by this specific Python environment."""
    if not sys.platform.startswith('linux') or cfg['gpu']=='cpu':
        return {}
    source = """
import json, site, sys
from pathlib import Path
prefix=Path(sys.prefix).resolve()
libs=[]; bins=[]
for folder in site.getsitepackages():
    package=Path(folder)/'nvidia'
    for path in sorted(package.glob('*/lib')):
        resolved=path.resolve()
        if resolved.is_dir() and resolved.is_relative_to(prefix) and any(resolved.glob('*.so*')):
            libs.append(str(resolved))
    path=(package/'cuda_nvcc'/'bin').resolve()
    if path.is_relative_to(prefix) and (path/'ptxas').is_file():
        bins.append(str(path))
print(json.dumps({'libs':libs,'bins':bins}))
"""
    initial=env_for(cfg)
    try:
        proc=subprocess.run([python,'-I','-c',source],cwd=cwd,env=initial,
                            capture_output=True,text=True,check=True,timeout=15)
        located=json.loads(proc.stdout)
    except (OSError,ValueError,subprocess.SubprocessError):
        return {}
    overrides={}
    for key,folder in [('LD_LIBRARY_PATH','libs'),('PATH','bins')]:
        discovered=located.get(folder,[])
        if discovered:
            old=initial.get(key,'').split(os.pathsep)
            overrides[key]=os.pathsep.join(dict.fromkeys([*discovered,*(x for x in old if x)]))
    return overrides


def native_probe(binary,cfg,spec,cwd,hosts):
    args=json.dumps([spec['requirements'],spec['modules'],cfg['gpu']=='cpu',spec['family']])
    command=[binary,'-I','-c',PROBE,args]
    probe=probe_command(command,cfg,cwd)
    overrides={}
    if hosts and cfg['gpu']!='cpu' and 'tensorflow' in spec['modules'] and not probe['gpu'].get('tensorflow'):
        candidate=cuda_package_paths(binary,cfg,cwd)
        if candidate:
            try:
                second=probe_command(command,cfg,cwd,overrides=candidate)
                second['cuda_library_retry']=True
                if second['gpu'].get('tensorflow') and not second['missing']:
                    probe,overrides=second,candidate
                else:
                    probe['cuda_library_retry']=True
                    if second.get('tensorflow_diagnostic'):
                        probe['tensorflow_diagnostic']=second['tensorflow_diagnostic']
            except Blocked as error:
                probe['cuda_library_retry']=True
                probe['cuda_library_retry_error']=str(error)
    return probe,overrides


def choose(entries,mount,cfg,spec,cwd,*,generated=False):
    failures=[]
    native_fallback=None
    hosts=hardware()
    args=json.dumps([spec['requirements'],spec['modules'],cfg['gpu']=='cpu',spec['family']])
    if cfg['backend']!='docker' and cfg.get('trusted') and not generated:
        candidates=[]
        if cfg.get('python'):
            binary=Path(cfg['python']).expanduser()
            if not binary.is_absolute() or not binary.is_file():raise Blocked('找不到指定的 Python 解譯器','environment')
            candidates.append(str(binary))
        else:
            if mount:
                project=mount/spec['prefix']
                roots=(project,mount)
                for root in roots:
                    for folder in ('.venv','venv'):
                        for suffix in ('bin/python','Scripts/python.exe'):
                            candidate=root/folder/suffix
                            if candidate.is_file():candidates.append(str(candidate))
            candidates.append(sys.executable)
        for binary in dict.fromkeys(candidates):
            try:
                probe,overrides=native_probe(binary,cfg,spec,cwd,hosts)
                check_probe(probe,cfg,spec)
                selected=dict(backend='native',python=binary,probe=probe,nvidia=hosts,
                              gpu=has_gpu(probe,cfg,spec),runtime_paths=overrides)
                if cfg['backend']!='auto' or cfg['gpu']!='auto' or not hosts or selected['gpu']:
                    return selected
                native_fallback=selected
            except Blocked as e:failures.append(str(e))
        if cfg['backend']=='native':
            raise Blocked('本機 Python 不相容。'+' ｜ '.join(failures)[:850],'environment')
    elif cfg['backend']=='native':
        raise Blocked('本機 Python 只執行已授權的原始專案；模型生成程式需要 Docker。','environment')
    try:
        local_docker()
        if not cfg.get('image') and cfg['gpu']!='cpu' and hosts and spec['family'] in ('intersection','tensorflow','torch'):
            images=[IMAGE[spec['family']].replace(':','-gpu:'),IMAGE[spec['family']]]
        else:images=[cfg.get('image') or IMAGE[spec['family']]]
        for image in images:
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9./_:@-]{0,180}',image):raise Blocked('Docker 映像名稱格式無效','environment')
            gpu_options=([True] if cfg['gpu']=='require' else [True,False] if cfg['gpu']=='auto' and hosts else [False])
            for enable_gpu in gpu_options:
                name='duo11-probe-'+uuid.uuid4().hex
                try:
                    probe=probe_command(docker_base(name,enable_gpu,image=image)+['python','-I','-c',PROBE,args],cfg,cwd,name)
                    check_probe(probe,cfg,spec)
                    selected=dict(backend='docker',image=image,probe=probe,nvidia=hosts,gpu=enable_gpu and has_gpu(probe,cfg,spec))
                    if selected['gpu'] or native_fallback is None:return selected
                except Blocked as e:failures.append(str(e))
    except Blocked as e:failures.append(str(e))
    if native_fallback is not None:return native_fallback
    if not cfg.get('trusted') and cfg['backend']=='auto':failures.append('若專案可信，可在工作區設定啟用本機 Python。')
    raise Blocked('找不到相容環境。'+' ｜ '.join(dict.fromkeys(failures))[:1200],'environment')


def has_gpu(probe,cfg,spec):
    if cfg['gpu']=='cpu':return False
    framework='tensorflow' if spec['family'] in ('intersection','tensorflow') else 'torch' if spec['family']=='torch' else ''
    return bool(probe['gpu'].get(framework)) if framework else any(probe['gpu'].values())


def check_probe(probe,cfg,spec):
    if probe['missing']:raise Blocked('缺少或不相容的依賴：'+'、'.join(probe['missing'])[:700],'dependencies')
    if cfg['gpu']=='require' and not has_gpu(probe,cfg,spec):
        raise Blocked('指定的環境未能讓研究框架偵測 NVIDIA GPU。','gpu')


def remove_container(name):
    with contextlib.suppress(OSError,subprocess.SubprocessError):
        subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=8)


def terminate(p,name):
    if name:remove_container(name)
    if p.poll() is not None:return
    if os.name=='posix':
        with contextlib.suppress(ProcessLookupError):os.killpg(p.pid,signal.SIGTERM)
    else:p.terminate()
    try:p.wait(timeout=4)
    except subprocess.TimeoutExpired:
        if os.name=='posix':
            with contextlib.suppress(ProcessLookupError):os.killpg(p.pid,signal.SIGKILL)
        else:p.kill()
        p.wait()


def run(env,cfg,snapshot,prefix,entry,args,logfile,publish,cancel,*,observe=None,spawned=None):
    cwd=snapshot/prefix
    name=None
    if env['backend'] in ('native','tool'):
        home=logfile.parent/'runtime'
        home.mkdir(exist_ok=True)
        cmd=[env['python'],'-E','-s','-u','-B',entry,*args]
        effective={**env_for(cfg,home),**env.get('runtime_paths',{})}
    else:
        local_docker()
        name='duo11-run-'+uuid.uuid4().hex
        if ',' in str(snapshot.resolve()):raise Blocked('Docker 工作目錄路徑不可包含逗號')
        cmd=docker_base(name,env['gpu'],small=True) if env['backend']=='factory' else docker_base(name,env['gpu'])
        cmd+=[
            '--mount',f'type=bind,source={snapshot.resolve()},target=/work'+(',readonly' if env['backend']=='factory' else ''),
            '--workdir','/work'+('/'+prefix if prefix else ''),env['image'],
            'python','-u','-B',entry,*args]
        effective=env_for(cfg)
    started_at=time.time()
    p=subprocess.Popen(cmd,cwd=cwd,env=effective,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                       stdin=subprocess.DEVNULL,start_new_session=os.name=='posix')
    if spawned:
        try:
            spawned(dict(pid=p.pid,job_id=name,argv=cmd,started_at=started_at))
        except BaseException:
            terminate(p,name)
            p.stdout.close()
            p.stderr.close()
            raise
    lines=queue.Queue(maxsize=256)
    stop_reader=threading.Event()

    def read(channel,source):
        for line in iter(lambda:source.readline(8192),b''):
            while not stop_reader.is_set():
                try:
                    lines.put((channel,line),timeout=.2)
                    break
                except queue.Full:pass

    streams={'stdout':p.stdout,'stderr':p.stderr}
    threads=[threading.Thread(target=read,args=(channel,source),daemon=True)
             for channel,source in streams.items()]
    for thread in threads:thread.start()
    tail=collections.deque(maxlen=50)
    start=last=time.monotonic()
    until=start+cfg['timeout']
    end=None
    sizes=dict(stdout=0,stderr=0,combined=0)
    cause=None
    with contextlib.ExitStack() as stack:
        logs={channel:stack.enter_context(logfile.with_name(logfile.stem+'.'+channel+'.log').open('wb'))
              for channel in streams}
        logs['combined']=stack.enter_context(logfile.open('wb'))
        try:
            while p.poll() is None or any(t.is_alive() for t in threads) or not lines.empty():
                try:channel,line=lines.get(timeout=.20)
                except queue.Empty:line=b''
                if line:
                    for key in (channel,'combined'):
                        room=max(0,32*1024**2-sizes[key])
                        if room:
                            block=line[:room]
                            logs[key].write(block)
                            logs[key].flush()
                            sizes[key]+=len(block)
                    decoded=line.decode('utf-8',errors='replace')
                    tail.append(decoded)
                    if observe and channel=='stdout':observe(decoded)
                now=time.monotonic()
                if p.poll() is not None and end is None:end=now
                if now>=until or (end is not None and now-end>=4):
                    if p.poll() is None:
                        cause='timeout'
                        raise TimeoutError('達到執行時限，已保存日誌與工作副本')
                    break
                if now-last>=1:
                    publish(''.join(tail)[-4000:],int(now-start))
                    last=now
                    if cancel():
                        cause='interrupted'
                        raise InterruptedError('已停止本次執行，已保存日誌與工作副本')
        finally:
            stop_reader.set()
            terminate(p,name)
            for thread,source in zip(threads,streams.values()):
                thread.join(timeout=1)
                if not thread.is_alive():source.close()
            elapsed=round(time.monotonic()-start,3)
            metadata={'pid':p.pid,'job_id':name,'argv':cmd,'started_at':started_at,'ended_at':time.time(),'exit':p.returncode,'elapsed_s':elapsed,'cwd':str(cwd),'backend':env['backend'],
                      'cause':cause,'logs':{key:path.name for key,path in
                      [('combined',logfile),*[(ch,logfile.with_name(logfile.stem+'.'+ch+'.log')) for ch in streams]]}}
            logfile.with_suffix('.execution.json').write_text(json.dumps(metadata,indent=2),encoding='utf-8')
    publish(''.join(tail)[-4000:],int(elapsed))
    return {**metadata,'log':''.join(tail)[-8000:]}
