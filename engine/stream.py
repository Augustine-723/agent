import json,threading,subprocess,os,signal
from accounts import agy_result
def run(cmd,data,cwd,env,provider,emit):
    """Only forward answer text. Never forward raw events, tool traces or reasoning."""
    argv=cmd+(['--json','-'] if provider=='o' else [])
    kwargs={'creationflags':subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=='nt' else {'start_new_session':True}
    with subprocess.Popen(argv,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,cwd=cwd,env=env,**kwargs) as proc:
        def stop():
            if proc.poll() is not None:return
            try:
                if os.name=='nt':subprocess.run(['taskkill.exe','/T','/F','/PID',str(proc.pid)],capture_output=True,timeout=4)
                else:os.killpg(proc.pid,signal.SIGKILL)
            except OSError:pass
            finally:
                if proc.poll() is None:proc.kill()
        def send():
            try:proc.stdin.write(data);proc.stdin.close()
            except OSError:pass
        timer=threading.Timer(max(60,int(os.environ.get('DUO_CLI_TIMEOUT','900'))),stop);timer.start()
        threading.Thread(target=send,daemon=True).start()
        end=''
        try:
            for line in proc.stdout:
                try:event=json.loads(line)
                except ValueError:continue
                if not isinstance(event,dict):continue
                u=event.get('usage') if event.get('type')=='turn.completed' else (event.get('result') or {}).get('usage') if event.get('event')=='result' else None
                if isinstance(u,dict):
                    fields={k:v for k,v in u.items() if k in ('input_tokens','output_tokens','total_tokens') and type(v)==int and v>=0}
                    if fields:emit({'usage':fields})
                if provider=='o':
                    item=event.get('item') or {}
                    if event.get('type')=='item.completed' and item.get('type')=='agent_message':
                        end=item.get('text','');emit({'preview':end})
                    if event.get('type') in ('turn.failed','error'):end=''
                elif event.get('event')=='step_update':
                    step=event.get('step_update') or {}
                    if step.get('step_type')=='agent_response' and step.get('text_delta'):emit({'delta':step['text_delta']})
                elif event.get('event')=='result':
                    end=agy_result(event.get('result'))
                elif 'event' not in event and 'status' in event:
                    end=agy_result(event)
            if proc.wait() or not end.strip():raise ValueError('CLI 未回傳完整答案。請核對登入、額度、模型及 CLI 版本。')
            return end.strip()
        finally:
            timer.cancel();stop()
