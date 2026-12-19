"""Read official CLI quota windows, without reading credential files."""
import collections,datetime,re,json,subprocess,tempfile,threading,time,math,concurrent.futures,accounts
def number(x):
    try:
        if isinstance(x,bool):return None
        n=float(str(x).strip().rstrip('%'))
        if math.isfinite(n) and n>=0:return n
    except (TypeError,ValueError):pass
def reset(x):
    if isinstance(x,dict):x=x.get('seconds')
    n=number(x)
    if n and n>1000000000:return n*1000 if n<1e11 else n
    if isinstance(x,str):
        try:
            dt=datetime.datetime.fromisoformat(x.replace('Z','+00:00'))
            if dt.tzinfo:return int(dt.timestamp()*1000)
        except ValueError:pass
    if isinstance(x,str) and re.fullmatch(r'[\dTtZz:. +\-/]+',x):return x[:45]
def label(x):
    if not isinstance(x,(str,int,float)):return ''
    s=str(x)[:100]
    return '' if '@' in s or re.search('bearer|oauth|token=|sk-',s,re.I) else s
def codex_windows(result):
    limits=result.get('rateLimitsByLimitId') or {'codex':result.get('rateLimits')}
    out=[]
    for key,info in limits.items():
        if not isinstance(info,dict):continue
        for slot in ['primary','secondary']:
            r=info.get(slot)
            if not isinstance(r,dict):continue
            used=number(r.get('usedPercent'))
            if used is None or used>100:continue
            mins=number(r.get('windowDurationMins'))
            window=(f'{mins/60:g} h' if mins%60==0 else f'{mins:g} min') if mins else slot
            out.append(dict(limitId=str(key),group=label(info.get('limitName') or key),window=window,left=round(100-used,3),unit='%',exhausted=used==100,reset=reset(r.get('resetsAt'))))
    return out
def codex_usage(result):
    """Read optional account fields from the default Codex limit snapshot."""
    rows=codex_windows(result)
    info=result.get('rateLimits')
    groups=result.get('rateLimitsByLimitId')
    primary=groups.get('codex') if isinstance(groups,dict) else None
    snapshots=[v for v in (primary,info) if isinstance(v,dict)]
    data=dict(rows=rows,status='已更新' if rows else '未提供可解析的額度')
    for snapshot in snapshots:
        plan=label(snapshot.get('planType')).strip()
        if plan and plan.lower()!='unknown':
            data['plan']=plan
            break
    for snapshot in snapshots:
        credits=snapshot.get('credits')
        if not isinstance(credits,dict):
            continue
        balance=credits.get('balance')
        if credits.get('unlimited') is True:
            data['credits']={'unlimited':True}
            break
        if isinstance(balance,str) and len(balance)<=40 and re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',balance):
            data['credits']={'balance':balance}
            break
    return data

