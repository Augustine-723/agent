import json,os,shutil,subprocess,tempfile,re

class Exhausted(ValueError):
    pass


class ModelTimeout(ValueError):
    def __init__(self, phase, seconds):
        self.phase, self.seconds = phase, seconds
        super().__init__(f'模型 CLI {phase}逾時（{seconds} 秒），尚未取得完整結果')


def checked_run(*args, phase='回覆', timeout, **kwargs):
    if not kwargs.get('input') and 'stdin' not in kwargs:
        kwargs.pop('input', None)
        kwargs['stdin'] = subprocess.DEVNULL
    if os.name != 'nt' and 'start_new_session' not in kwargs:
        kwargs['start_new_session'] = True
    try:
        return subprocess.run(*args,timeout=timeout,**kwargs)
    except subprocess.TimeoutExpired:
        # Never surface raw argv or partial provider data as a status message.
        raise ModelTimeout(phase,timeout) from None

CLI_TIMEOUT=max(60,int(os.environ.get('DUO_CLI_TIMEOUT','900')))
QUOTA_ERROR=r"quota.{0,30}(exceeded|exhausted|reached)|usage limit|rate.limit.{0,20}(exceeded|reached)|resource_exhausted|insufficient_quota"

def resolve(provider):
    tool={'o':'codex','g':'agy','c':'agy','f':'claude'}[provider]
    env={k:v for k,v in os.environ.items() if not k.upper().startswith(('OPENAI_','CODEX_API','CODEX_ACCESS','ANTHROPIC_','GOOGLE_','GEMINI_','AZURE_OPENAI','VERTEX_','AGY_','ANTIGRAVITY_'))}
    exe=shutil.which(tool)
    if not exe:raise ValueError('找不到 '+tool+'，安裝後請重開 Duo')
    cmd=[exe]
    if exe.lower().endswith(('.cmd','.bat','.ps1')):
        js=os.path.join(os.path.dirname(exe),'node_modules','@openai','codex','bin','codex.js')
        if tool!='codex' or not os.path.isfile(js) or not shutil.which('node'):raise ValueError('請安裝原生 CLI 或 npm 版 Codex')
        cmd=[shutil.which('node'),js]
    return tool,cmd,env

def agy_models():
    """Read the current CLI catalogue without a model request; None means unknown."""
    try:
        _,cmd,env=resolve('g')
        with tempfile.TemporaryDirectory() as folder:
            result=checked_run(cmd+['models'],capture_output=True,cwd=folder,env=env,
                               timeout=20,phase='模型清單查詢')
        if result.returncode:return None
        rows=[]
        for line in result.stdout.decode(errors='replace').splitlines():
            line=re.sub(r'\x1b\[[0-9;]*m','',line).strip()
            match=re.fullmatch(r'((?:gemini|claude)-[A-Za-z0-9._-]+)\s+(.+)',line)
            if match and match[1] not in rows:rows.append(match[1])
        return rows or None
    except (ValueError,OSError,subprocess.SubprocessError):
        return None


def available_model(provider, requested):
    """Adaptive routes may substitute only the same provider and effort tier."""
    if provider not in ('g','c'):return requested
    catalogue=agy_models()
    if catalogue is None:return requested
    prefix='gemini-' if provider=='g' else 'claude-'
    models=[model for model in catalogue if model.startswith(prefix)]
    if requested in models:return requested
    tier=requested.rsplit('-',1)[-1]
    if tier in ('low','medium','high','xhigh'):
        for model in models:
            if model.endswith('-'+tier):return model
    raise ValueError('目前 CLI 模型清單找不到指定模型或同推理等級的替代模型')


def agy_result(result):
    """A transport SUCCESS is not a successful tool/answer result."""
    if not isinstance(result,dict):return ''
    if result.get('denied_actions'):
        raise ValueError('Antigravity 工具權限遭拒，未完成本步')
    answer=result.get('response')
    return answer if result.get('status')=='SUCCESS' and isinstance(answer,str) else ''


def invoke_fable(model, prompt):
    _,cmd,env=resolve('f')
    if model!='fable' and not re.fullmatch(r'claude-fable-[A-Za-z0-9.-]+',model):
        raise ValueError('請設定有效的 Claude Fable 模型 ID')
    with tempfile.TemporaryDirectory() as folder:
        login=checked_run(cmd+['auth','status'],capture_output=True,cwd=folder,env=env,timeout=20,phase='登入檢查')
        if login.returncode:
            raise ValueError('請在 Duo 主機執行 claude auth login')
        result=checked_run(cmd+['-p','--model',model,'--tools','','--no-session-persistence',
                                  '--strict-mcp-config','--mcp-config','{"mcpServers":{}}','--disallowedTools','mcp__*'],
                              input=prompt.encode(),capture_output=True,cwd=folder,env=env,timeout=CLI_TIMEOUT)
        answer=result.stdout.decode(errors='replace').strip()
        if result.returncode or not answer:
            detail=result.stderr.decode(errors='replace').strip()[-350:]
            if re.search(QUOTA_ERROR,detail,re.I):
                raise Exhausted('CLI 回報額度或速率限制')
            raise ValueError('Claude Fable 未回傳結果'+('：'+detail if detail else '，請核對模型可用性'))
        return answer


