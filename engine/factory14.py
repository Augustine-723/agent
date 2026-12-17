"""Opt-in, versioned JSON-in/JSON-out tools. Candidate code never runs on the host."""
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

ID=re.compile(r'factory\.[a-z][a-z0-9-]{0,47}')
IMAGE='python:3.12-slim'
IMAGE_ID=re.compile(r'sha256:[0-9a-f]{64}')
MAX_INPUT=2*1024*1024
MAX_SPEC=256*1024
SOFTWARE={
    'python':'python3','docker':'docker','git':'git','sumo':'sumo','ros2':'ros2',
    'ffmpeg':'ffmpeg','pandoc':'pandoc','blender':'blender','odoo':'odoo',
    'codex':'codex','antigravity':'agy','claude':'claude','herdr':'hc','orca':'orca-ide','codebase-memory-mcp':'codebase-memory-mcp',
}


def discover():
    # No subprocess, install, login, model call or path search outside PATH.
    return [{'name':key,'executable':cmd,'state':'DISCOVERED' if shutil.which(cmd) else 'NOT_FOUND'}
            for key,cmd in SOFTWARE.items()]


def specification(value):
    from tools14 import encode
    if not isinstance(value,dict) or set(value)!={'id','description','program','cases'}:
        raise ValueError('工具候選須包含 id、description、program、cases')
    if not isinstance(value['id'],str) or not ID.fullmatch(value['id']) or value['id']=='factory.validate':
        raise ValueError('生成工具 ID 須為 factory.name')
    if not isinstance(value['description'],str) or not 1<=len(value['description'])<=200:
        raise ValueError('工具描述不合法')
    program=value['program']
    if not isinstance(program,str) or not 1<=len(program.encode())<=64*1024:
        raise ValueError('候選程式大小不合法')
    # Syntax check only. Never import or execute the candidate on the host.
    try:compile(program,'candidate.py','exec')
    except (SyntaxError,ValueError) as e:raise ValueError('候選 Python 語法錯誤') from e
    cases=value['cases']
    if not isinstance(cases,list) or not 2<=len(cases)<=6:
        raise ValueError('請提供 2 至 6 組測試資料')
    seen=set()
    for case in cases:
        if not isinstance(case,dict) or set(case)!={'input','expected'}:
            raise ValueError('測資須含 input 與 expected')
        for key in ('input','expected'):
            if not isinstance(case[key],(dict,list)) or len(encode(case[key]).encode())>32*1024:
                raise ValueError('測資須為 32 KiB 內 JSON 陣列或物件')
        seen.add(encode(case['input']))
    if len(seen)!=len(cases):
        raise ValueError('測試輸入不可重複')
    if len(encode(value).encode())>MAX_SPEC:
        raise ValueError('候選規格過大')
    return value


def read(path):
    from tools14 import parse_json,digest
    path=Path(path)
    if path.stat().st_size>MAX_SPEC+1024:
        raise ValueError('候選檔案過大')
    raw=parse_json(path.read_bytes())
    if isinstance(raw,dict) and set(raw)=={'factory','sha256','syntax_valid'}:
        spec=specification(raw['factory'])
        if raw['syntax_valid'] is not True or raw['sha256']!=digest(spec):
            raise ValueError('候選指紋不符')
        return spec
    return specification(raw)


def inspect_image():
    import execution11
    execution11.local_docker()
    p=subprocess.run(['docker','image','inspect','--format','{{.Id}}',IMAGE],
                     capture_output=True,text=True,timeout=15,check=False)
    image=p.stdout.strip()
    if p.returncode or not IMAGE_ID.fullmatch(image):
        raise ValueError('尚無本機驗收映像；由主機使用者明確拉取 '+IMAGE)
    return image


def binding(spec,image):
    from tools14 import digest
    if not IMAGE_ID.fullmatch(image):
        raise ValueError('工具映像必須鎖定本機 image ID')
    return {'factory':specification(spec),'image':image,'sha256':digest(spec),
            'implementation_sha256':implementation_hash()}


def implementation_hash():
    base=Path(__file__).parent
    h=hashlib.sha256()
    for name in ('factory14.py','execution11.py','tools14.py'):
        h.update(name.encode());h.update((base/name).read_bytes())
    return h.hexdigest()