def google_windows(data):
    out=[]
    if isinstance(data,dict) and isinstance(data.get('command'),dict):
        command=data['command']
        body=command.get('data')
        if command.get('name')=='usage' and isinstance(body,dict) and isinstance(body.get('groups'),list):
            if data.get('status','SUCCESS')!='SUCCESS':return []
            for index,group in enumerate(body['groups'],1):
                if not isinstance(group,dict):continue
                name=label(group.get('name')) or f'未標示模型 · 第 {index} 組'
                desc=group.get('description','')
                members=[]
                if isinstance(desc,str) and desc.startswith('Models within this group:'):
                    members=[label(m.strip()) for m in desc.split(':',1)[1].split(',')[:24] if label(m.strip())]
                for b in group.get('buckets') or []:
                    if not isinstance(b,dict):continue
                    frac=number(b.get('remaining_fraction'))
                    if frac is None or frac>1:continue
                    out.append(dict(group=name,members=members,bucket=label(b.get('id')),
                        window=label(b.get('window') or b.get('name')),left=round(frac*100,3),
                        unit='%',exhausted=frac==0,reset=reset(b.get('reset_time'))))
            if out:return out

    def walk(obj,group='',period='',depth=0):
        if depth>12:return
        if isinstance(obj,list):
            for v in obj:walk(v,group,period,depth+1)
            return
        if isinstance(obj,str) and obj.strip().startswith(('{','[')):
            try:walk(json.loads(obj),group,period,depth+1)
            except ValueError:pass
        if not isinstance(obj,dict):return
        d={re.sub('[^a-z0-9]','',k.lower()):v for k,v in obj.items()}
        def get(*names):
            return next((d[k] for k in names if d.get(k) is not None),None)
        def clean(x):
            if isinstance(x,dict):x=x.get('name') or x.get('displayName')
            if isinstance(x,list):x=' / '.join(label(v) for v in x[:5])
            x=label(x).strip()
            return '' if x.casefold() in ('usage','quota','quotas','limits','models','model usage','antigravity') else x
        def iswindow(x):return re.search(r'week|hour|daily|minute|remaining|[0-9]+\s*h\b',x,re.I)
        g=group;w=period
        for key in ['name','label','title','displayname','model','modelname','models','modelnames','group','groupname','modelgroup','modelgroupname','modelgrouplabel','modelgroupdisplayname','quotagroup','quotaGroupName'.lower()]:
            val=clean(d.get(key))
            if not val:continue
            if iswindow(val):w=val
            elif key not in ('name','title','label') or not g or re.search('gemini|claude|gpt',val,re.I):g=val
        w=label(get('limitname','window','period','duration','windowname','limittype','resetperiod','windowduration')) or w
        left=number(get('remainingpercent','remainingpercentage','percentremaining','percentageleft','percentleft','quotaremainingpercent','remainingpct'))
        frac=number(get('remainingfraction','fractionremaining','quotaremainingfraction'))
        used=number(get('usedpercent','usedpercentage','percentused'))
        raw=get('remaining','left','remainingquota','remainingcount','remainingamount')
        unit='%'
        if left is None and frac is not None and frac<=1:left=100*frac
        if left is None and used is not None and used<=100:left=100-used
        if left is None and isinstance(raw,str) and raw.strip().endswith('%'):left=number(raw)
        if left is None and (get('remainingcount') is not None or str(get('unit')).lower() in ('count','requests','credits')):
            left=number(raw);unit='次數／點數'
        if left is not None and (unit!='%' or left<=100):
            out.append(dict(group=g or '未標示模型',window=w,left=round(left,3),unit=unit,exhausted=left==0,reset=reset(get('resetsat','resettime','resetat','resettimeiso','nextresettime','resetstimestamp','reset'))))
        for k,v in obj.items():
            if isinstance(v,(dict,list)) or k in ('response','result'):
                child=label(k) if re.search('gemini|claude|gpt',k,re.I) else g
                win=label(k) if re.search('weekly|hour|daily|minute',k,re.I) else w
                walk(v,child,win,depth+1)
    walk(data)
    counts=collections.Counter(r['window'] for r in out if r['group']=='未標示模型')
    indices=collections.Counter()
    for row in out:
        if row['group']=='未標示模型' and counts[row['window']]>1:
            indices[row['window']]+=1
            row['group']+=' · 第 '+str(indices[row['window']])+' 筆'
    return out[:50]
def text_windows(text):
    out=[]
    for line in re.sub(r'\x1b\[[0-9;]*m','',text).splitlines():
        match=re.search(r'(\d+(?:\.\d+)?)\s*%',line)
        if match and re.search('gemini|claude|gpt',line,re.I) and 'used' not in line.lower() and float(match[1])<=100:
            out.append(dict(group=label(line[:match.start()].strip()),window='',left=float(match[1]),unit='%',reset=label(line[match.end():].strip())))
    return out
