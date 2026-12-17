"""Local document intake, repository snapshots and paired experiments."""
import csv,io,math,statistics,json,random,re,zipfile,hashlib
from pathlib import PurePosixPath
from urllib.parse import quote
import lab

def allowed(name):
    path=PurePosixPath(name)
    skip={'venv','node_modules','dist','build','__pycache__','vendor','target','env','coverage'}
    return (not path.is_absolute() and not any(x.startswith('.') or x.lower() in skip for x in path.parts)
            and not re.search('secret|credential|password|token|private.key|lock.json|min.js',name,re.I)
            and path.suffix.lower() in '.md .txt .py .rs .java .cpp .c .h .go .js .ts .tsx .jsx .vue .toml .yaml .yml .json .r .sql .cs .sh .xml .html .css'.split())
def rank(name):
    return (0 if name.lower()=='readme.md' else 1 if 'test' in name.lower() or name.endswith(('.py','.ts','.js')) else 2,name.count('/'),name)
def snapshot(files,get,label,limit):
    ordered=sorted(files,key=rank)
    if not ordered:raise ValueError('找不到可讀程式碼或說明文件')
    pick=ordered[:limit]
    pieces=[];used=0
    for name in pick:
        try:content=get(name)
        except (OSError,ValueError,KeyError,RuntimeError,zipfile.BadZipFile):continue
        if not content or '\0' in content:continue
        share=(46000-used)//(len(pick)-len(pieces))
        block='\n'.join(f'{i} {s}' for i,s in enumerate(content.splitlines(),1))
        excerpt=block[:share]+(' …[截斷]' if len(block)>share else '')
        pieces.append('\n## '+name+'\n'+excerpt);used+=len(excerpt)
    if not pieces:raise ValueError('沒有可讀內容，請確認檔案編碼或 GitHub 額度')
    return (f'{label}｜符合條件 {len(ordered)} 檔，已節錄 {len(pieces)} 檔。檔案索引（最多 120）：\n'+'\n'.join(ordered[:120])[:5000]+'\n'+'\n'.join(pieces))[:56000]
def archive(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        entries=z.infolist()
        if len(entries)>8000:raise ValueError('ZIP 項目超過 8000')
        files=[i.filename for i in entries if allowed(i.filename) and 0<i.file_size<=400000 and len(i.filename)<240 and not i.flag_bits&1]
        return snapshot(files,lambda n:z.read(n).decode('utf-8-sig'),'本機 ZIP',50)
def repo(d):
    m=re.fullmatch(r'https://github\.com/([\w.-]+)/([\w.-]+)/?',d['query'].strip())
    if not m:raise ValueError('請輸入 https://github.com/擁有者/專案')
    project='/'.join(m.groups()).removesuffix('.git')
    ref=d.get('ref','').strip() or 'HEAD'
    if '..' in project+ref or not re.fullmatch(r'[\w./-]{1,180}',ref):raise ValueError('分支名稱錯誤')
    api='https://api.github.com/repos/'+project
    sha=json.loads(lab.read(api+'/commits/'+quote(ref,safe='')))['sha']
    if not re.fullmatch('[a-f0-9]{40}',sha):raise ValueError('無法確認版本')
    tree=json.loads(lab.read(api+'/git/trees/'+sha+'?recursive=1'))
    files=[f['path'] for f in tree['tree'] if f['type']=='blob' and allowed(f['path']) and f.get('size',0)<=400000 and len(f['path'])<240]
    def get(n):return lab.read('https://raw.githubusercontent.com/'+project+'/'+sha+'/'+quote(n))
    return snapshot(files,get,project+' @ '+sha+('（索引不完整）' if tree.get('truncated') else ''),12)
def experiment(d):
    text=d['text'].strip().lstrip('\ufeff')
    if not 2<=len(text.splitlines())<=1001:raise ValueError('限 2 至 1000 組配對')
    summary=lab.paired(text)
    rows=list(csv.DictReader(io.StringIO(text)))
    direction=d.get('direction','min')
    if direction not in ('min','max'):raise ValueError('指標方向錯誤')
    values=[(float(r['baseline'])-float(r['candidate']))*(1 if direction=='min' else -1) for r in rows]
    if any(abs(x)>1e100 for x in values):raise ValueError('差值超過範圍')
    rng=random.Random(42);n=len(values)
    samples=sorted(sum(rng.choices(values,k=n))/n for _ in range(3000))
    lo,hi=samples[75],samples[2924]
    verdict='區間含零，方向未定' if lo<=0<=hi else ('區間全為正' if lo>0 else '區間全為負')
    return summary+'\n'+('越低越好' if direction=='min' else '越高越好')+f'。正值代表改善。平均改善 {statistics.mean(values):.6g}，配對 bootstrap 95% 區間 [{lo:.6g}, {hi:.6g}]。{verdict}。\n重抽 3000 次，亂數種子 42。假設各配對獨立，需確認相同評估條件。'+('樣本少於 10 組，區間僅供探索。' if n<10 else '')+'\nCSV SHA256 '+hashlib.sha256(text.encode()).hexdigest()

def compare(d):
    url=d['query'].strip().removesuffix('/').removesuffix('.git')
    match=re.fullmatch(r'https://github\.com/([\w.-]+/[\w.-]+)',url)
    refs=[d.get(k,'').strip() for k in ('base','ref')]
    if not match or '..' in url or any(not re.fullmatch(r'[\w./-]{1,150}',r) or '..' in r for r in refs):
        raise ValueError('請填寫公開專案網址與兩個分支或 SHA')
    prefix='https://api.github.com/repos/'+match[1]
    commits=[json.loads(lab.read(prefix+'/commits/'+quote(r,safe='')))['sha'] for r in refs]
    if not all(re.fullmatch('[0-9a-f]{40}',c) for c in commits):raise ValueError('無法取得提交版本')
    result=json.loads(lab.read(prefix+'/compare/'+'...'.join(commits)))
    files=result.get('files',[])
    lines=[url,'GitHub 三點比較（共同祖先到目標版本）','...'.join(commits),'回傳 '+str(len(files))+' 檔，最多節錄 30 份文字差異。']
    for f in [f for f in files if allowed(f['filename'])][:30]:
        lines.append(f"{f['filename']} · {f['status']} +{f['additions']} -{f['deletions']}")
        patch=f.get('patch','[GitHub 未提供差異]')
        lines.append(patch[:3500]+(' [截斷]' if len(patch)>3500 else ''))
    summary='\n'.join(lines)
    return summary[:54000]+('\n[已截斷]' if len(summary)>54000 else '')

def dashboard(d):
    summary=experiment(d)
    rows=list(csv.DictReader(io.StringIO(d['text'].strip().lstrip('\ufeff'))))
    sign=1 if d.get('direction','min')=='min' else -1
    vals=[sign*(float(x['baseline'])-float(x['candidate'])) for x in rows]
    return dict(summary=summary,mean=statistics.mean(vals),n=len(vals),wins=sum(v>0 for v in vals),data=[[r['seed'][:48],v] for r,v in zip(rows,vals)][:40])
