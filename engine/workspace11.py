"""Persistent topic workspaces and safe file intake."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import stat
import tempfile
import threading
import uuid
import zipfile

import studio

UPLOAD_LIMIT = 256 * 1024**2
PROJECT_LIMIT = 2 * 1024**3
ENTRY_LIMIT = 8000
TEXT = {'.py','.txt','.md','.csv','.json','.jsonl','.yaml','.yml','.toml','.ini','.cfg','.xml','.sumocfg','.log','.ipynb','.tsv','.rst','.html','.css','.js','.mjs','.ts','.tsx','.jsx','.sql','.sh'}
MODELS = {'.keras','.h5','.hdf5','.pt','.pth','.ckpt','.onnx','.safetensors','.tflite'}
DATA = {'.npy','.npz','.parquet','.feather','.png','.jpg','.jpeg','.webp','.pkl','.pickle','.zip','.bin'}
ALLOWED = TEXT | MODELS | DATA
SKIP = {'venv','env','__pycache__','node_modules','site-packages','.duo-runs','out'}
RUN_DIR = '.duo-runs'
UPLOAD_GATE = threading.BoundedSemaphore(2)
REGISTRY_LOCK = threading.RLock()


def topic_root(topic):
    if not isinstance(topic,str) or not topic.strip() or len(topic)>120:
        raise ValueError('請選擇研究主題')
    key=hashlib.sha256(topic.encode()).hexdigest()
    root=studio.ROOT/'workspaces11'/key
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    return root


def options(topic):
    try:return json.loads((topic_root(topic)/'settings.json').read_text(encoding='utf-8'))
    except FileNotFoundError:return {}


def valid_relative(name):
    if not isinstance(name,str) or len(name)>400 or re.search(r'[\x00-\x1f\\:*?"<>|]',name):
        raise ValueError('不安全的檔案路徑')
    parts=name.split('/')
    if any(not p or p in ('.','..') or p.endswith(('.', ' ')) or PureWindowsPath(p).is_reserved() for p in parts):
        raise ValueError('不安全的檔案路徑')
    return parts


def accepted(name):
    parts=valid_relative(name)
    path=PurePosixPath(name)
    if any(p.startswith('.') or p.lower() in SKIP for p in parts):return False
    if re.search(r'(^|[._-])(secret|credentials?|password|tokens?|api[_-]?keys?|auth)([._-]|$)',parts[-1],re.I):return False
    return path.suffix.lower() in ALLOWED or path.name in ('Dockerfile','requirements','Makefile') or path.name.lower().endswith('.index')


def kind(path):
    suffix=PurePosixPath(path).suffix.lower()
    if suffix in MODELS or suffix=='.index':return 'model'
    if suffix in DATA or suffix in ('.csv','.tsv'):return 'data'
    return 'text'


def secure_open(path):
    if path.is_symlink():raise ValueError('略過符號連結')
    fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0))
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise ValueError('略過非一般檔案')
    return os.fdopen(fd,'rb')


def copy_bounded(source,target,expected):
    target.parent.mkdir(exist_ok=True,parents=True)
    written=0
    with target.open('xb') as out:
        while written<expected:
            block=source.read(min(1024**2,expected-written))
            if not block:break
            written+=len(block)
            out.write(block)
    if written!=expected:raise ValueError('檔案未完整讀取')


def receive(topic,filename,stream,length):
    if not 0<length<=UPLOAD_LIMIT:raise ValueError('附件大小上限為 256 MiB')
    if len(valid_relative(filename))!=1 or not accepted(filename):
        raise ValueError('請選擇支援的研究檔案')
    root=topic_root(topic)
    with UPLOAD_GATE,tempfile.TemporaryDirectory(dir=root,prefix='.staging-') as temp:
        stage=Path(temp)
        payload=stage/filename
        copy_bounded(stream,payload,length)
        content=stage/'content'
        content.mkdir()
        if filename.lower().endswith('.zip'):
            try:
                with zipfile.ZipFile(payload) as archive:
                    files=archive.infolist()
                    if len(files)>ENTRY_LIMIT:raise ValueError('ZIP 項目超過 8000')
                    total=0
                    seen=set()
                    for item in files:
                        name=item.filename.rstrip('/') if item.is_dir() else item.filename
                        valid_relative(name)
                        mode=stat.S_IFMT(item.external_attr>>16)
                        if mode not in (0,stat.S_IFREG,stat.S_IFDIR) or item.flag_bits&1:
                            raise ValueError('ZIP 含特殊檔案、連結或加密項目')
                        if item.is_dir():continue
                        key=name.casefold()
                        if key in seen:raise ValueError('ZIP 內有重複路徑')
                        seen.add(key)
                        if not accepted(name):continue
                        total+=item.file_size
                        if total>PROJECT_LIMIT:raise ValueError('解壓後專案上限 2 GiB')
                        with archive.open(item) as src:
                            copy_bounded(src,content/name,item.file_size)
            except (zipfile.BadZipFile,NotImplementedError,RuntimeError,OSError) as e:
                raise ValueError('ZIP 含無法安全讀取的項目') from e
        else:
            # A hard link preserves the uploaded bytes without making a second large copy.
            os.link(payload,content/filename)
        index=scan(content)
        if not index:raise ValueError('附件中找不到支援的檔案')
        manifest={'original':filename,'files':list(index)}
        (stage/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf-8')
        with REGISTRY_LOCK:
            uploads=root/'uploads'
            uploads.mkdir(exist_ok=True)
            slot=uploads/filename
            sequence=2
            while slot.exists():
                slot=uploads/f'{Path(filename).stem} ({sequence}){Path(filename).suffix}'
                sequence+=1
            # Move the intact payload and index together.
            packed=root/f'.publish-{uuid.uuid4().hex}'
            os.replace(stage,packed)
            try:os.replace(packed,slot)
            finally:
                if packed.exists():shutil.rmtree(packed)
    return {'name':filename,'stored':slot.name,'count':len(index),'models':sum(kind(n)=='model' for n in index)}


def scan(root):
    entries={}
    total=0
    visited=0
    for base,dirs,files in os.walk(root,followlinks=False):
        visited+=len(dirs)+len(files)
        if visited>ENTRY_LIMIT*4:raise ValueError('工作區項目太多，請指定專案目錄')
        folder=Path(base)
        dirs[:]=sorted(d for d in dirs if not d.startswith('.') and d.lower() not in SKIP and not (folder/d).is_symlink())
        for filename in sorted(files):
            path=folder/filename
            name=path.relative_to(root).as_posix()
            try:
                if not accepted(name):continue
                info=path.lstat()
            except (OSError,ValueError):continue
            if not stat.S_ISREG(info.st_mode):continue
            total+=info.st_size
            if total>PROJECT_LIMIT or len(entries)>=ENTRY_LIMIT:
                raise ValueError('工作區上限 2 GiB 或 8000 個檔案')
            entries[name]=path
    return entries


def mounted(config,*,must_exist=True):
    value=config.get('path')
    if not value:return None
    path=Path(value).expanduser()
    if not path.is_absolute():raise ValueError('請填寫主機上專案的絕對路徑')
    if must_exist and not path.is_dir():raise ValueError('主機找不到專案目錄：'+str(path))
    path=path.resolve()
    if path in (Path(path.anchor),Path.home().resolve()) or path==studio.ROOT.resolve() or studio.ROOT.resolve() in path.parents:
        raise ValueError('請指定專案資料夾')
    return path


def collect(topic,config=None):
    root=topic_root(topic)
    cfg=options(topic) if config is None else config
    entries={}
    mount=mounted(cfg)
    if mount:entries.update(scan(mount))
    uploads=root/'uploads'
    slots=sorted(uploads.iterdir()) if uploads.is_dir() else []
    labels=[]
    for slot in slots:
        if not slot.is_dir() or slot.is_symlink():continue
        labels.append(json.loads((slot/'manifest.json').read_text(encoding='utf-8'))['original'])
        content=slot/'content'
        batch=scan(content)
        prefix=slot.stem+'/' if mount or len(slots)>1 else ''
        for name,path in batch.items():
            alias=prefix+name
            if alias in entries:raise ValueError('上傳檔案和工作區路徑重複：'+alias)
            entries[alias]=path
    if len(entries)>ENTRY_LIMIT or sum(path.stat().st_size for path in entries.values())>PROJECT_LIMIT:
        raise ValueError('工作區合計上限 2 GiB 或 8000 個檔案')
    return entries,labels,mount


def configure(topic,d):
    cfg={k:d.get(k,default) for k,default in {
        'path':'','backend':'auto','python':'','image':'','gpu':'auto','trusted':False,
        'action':'research','entry':'','timeout':14400,
        'delivery_branch':'','model_scope':'team',
    }.items()}
    if cfg['backend'] not in ('auto','native','docker') or cfg['gpu'] not in ('auto','require','cpu'):
        raise ValueError('執行環境無效')
    if cfg['action'] not in ('research','analysis','smoke','train','run'):
        raise ValueError('任務類型無效')
    if cfg['model_scope'] not in ('team','o','g','c','f'):
        raise ValueError('模型資料範圍無效')
    for field in ('path','python','image','entry','delivery_branch'):
        if not isinstance(cfg[field],str) or len(cfg[field])>500 or '\0' in cfg[field]:
            raise ValueError('工作區設定無效')
        cfg[field]=cfg[field].strip()
    if cfg['entry']:valid_relative(cfg['entry'])
    if cfg['delivery_branch'] and (not cfg['path'] or cfg['delivery_branch'].startswith('-') or
            not re.fullmatch(r'[A-Za-z0-9_./-]{1,160}',cfg['delivery_branch'])):
        raise ValueError('請填寫 Git 專案目錄及有效的本機分支名稱')
    if not isinstance(cfg['trusted'],bool) or type(cfg['timeout']) is not int or not 10<=cfg['timeout']<=86400:
        raise ValueError('執行授權或時限無效，時限為 10 至 86400 秒')
    mounted(cfg,must_exist=False)
    root=topic_root(topic)
    temp=root/f'.settings-{uuid.uuid4().hex}'
    try:
        temp.write_text(json.dumps(cfg,ensure_ascii=False),encoding='utf-8')
        os.replace(temp,root/'settings.json')
    finally:temp.unlink(missing_ok=True)
    return cfg


def make_snapshot(entries,target):
    target.mkdir(mode=0o700)
    fingerprints={}
    total=0
    for name,path in entries.items():
        valid_relative(name)
        with secure_open(path) as src:
            size=os.fstat(src.fileno()).st_size
            total+=size
            if total>PROJECT_LIMIT:raise ValueError('工作副本超過 2 GiB')
            destination=target/name
            copy_bounded(src,destination,size)
        h=hashlib.sha256()
        with destination.open('rb') as src:
            while chunk:=src.read(1024**2):h.update(chunk)
        fingerprints[name]=h.hexdigest()
    return fingerprints


def read_text(path,limit):
    with secure_open(path) as source:return source.read(limit).decode('utf-8-sig',errors='replace')


def overview(topic):
    cfg=options(topic)
    warning=''
    try:entries,labels,_=collect(topic,cfg)
    except (OSError,ValueError) as e:
        entries,labels,_=collect(topic,{**cfg,'path':''})
        warning=str(e)
    return {'settings':cfg,'warning':warning,'uploads':labels,'files':list(entries)[:120],
            'count':len(entries),'models':[n for n in entries if kind(n)=='model'][:50],
            'data':sum(kind(n)=='data' for n in entries)}
