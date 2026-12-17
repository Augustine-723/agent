import hashlib, tempfile, pathlib, stat, re, zipfile, os, shutil, threading
import research, studio

MAX=128*1024**2
BUDGET=64*1024**2
BINARY=('.keras','.npz','.npy','.h5','.safetensors')
gate=threading.BoundedSemaphore(2)
def safe(info):
    n=info.filename
    return (not info.is_dir() and not info.flag_bits&1 and len(n)<320 and
        stat.S_IFMT(info.external_attr>>16) in (0,stat.S_IFREG) and
        not re.search(r'[\\:\x00-\x1f]|(^|/)(?:node_modules|venv|env|__pycache__|out|vendor|dist|build)/|credentials?|password|secret|private.key|token|(^|/)(?:auth|api[_-]?keys?)\.',n,re.I) and
        all(part and not part.startswith('.') and not part.endswith((' ','.')) and
            not pathlib.PureWindowsPath(part).is_reserved() for part in n.split('/')))

def asset(key):
    if not isinstance(key,str) or not re.fullmatch('[0-9a-f]{64}',key):raise ValueError('資產識別碼錯誤')
    return studio.ROOT/'assets91'/key

def validate_assets(items):
    if not isinstance(items,dict) or len(items)>300:raise ValueError('模型及陣列最多 300 份')
    total=0
    for name,key in items.items():
        if not name.lower().endswith(BINARY) or not safe(zipfile.ZipInfo(name)):raise ValueError('資產路徑錯誤')
        path=asset(key)
        if path.is_symlink() or not path.is_file():raise ValueError('找不到資產，請重新加入 ZIP')
        total+=path.stat().st_size
    if total>BUDGET:raise ValueError('解壓後模型及陣列合計超過 64 MiB')
    return total

def put(z,info):
    folder=studio.ROOT/'assets91'
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    h=hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=folder,delete=False) as tmp:
        p=pathlib.Path(tmp.name)
    try:
        with p.open('wb') as dst,z.open(info) as src:
            while chunk:=src.read(262144):
                h.update(chunk);dst.write(chunk)
        if p.stat().st_size!=info.file_size:raise ValueError('檔案長度不符')
        if not asset(h.hexdigest()).exists():os.replace(p,asset(h.hexdigest()))
        return h.hexdigest()
    finally:p.unlink(missing_ok=True)

def receive(stream,length,project):
    if not 0<length<=MAX:raise ValueError('ZIP 大小須介於 1 byte 和 128 MiB')
    with gate,tempfile.TemporaryFile() as tmp:
        while length:
            chunk=stream.read(min(length,262144))
            if not chunk:raise ValueError('上傳中斷')
            tmp.write(chunk);length-=len(chunk)
        tmp.seek(0)
        try:
            with zipfile.ZipFile(tmp) as z:return parse(z,project)
        except (zipfile.BadZipFile,NotImplementedError,RuntimeError,EOFError) as e:
            raise ValueError('無法讀取 ZIP，請檢查是否損壞、加密或壓縮格式不支援') from e

def parse(z,project):
    if len(z.filelist)>8000:raise ValueError('ZIP 項目超過 8000')
    entries=[i for i in z.filelist if not i.is_dir()]
    keep=[i for i in entries if safe(i)]
    if len({i.filename.casefold() for i in keep})!=len(keep):raise ValueError('ZIP 內有重複檔名，請先整理')
    assets=[i for i in keep if i.filename.lower().endswith(BINARY)]
    if not project:
        eligible=[i for i in keep if research.allowed(i.filename) or i.filename.lower().endswith(('.csv','.log','.sumocfg'))]
        files=[i.filename for i in eligible if 0<i.file_size<=16000000]
        label=f'本機 ZIP · 共 {len(entries)} 檔，文字只取節錄，另有 {len(assets)} 個模型或陣列（僅列名）'
        index='\n'.join(i.filename for i in assets)[:2200]
        def read(name):
            with z.open(name) as src:
                return src.read(100000).decode('utf-8-sig',errors='replace')+('\n[節錄截斷]' if z.getinfo(name).file_size>100000 else '')
        return label+'\n'+index+'\n'+(research.snapshot(files,read,'專案',50) if files else '沒有可供分析的文字')
    import agent9
    text=[i for i in keep if i.filename.lower().endswith(('.csv','.json','.py','.txt','.md','.log','.xml','.sumocfg'))]
    selected=text+assets
    if not selected:raise ValueError('ZIP 中找不到支援的專案檔')
    if len(text)>100 or sum(i.file_size for i in text)>16000000:raise ValueError('解壓後文字上限 16 MB 或 100 檔，請只保留必要檔案')
    if len(assets)>100 or sum(i.file_size for i in assets)>BUDGET:raise ValueError('解壓後模型與陣列上限 64 MiB 或 100 檔')
    root=selected[0].filename.split('/')[0]+'/'
    if not all(i.filename.startswith(root) for i in selected):root=''
    files={}
    for i in text:
        try:files[i.filename[len(root):]]=z.read(i).decode('utf-8-sig')
        except UnicodeError:raise ValueError('請轉為 UTF-8：'+i.filename)
    agent9.validate(files)
    refs={i.filename[len(root):]:put(z,i) for i in assets}
    total=validate_assets(refs)
    return dict(bytes=total,files=files,assets=refs,skipped=len(entries)-len(selected))