def invoke(provider,model='',prompt=None,emit=None,*,effort=None,json_schema=None):
    if effort is not None and (provider!='o' or effort not in ('low','medium','high','xhigh')):
        raise ValueError('不支援的模型推理設定')
    tool,cmd,env=resolve(provider)
    if model and not re.fullmatch('[A-Za-z0-9][A-Za-z0-9._-]{0,95}',model):raise ValueError('請填模型 ID')
    with tempfile.TemporaryDirectory() as folder:
        def run(args,data=b'',timeout=20):
            p=checked_run(cmd+args,input=data,capture_output=True,cwd=folder,env=env,timeout=timeout,
                          phase='登入檢查' if args[0]=='login' else '回覆')
            return p.returncode,(p.stdout+p.stderr).decode(errors='replace').lower(),p.stdout.decode(errors='replace')
        rc,msg,_=run(['login','status'] if tool=='codex' else ['login','--status'])
        msg=re.sub(r'\x1b\[[0-9;]*m','',msg)
        pattern=r'(?m)^\s*logged in (?:with|using) chatgpt\b' if tool=='codex' else r'(?m)^\s*signed in as .+\(google (?:oauth|ai [^)]*)\)'
        if rc or 'not logged' in msg or 'not signed' in msg or 'api key' in msg or not re.search(pattern,msg):
            raise ValueError('請先使用個人帳號執行 '+tool+' login，再確認登入狀態')
        if prompt is None:return tool+' 登入指令檢查通過'
        prompt='只以文字回答，不呼叫工具，不讀取本機檔案，不執行指令。\n'+prompt
        opts=['--model',model] if model else []
        import stream
        if provider=='c' and not model.startswith('claude-'):raise ValueError('請選擇 Claude 模型')
        schema_opts=[]
        if json_schema is not None and not emit:
            schema_file=os.path.join(folder,'schema.json')
            with open(schema_file,'w',encoding='utf-8') as sf:
                json.dump(json_schema,sf,ensure_ascii=False)
            schema_opts=['--output-schema',schema_file] if tool=='codex' else ['--json-schema',schema_file]
        schema_err_re=re.compile(r'(?:unknown|unrecognized|unsupported|invalid).*(?:schema|option|flag)|cannot be (?:used|combined) with.*schema',re.I)
        if tool=='codex':
            if effort:
                opts+=['-c', 'model_reasoning_effort='+json.dumps(effort)]
            if emit:return stream.run(cmd+['exec','--ephemeral','--skip-git-repo-check','--sandbox','read-only']+opts,prompt.encode(),folder,env,provider,emit)
            rc,diagnostic,answer=run(['exec','--ephemeral','--skip-git-repo-check','--sandbox','read-only']+opts+schema_opts+['-'],prompt.encode(),CLI_TIMEOUT)
            if schema_opts and rc and schema_err_re.search(diagnostic):
                rc,diagnostic,answer=run(['exec','--ephemeral','--skip-git-repo-check','--sandbox','read-only']+opts+['-'],prompt.encode(),CLI_TIMEOUT)
        else:
            if provider=='g' and not model.lower().startswith('gemini'):raise ValueError('請從 agy models 選擇 Gemini 模型 ID')
            data=json.dumps({'event':'user','message':{'content':prompt}})+'\n'
            if emit:return stream.run(cmd+['--sandbox','--input-format','stream-json','--output-format','stream-json']+opts,data.encode(),folder,env,provider,emit)
            rc,diagnostic,out=run(['--sandbox','--input-format','stream-json','--output-format','stream-json']+opts+schema_opts,data.encode(),CLI_TIMEOUT)
            if schema_opts and rc and schema_err_re.search(diagnostic):
                rc,diagnostic,out=run(['--sandbox','--input-format','stream-json','--output-format','stream-json']+opts,data.encode(),CLI_TIMEOUT)
            answer=''
            for line in out.splitlines():
                try:item=json.loads(line)
                except ValueError:continue
                if isinstance(item,dict) and item.get('event')=='result':
                    answer=agy_result(item.get('result'))
                elif isinstance(item,dict) and 'event' not in item and 'status' in item:
                    answer=agy_result(item)
        if (rc or not answer.strip()) and re.search(QUOTA_ERROR,diagnostic,re.I):
            raise Exhausted('CLI 回報額度或速率限制')
        if rc or not answer.strip():raise ValueError(tool+' 沒有完成，請檢查帳號額度、CLI 版本、模型及沙箱支援，或手動轉貼')
        return answer.strip()

if __name__=='__main__':
    for p in ('o','g'):
        try:print(invoke(p))
        except Exception as e:print('CHECK:',e)