def rpc(command,env,cwd,*,details=False):
    p=subprocess.Popen(command+['app-server'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,cwd=cwd,env=env)
    timer=threading.Timer(16,p.kill);timer.start()
    def send(msg):
        p.stdin.write((json.dumps(msg)+'\n').encode());p.stdin.flush()
    def read(n):
        for line in p.stdout:
            try:o=json.loads(line)
            except ValueError:continue
            if o.get('id')==n:return o['result']
        raise TimeoutError()
    try:
        send(dict(id=1,method='initialize',params=dict(clientInfo=dict(name='duo_local',title='Duo',version='6.0.3'))))
        read(1);send(dict(method='initialized'));send(dict(id=2,method='account/rateLimits/read'))
        raw=read(2)
        return codex_usage(raw) if details else codex_windows(raw)
    finally:
        timer.cancel();p.stdin.close()
        try:p.wait(timeout=1)
        except subprocess.TimeoutExpired:p.kill();p.wait()
        p.stdout.close()
def fetch(provider):
    try:
        _,command,env=accounts.resolve(provider)
        with tempfile.TemporaryDirectory() as cwd:
            if provider=='o':return rpc(command,env,cwd,details=True)
            else:
                def agy(args):
                    return subprocess.run(command+['usage']+args,env=env,cwd=cwd,capture_output=True,timeout=14).stdout.decode(errors='replace')
                try:rows=google_windows(json.loads(agy(['--json'])))
                except ValueError:rows=[]
                if any(row['group'].startswith('未標示') for row in rows):
                    try:
                        raw=agy([])
                        hints=text_windows(raw)
                        for row in rows:
                            if not row['group'].startswith('未標示') or row['unit']!='%':continue
                            isweek=bool(re.search('week',row['window'],re.I))
                            window='week|7d|168h' if isweek else 'five.hour|5 ?h'
                            names={re.split(r'week|7d|168h|five.hour|5 ?h',h['group'],flags=re.I)[0].strip(' -:│|') for h in hints if re.search(window,h['group'],re.I) and abs(row['left']-h['left'])<0.00051}
                            if len(names)==1 and len([r for r in rows if row['window']==r['window'] and r['left']==row['left']])==1:
                                name=names.pop()
                                if re.search('gemini|claude|gpt',name,re.I):row['group']=name
                    except (OSError,subprocess.TimeoutExpired):pass
                if not rows:
                    raw=agy([])
                    rows=text_windows(raw)
                    lines=[line[:220] for line in raw.splitlines() if re.search(r'quota|weekly|hour|reset|gemini|claude|gpt|%',line,re.I) and not re.search(r'@|key|token|oauth|bearer|https?://',line,re.I)]
                    return dict(rows=rows,text='\n'.join(lines[:45]),status='CLI 文字模式' if rows else '未提供可解析的額度')
        return dict(rows=rows,status='已更新' if rows else '未提供可解析的額度')
    except Exception:return dict(rows=[],status='未取得資料，請核對 CLI 登入或版本')
_locks={p:threading.Lock() for p in ('o','g')}
_cache={}
def snapshot(provider=None):
    if provider is None:
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            a,b=pool.map(snapshot,['o','g'])
        return dict(at=max(a['at'],b['at']),o=a['o'],g=b['g'])
    if provider not in _locks:raise ValueError('不明服務')
    with _locks[provider]:
        cached=_cache.get(provider)
        now=time.time()
        if cached and now-cached['at']<15:
            reset_crossed=any(row.get('exhausted') is True and type(row.get('reset')) in (int,float)
                              and cached['at']*1000 < row['reset'] <= now*1000
                              for row in cached[provider].get('rows',[]))
            if not reset_crossed:return cached
        data=fetch(provider)
        _cache[provider]={'at':time.time(),provider:data}
        return _cache[provider]

_auth_cache={'at':0.0,'alerts':[],'busy':False}
def auth_alerts(force=False):
    now=time.time()
    if not force:
        if now-_auth_cache['at']>=60 and not _auth_cache['busy']:
            _auth_cache['busy']=True
            def _bg():
                try:auth_alerts(force=True)
                finally:_auth_cache['busy']=False
            threading.Thread(target=_bg,daemon=True).start()
        return list(_auth_cache['alerts'])
    alerts=[]
    for p,label,cmd_hint in (('g','Gemini（Antigravity）','agy login'),('o','Codex（GPT）','codex login')):
        try:
            snap=snapshot(p).get(p,{})
            if snap.get('auth_expired'):
                alerts.append({'provider':p,'label':label,'command':cmd_hint,'message':f'{label} 登入憑證已過期，請在 Ubuntu 終端執行 {cmd_hint} 重新登入。'})
                continue
            if not snap.get('rows'):
                _,command,env=accounts.resolve(p)
                check_args=['login','--status'] if p=='g' else ['login','status']
                proc=subprocess.run(command+check_args,env=env,capture_output=True,timeout=8)
                combined=(proc.stdout+proc.stderr).decode(errors='replace')
                if proc.returncode!=0 or re.search(r'not signed in|not logged in|please sign in|expired',combined,re.I):
                    alerts.append({'provider':p,'label':label,'command':cmd_hint,'message':f'{label} 登入憑證已過期，請在 Ubuntu 終端執行 {cmd_hint} 重新登入。'})
        except Exception:
            pass
    _auth_cache['at']=now
    _auth_cache['alerts']=alerts
    return list(alerts)
