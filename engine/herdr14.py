"""Local Herdr transport. Duo owns the work journal and all acceptance decisions."""
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

import research117 as journal


def enabled():
    value = os.environ.get('DUO_RUNTIME', 'local')
    if value not in ('local', 'herdr'):
        raise ValueError('DUO_RUNTIME 必須為 local 或 herdr')
    return value == 'herdr'


def executable():
    path = shutil.which('hc')
    if not path:
        raise ValueError('已選擇 Herdr，但找不到 hc。請安裝後再續跑。')
    return path


def start_once(folder, name, argv):
    """Claim before sending the command. Unknown launch outcomes are never retried."""
    if (folder/'launch.claim').exists():
        return
    hc = executable()
    try:
        (folder/'launch.claim').mkdir()
    except FileExistsError:
        return
    try:
        result = subprocess.run(
            [hc, 'run', '--bg', '--no-parent', '--name', name, '--cwd', str(folder), '--', *argv],
            capture_output=True, text=True, timeout=20,
        )
        journal.atomic(folder/'launch.json', {
            'terminal': name, 'exit': result.returncode,
            'detail': (result.stderr or result.stdout)[-1500:],
        })
    except (OSError, subprocess.TimeoutExpired) as error:
        journal.atomic(folder/'launch.json', {'terminal':name,'exit':None,'detail':str(error)[:1500]})


def model_folder(root, pending):
    if not re.fullmatch('[a-f0-9]{32}',pending['id']):
        raise ValueError('Herdr request ID 無效')
    return Path(root)/'herdr14'/pending['id']


def prepare_model(root, provider, model, effort, stage, prompt, *, native=None):
    key = uuid.uuid4().hex
    pending = {'id':key,'terminal':'duo-m-'+key[:24],'stage':stage,'provider':provider,
               'model':model,'effort':effort,'created':time.time()}
    folder = model_folder(root,pending)
    folder.mkdir(parents=True,mode=0o700)
    request = {**pending,'prompt':prompt}
    if native:
        request['native'] = native
    journal.atomic(folder/'request.json',request)
    return pending


def launch_model(root, pending):
    folder = model_folder(root,pending)
    start_once(folder,pending['terminal'],[sys.executable,str(Path(__file__).resolve()),'model',str(folder)])


def result(root, pending):
    folder = model_folder(root,pending)
    path=folder/'result.json'
    answer=None
    if path.exists():
        if path.stat().st_size>8_000_000:
            raise ValueError('Herdr 回覆超過上限')
        answer=json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(answer,dict):
            raise ValueError('Herdr 回覆格式無效')
    if answer is not None:
        if answer.get('id')!=pending['id']:
            raise ValueError('Herdr 回覆識別碼不符')
        return answer
    if time.time()-pending['created']>360:
        import execution11
        raise execution11.Blocked('Herdr 回覆未確認。請核對終端 '+pending['terminal']+'；不會重複啟動。','herdr-pending')
    return None


def model_worker(folder):
    import accounts
    request=journal.read_json(folder/'request.json')
    try:
        (folder/'worker.claim').mkdir()
    except FileExistsError:
        return
    try:
        provider=request['provider']
        print('Duo · '+request['stage']+' · '+provider,flush=True)
        if request.get('native'):
            import native14
            answer=native14.edit(folder,request)
        elif provider=='f':
            answer=accounts.invoke_fable(request['model'],request['prompt'])
        else:
            answer=accounts.invoke(provider,request['model'],request['prompt'],effort=request['effort'])
        output={'answer':answer}
        print('Duo · 已保存模型回覆',flush=True)
    except Exception as error:
        output={'error':str(error)[:800],'quota':isinstance(error,accounts.Exhausted)}
        print('Duo · '+output['error'],flush=True)
    journal.atomic(folder/'result.json',{'id':request['id'],**output})


if __name__=='__main__':
    if len(sys.argv)!=3 or sys.argv[1]!='model':
        raise SystemExit('herdr14.py model <request folder>')
    model_worker(Path(sys.argv[2]))
