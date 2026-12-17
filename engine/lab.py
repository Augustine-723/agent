import os,csv,io,json,math,re,statistics,subprocess,uuid,shutil
from urllib.request import Request,urlopen
from urllib.parse import quote,urlsplit

def paired(text):
    rows=list(csv.DictReader(io.StringIO(text.strip().lstrip('\ufeff'))))
    if len(rows)<2 or list(rows[0])!=['seed','baseline','candidate']:
        raise ValueError('需要 seed,baseline,candidate 三欄及至少兩組配對')
    ids=set(); differences=[]
    for r in rows:
        k=(r['seed'] or '').strip()
        if None in r or not k or k in ids:raise ValueError('欄位數錯誤或 seed 缺漏、重複')
        ids.add(k)
        try:d=float(r['candidate'])-float(r['baseline'])
        except (ValueError,TypeError):raise ValueError('請檢查數值欄位')
        if not math.isfinite(d):raise ValueError('數值必須有限')
        differences.append(d)
    return f'配對數 {len(ids)}。差值 = candidate − baseline。平均 {statistics.mean(differences):.6g}，樣本標準差 {statistics.stdev(differences):.6g}，中位數 {statistics.median(differences):.6g}。候選值較低 {sum(d<0 for d in differences)} 組，持平 {differences.count(0)} 組。僅描述統計，須確認相同情境與指標方向。'

def read(url):
    with urlopen(Request(url,headers={'User-Agent':'DuoResearch/3.0'}),timeout=18) as r:
        data=r.read(1000001)
        if len(data)>1000000:raise ValueError('檔案或回應太大')
        return data.decode('utf-8-sig')

def research(d):
    q=d['query'].strip()
    if not q or len(q)>500:raise ValueError('請提供查詢內容，限 500 字')
    if d['kind']=='github':
        u=urlsplit(q)
        if u.scheme!='https' or u.netloc!='github.com' or not re.fullmatch(r'/[\w.-]+/[\w.-]+/blob/[\w./-]+',u.path) or '..' in u.path:
            raise ValueError('請貼上公開 GitHub 檔案網址，需包含 /blob/')
        raw=read('https://raw.githubusercontent.com'+u.path.replace('/blob/','/',1))
        if '\x00' in raw:raise ValueError('請選純文字檔案')
        return q+'\n'+'\n'.join(f'L{i} {l}' for i,l in enumerate(raw.splitlines(),1))[:24000]
    doi=re.sub(r'^(https://doi.org/|doi:\s*)','',q,flags=re.I)
    exact=bool(re.match(r'10\.\d{4,9}/',doi))
    m=json.loads(read('https://api.crossref.org/works'+('/'+quote(doi,safe='') if exact else '?rows=5&query.bibliographic='+quote(q))))['message']
    results=[]
    for item in ([m] if exact else m['items']):
        if exact and item['DOI'].lower()!=doi.lower():raise ValueError('DOI 回傳不符')
        year=item.get('published',{}).get('date-parts',[['?']])[0][0]
        results.append(f"{year} · {(item.get('title') or ['?'])[0]}\nhttps://doi.org/{item['DOI']}")
    return ('DOI 登錄相符' if exact else 'Crossref 候選文獻')+'，僅核對書目，未驗證正文。\n'+'\n\n'.join(results)

def local_docker():
    if not shutil.which('docker'):raise ValueError('找不到 Docker。未執行程式。')
    if os.getenv('DOCKER_HOST') and not os.environ['DOCKER_HOST'].startswith(('unix:','npipe:')):raise ValueError('僅支援本機 Docker。')
    ctx=subprocess.check_output(['docker','context','inspect','--format','{{.Endpoints.docker.Host}}'],timeout=10).strip()
    if not ctx.startswith((b'unix:',b'npipe:')):raise ValueError('請切換至本機 Docker context')
def run_python(d):
    local_docker()
    profile=d.get('profile','standard')
    configs={'standard':('python:3.12-slim','256m',20),'sumo':('duo-sumo:6','768m',60),'torch':('duo-torch:6','1536m',90)}
    if profile not in configs:raise ValueError('實驗設定檔無效')
    image,memory,duration=configs[profile]
    code=d['code'];tests=d['tests']
    if not tests.strip() or not code.strip() or len(code+tests)>40000:raise ValueError('請填寫程式與測試，合計限四萬字')
    name='duo-'+uuid.uuid4().hex
    command=['docker','run','--rm','--pull=never','--name',name,'--network=none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges','--pids-limit=32','--memory='+memory,'--cpus=1','--user=65534:65534','--log-driver=none','--tmpfs=/tmp:rw,noexec,nosuid,size=64m','--workdir=/tmp','-i',image,'python','-IB','-c',
        """import json,sys,subprocess
code,tests=json.load(sys.stdin)
p=subprocess.Popen([sys.executable,'-IB','-'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
import threading
threading.Thread(target=lambda:(p.stdin.write((code+'\\n'+tests).encode()),p.stdin.close()),daemon=True).start()
out=p.stdout.read(12001)
if len(out)>12000:p.kill()
sys.stdout.buffer.write(out[:12000])
sys.exit(99 if len(out)>12000 else p.wait())"""]
    try:
        p=subprocess.run(command,input=json.dumps([code,tests]).encode(),capture_output=True,timeout=duration)
    except subprocess.TimeoutExpired:
        subprocess.run(['docker','rm','-f',name],capture_output=True,timeout=10)
        raise ValueError('執行超時，已要求移除容器')
    if p.returncode==125:raise ValueError('請檢查 Docker Desktop 及映像 '+image)
    return {'exit':p.returncode,'output':(p.stdout+p.stderr)[:12000].decode(errors='replace')}