def execute(config,raw,folder,timeout=30,*,publish=lambda *_:None,cancel=lambda:False,observe=None,spawned=None):
    """Run one candidate in its own read-only snapshot via the existing supervisor."""
    from tools14 import parse_json,encode
    import execution11
    spec=config['factory']
    if binding(spec,config['image'])!=config:
        raise ValueError('工具版本已變更，需重新驗收')
    if len(raw)>MAX_INPUT:
        raise ValueError('工具輸入超過 2 MiB')
    if not isinstance(parse_json(raw),(list,dict)):
        raise ValueError('工具輸入須為 JSON 物件或陣列')
    folder=Path(folder)
    folder.mkdir(mode=0o700,parents=True,exist_ok=False)
    work=folder/'input'
    work.mkdir()
    (work/'run.py').write_bytes(spec['program'].encode())
    (work/'input.json').write_bytes(raw)
    proc=execution11.run({'backend':'factory','image':config['image'],'gpu':False},
        {'gpu':'cpu','timeout':min(30,timeout)},work,'','run.py',['input.json'],
        folder/'step.log',publish,cancel,observe=observe,spawned=spawned)
    if proc['exit']!=0:
        return proc,None
    log=folder/proc['logs']['stdout']
    if log.stat().st_size>MAX_INPUT:
        raise ValueError('工具 stdout 超過 2 MiB')
    result=parse_json(log.read_bytes())
    if not isinstance(result,(dict,list)) or len(encode(result).encode())>MAX_INPUT:
        raise ValueError('工具輸出須為 2 MiB 內 JSON 物件或陣列')
    if (work/'input.json').read_bytes()!=raw or (work/'run.py').read_bytes()!=spec['program'].encode():
        raise ValueError('工具修改了唯讀輸入或程式')
    return proc,result


def review(root,path):
    """Real Docker gate; persist a trusted receipt only after all cases match."""
    from tools14 import encode,digest
    import research117
    import uuid
    spec=read(path)
    root=Path(root)/'factory14-reviews'
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    fingerprint=digest(spec)
    lock=root/(fingerprint+'.lock')
    try:
        lock.mkdir()
    except FileExistsError as exc:
        raise ValueError('同版本工具已有驗收進行中') from exc
    try:
        target=root/(fingerprint+'.json')
        target.unlink(missing_ok=True)
        config=binding(spec,inspect_image())
        attempt=root/'runs'/uuid.uuid4().hex
        checks=[]
        for i,case in enumerate(spec['cases']):
            proc,result=execute(config,encode(case['input']).encode(),attempt/str(i))
            checks.append({'case':i,'exit':proc['exit'],'matched':proc['exit']==0 and encode(result)==encode(case['expected'])})
        receipt={'sha256':fingerprint,'image':config['image'],'implementation_sha256':implementation_hash(),
                 'passed':all(item['matched'] for item in checks),'checks':checks,'evidence':str(attempt)}
        research117.atomic(attempt/'review.json',receipt)
        research117.atomic(target,receipt)
        return receipt
    finally:
        lock.rmdir()


def reviewed(root,spec,expected):
    from tools14 import digest,parse_json
    if digest(spec)!=expected:
        raise ValueError('候選版本指紋不符')
    directory=Path(root)/'factory14-reviews'
    if (directory/(expected+'.lock')).exists():
        raise ValueError('工具仍在驗收中')
    path=directory/(expected+'.json')
    try: receipt=parse_json(path.read_bytes())
    except FileNotFoundError as e:raise ValueError('缺少真實 Docker 驗收收據；先 factory-review') from e
    if receipt.get('sha256')!=expected or receipt.get('passed') is not True or receipt.get('implementation_sha256')!=implementation_hash():
        raise ValueError('驗收收據過期或未通過')
    checks=receipt.get('checks',[])
    if len(checks)!=len(spec['cases']) or any(item!={'case':i,'exit':0,'matched':True} for i,item in enumerate(checks)):
        raise ValueError('驗收測資紀錄不完整')
    return binding(spec,receipt['image'])
