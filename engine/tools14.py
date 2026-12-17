"""Small capability registry. Only packaged code runs on the host; recipes are data."""
import argparse
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path, PureWindowsPath
import re
import socket
import ssl
import sys
from urllib.parse import urlsplit
import factory14

LIMIT=2*1024*1024
BUILTINS={
    'file.sha256': ['input','out/hash.json'],
    'json.summary': ['input.json','out/summary.json'],
    'recipe.validate': ['recipe.json','out/recipe.json'],
    'factory.validate': ['factory.json','out/factory.json'],
}
RECIPE_ID=re.compile(r'fetch\.[a-z][a-z0-9-]{0,47}')


def encode(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def relative(value):
    if not isinstance(value,str) or len(value)>400 or re.search(r'[\x00-\x1f\\:*?"<>|]',value):
        raise ValueError('無效工具路徑')
    if any(not p or p in ('.','..') or p.startswith('.') or p.endswith((' ','.')) or PureWindowsPath(p).is_reserved()
           for p in value.split('/')):
        raise ValueError('無效工具路徑')
    return value


def command(argv):
    if not isinstance(argv,list) or len(argv) not in (3,4) or argv[0]!='tool':
        raise ValueError('工具指令格式無效')
    tool=argv[1]
    if not isinstance(tool,str) or (tool not in BUILTINS and not RECIPE_ID.fullmatch(tool) and not factory14.ID.fullmatch(tool)):
        raise ValueError('未支援的工具')
    if len(argv)!=(4 if tool in BUILTINS or factory14.ID.fullmatch(tool) else 3):
        raise ValueError('工具參數數量錯誤')
    for item in argv[2:]:
        relative(item)
    if not argv[-1].startswith('out/') or not argv[-1].endswith('.json'):
        raise ValueError('工具產出必須為 out/ 下的 JSON')
    if len(argv)==4 and argv[2]==argv[-1]:
        raise ValueError('工具不可覆寫輸入')
    return argv


def parse_json(raw):
    def reject(value):
        raise ValueError('非法 JSON 數值：'+value)
    return json.loads(raw,parse_constant=reject)


def recipe(value):
    if not isinstance(value,dict) or set(value)!={'id','url','description','fixture','expected_count'}:
        raise ValueError('recipe 需要 id,url,description,fixture,expected_count')
    if not isinstance(value['id'],str) or not RECIPE_ID.fullmatch(value['id']):
        raise ValueError('recipe ID 必須為 fetch.name')
    if not isinstance(value['description'],str) or not 1<=len(value['description'])<=200:
        raise ValueError('recipe 說明無效')
    url=value['url']
    if not isinstance(url,str) or not 1<=len(url)<=500 or re.search(r'[\s\\\x00-\x1f]',url):
        raise ValueError('URL 格式無效')
    parsed=urlsplit(url)
    if (parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or
        parsed.port not in (None,443) or parsed.query or parsed.fragment or not re.fullmatch(r'[a-zA-Z0-9.-]+',parsed.hostname)
        or '.' not in parsed.hostname or not parsed.path):
        raise ValueError('僅允許無帳密、無 query 的固定公開 HTTPS 端點')
    if not isinstance(value['fixture'],list) or len(encode(value['fixture']).encode())>64_000:
        raise ValueError('recipe fixture 須為 JSON 陣列且小於 64 KB')
    if type(value['expected_count']) is not int or value['expected_count']<1 or value['expected_count']!=len(value['fixture']):
        raise ValueError('recipe fixture 的獨立數量檢查未通過')
    return value


def approved(root,topic):
    path=Path(root)/'tools14-approved.json'
    try:
        a=parse_json(path.read_bytes())
    except FileNotFoundError:
        return {}
    if not isinstance(a,dict):
        raise ValueError('工具核准清單格式無效')
    result={}
    for key,item in a.items():
        if not isinstance(item,dict):
            raise ValueError('工具核准項目格式無效')
        if factory14.ID.fullmatch(key):
            if set(item)!={'topic','factory','image','sha256','implementation_sha256'}:
                raise ValueError('生成工具核准項目格式無效')
            spec=factory14.specification(item['factory'])
            if key!=spec['id'] or item['sha256']!=digest(spec):
                raise ValueError('工具版本指紋不符')
            if item['topic']==topic and item['implementation_sha256']==factory14.implementation_hash():
                result[key]={k:v for k,v in item.items() if k!='topic'}
            continue
        if set(item)!={'topic','recipe','sha256'}:
            raise ValueError('工具核准項目格式無效')
        spec=recipe(item['recipe'])
        if key!=spec['id'] or item['sha256']!=digest(spec):
            raise ValueError('工具版本指紋不符')
        if item['topic']==topic:
            result[key]=spec
    return result


def catalogue(root,topic):
    result=[{'name':key,'argv':['tool',key,*args],'effect':'snapshot-read/write-json'}
            for key,args in BUILTINS.items()]
    for key,spec in approved(root,topic).items():
        if factory14.ID.fullmatch(key):
            result.append({'name':key,'argv':['tool',key,'input.json','out/result.json'],
                           'effect':'isolated-docker-json','description':spec['factory']['description'],
                           'version':spec['sha256']})
        else:
            result.append({'name':key,'argv':['tool',key,'out/data.json'],'effect':'approved-fixed-https-get',
                           'description':spec['description'],'version':digest(spec)})
    return result


def read_proposal(path):
    path=Path(path)
    if path.stat().st_size>LIMIT:
        raise ValueError('候選工具規格超過大小上限')
    value=parse_json(path.read_bytes())
    if isinstance(value,dict) and set(value)=={'recipe','sha256','fixture_valid'}:
        spec=recipe(value['recipe'])
        if value['fixture_valid'] is not True or value['sha256']!=digest(spec):
            raise ValueError('候選工具驗證收據不符')
        return spec
    return recipe(value)


def approve(root,topic,path,expected):
    """Host CLI only. Explicit exact fingerprint required; never called by model pipeline."""
    if not isinstance(topic,str) or not 1<=len(topic)<=120:
        raise ValueError('研究主題無效')
    spec=read_proposal(path)
    if digest(spec)!=expected:
        raise ValueError('候選版本指紋不同，先 review')
    root=Path(root)
    root.mkdir(parents=True,exist_ok=True)
    target=root/'tools14-approved.json'
    lock=root/'tools14-approve.lock'
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError('另一項工具核准尚未結束，請檢查鎖定')
    try:
        return _publish(target,topic,spec,expected)
    finally:
        lock.rmdir()


def approve_factory(root,topic,path,expected):
    from sync114 import topic_id
    topic=topic_id(topic)
    config=factory14.reviewed(root,factory14.read(path),expected)
    root=Path(root)
    root.mkdir(parents=True,exist_ok=True)
    lock=root/'tools14-approve.lock'
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError('另一項工具核准尚未結束，請檢查鎖定')
    try:
        return _publish_item(root/'tools14-approved.json',config['factory']['id'],{'topic':topic,**config})
    finally:
        lock.rmdir()


def _publish(target,topic,spec,expected):
    return _publish_item(target,spec['id'],{'topic':topic,'recipe':spec,'sha256':expected})


def _publish_item(target,key,item):
    try:
        data=parse_json(target.read_bytes())
    except FileNotFoundError:
        data={}
    if key in data:
        raise ValueError('此工具 ID 已存在，請使用新版本 ID 或撤銷再核准')
    data[key]=item
    _save(target,data)
    return {'id':key,'topic':item['topic'],'sha256':item['sha256']}


def _save(target,data):
    root=target.parent
    import tempfile
    with tempfile.NamedTemporaryFile(dir=root,mode='w',encoding='utf-8',delete=False) as f:
        f.write(encode(data))
        temp=Path(f.name)
    try:
        os.replace(temp,target)
    finally:
        temp.unlink(missing_ok=True)



def revoke(root,topic,key,expected):
    root=Path(root)
    lock=root/'tools14-approve.lock'
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError('工具核准清單正在變更')
    try:
        target=root/'tools14-approved.json'
        data=parse_json(target.read_bytes())
        item=data.get(key)
        if not item or item['topic']!=topic or item['sha256']!=expected:
            raise ValueError('核准版本或主題不符')
        del data[key]
        _save(target,data)
        return {'revoked':key,'topic':topic,'sha256':expected}
    finally:
        lock.rmdir()


def resolve_commands(root,topic,commands):
    available=approved(root,topic)
    selected={}
    for argv in commands:
        if argv[0]!='tool':
            continue
        command(argv)
        key=argv[1]
        if key in BUILTINS:
            selected[key]={'builtin':key,'implementation_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
        elif key in available:
            selected[key]=available[key] if factory14.ID.fullmatch(key) else {'recipe':available[key],'sha256':digest(available[key])}
        else:
            raise ValueError('工具尚未在本主題核准：'+key)
    return selected


def safe_input(work,name):
    path=work/relative(name)
    if path.resolve()!=path or not path.is_file() or path.is_symlink():
        raise ValueError('工具輸入不是工作副本內的一般檔案')
    return path


def write_output(work,name,value):
    path=work/relative(name)
    if path.resolve()!=path:
        raise ValueError('工具輸出路徑包含連結')
    path.parent.mkdir(parents=True,exist_ok=True)
    raw=encode(value).encode()
    if len(raw)>LIMIT+64_000:
        raise ValueError('工具輸出大小超限')
    with path.open('xb') as f:
        f.write(raw)
    return hashlib.sha256(raw).hexdigest()


def https_json(url):
    """No redirects, credentials, proxies or private IPs; TLS verified against original host."""
    p=urlsplit(url)
    addresses=socket.getaddrinfo(p.hostname,443,type=socket.SOCK_STREAM)
    ips=list(dict.fromkeys(addr[4][0] for addr in addresses))
    if not ips or any(not ipaddress.ip_address(ip).is_global or ipaddress.ip_address(ip).is_multicast for ip in ips):
        raise ValueError('端點解析至非公開 IP')
    # Connect to the vetted address rather than resolve a second time.
    ctx=ssl.create_default_context()
    class Pinned(http.client.HTTPSConnection):
        def connect(self):
            raw=socket.create_connection((ips[0],443),timeout=12)
            try: self.sock=ctx.wrap_socket(raw,server_hostname=p.hostname)
            except BaseException:
                raw.close()
                raise
    conn=Pinned(p.hostname,443,timeout=12,context=ctx)
    try:
        conn.request('GET',p.path,headers={'Accept':'application/json','User-Agent':'Duo-Research/14'})
        r=conn.getresponse()
        if r.status!=200:
            raise ValueError('HTTP '+str(r.status)+'（不自動跳轉）')
        if 'json' not in r.getheader('Content-Type','').lower():
            raise ValueError('端點未回傳 JSON')
        raw=r.read(LIMIT+1)
        if len(raw)>LIMIT:
            raise ValueError('回應超過 2 MiB')
        value=parse_json(raw)
        if not isinstance(value,list):
            raise ValueError('此版只支援 JSON 陣列資料源')
        return {'count':len(value),'records':value,'source':url,'body_sha256':hashlib.sha256(raw).hexdigest()}
    finally:
        conn.close()


def execute(work,argv,config):
    work=Path(work).resolve()
    command(argv)
    key=argv[1]
    if key in BUILTINS:
        if config!={'builtin':key,'implementation_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}:
            raise ValueError('工具實作版本已改變')
        path=safe_input(work,argv[2])
        if key=='file.sha256':
            if path.stat().st_size>256*1024**2:
                raise ValueError('檔案超過 256 MiB')
            with path.open('rb') as f:
                h=hashlib.sha256()
                for block in iter(lambda:f.read(1024*1024),b''):
                    h.update(block)
            result={'sha256':h.hexdigest(),'bytes':path.stat().st_size}
        else:
            if path.stat().st_size>LIMIT:
                raise ValueError('JSON 檔案大小超限')
            value=parse_json(path.read_bytes())
            if key=='json.summary':
                if not isinstance(value,(list,dict)):
                    raise ValueError('需要 JSON 陣列或物件')
                result={'count':len(value),'kind':type(value).__name__}
            elif key=='factory.validate':
                value=factory14.specification(value)
                result={'factory':value,'sha256':digest(value),'syntax_valid':True}
            else:
                value=recipe(value)
                result={'recipe':value,'sha256':digest(value),'fixture_valid':True}
    elif factory14.ID.fullmatch(key):
        raise ValueError('生成工具只能由 Docker 監督器執行')
    else:
        spec=recipe(config['recipe'])
        if spec['id']!=key or config['sha256']!=digest(spec):
            raise ValueError('工具 recipe 指紋不符')
        result=https_json(spec['url'])
    sha=write_output(work,argv[-1],result)
    return {'tool':key,'output':argv[-1],'sha256':sha,'config_sha256':digest(config)}


if __name__=='__main__':
    # Fixed worker invoked by existing supervised process. No arbitrary command dispatch.
    p=argparse.ArgumentParser()
    p.add_argument('config')
    p.add_argument('args',nargs='+')
    a=p.parse_args()
    try:
        result=execute(Path.cwd(),a.args,parse_json(a.config))
        print('DUO_TOOL_RESULT='+encode(result),flush=True)
    except (OSError,ValueError,KeyError,TypeError,http.client.HTTPException) as exc:
        print('Tool blocked: '+str(exc),file=sys.stderr)
        sys.exit(1)
