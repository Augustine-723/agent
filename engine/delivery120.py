"""Deliver a locally verified change as a fast-forward on the authorized branch."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

import research117
import studio
import workspace11


class RevalidationRequired(ValueError):
    def __init__(self, base):
        super().__init__('交付基準需要重新驗證')
        self.base=base


def git(root, *args, content=None, env=None):
    if env is None:
        env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    proc=subprocess.run(['git','-C',str(root),*args],input=content,capture_output=True,env=env,timeout=30)
    if proc.returncode:
        error=proc.stderr.decode(errors='replace').strip() or ' '.join(args[:2])
        raise ValueError('Git 無法完成：'+error[:300])
    return proc.stdout


def checked_head(root, branch):
    if Path(os.fsdecode(git(root,'rev-parse','--show-toplevel').strip())).resolve()!=root:
        raise ValueError('工作區須指定 Git 專案根目錄')
    if git(root,'branch','--show-current').decode().strip()!=branch:
        raise ValueError('目前簽出的分支與指定交付分支不同')
    if git(root,'status','--porcelain=v1','--untracked-files=all','--ignore-submodules=none'):
        raise ValueError('工作區有未提交的變更或未追蹤檔案')
    for marker in ('MERGE_HEAD','CHERRY_PICK_HEAD','rebase-merge','rebase-apply'):
        path=Path(os.fsdecode(git(root,'rev-parse','--git-path',marker).strip()))
        if (root/path).exists():
            raise ValueError('Git 正在合併、重放或套用提交')
    return git(root,'rev-parse','HEAD').decode().strip()


def capture(task, cfg, mount):
    branch=cfg.get('delivery_branch','')
    if not branch or task['spec']['task_type'] not in ('code_change','unit_test','smoke_test'):
        return
    task['delivery_base']={'branch':branch,'path':str(mount or '')}
    try:
        if not mount:
            raise ValueError('未設定本機 Git 工作區')
        task['delivery_base']['head']=checked_head(mount,branch)
    except (OSError,ValueError,subprocess.SubprocessError) as error:
        task['delivery_base']['error']=str(error)


def verify_base(task, root):
    base=task['delivery_base']
    if root is None or str(root)!=base['path'] or checked_head(root,base['branch'])!=base['head']:
        raise ValueError('在建立驗收副本前交付分支已變更')


def revalidation_base(task, root, current):
    base=task['delivery_base']
    git(root,'merge-base','--is-ancestor',base['head'],current)
    for name in task['changes']:
        if git(root,'--literal-pathspecs','diff','--name-only',base['head'],current,'--',name):
            raise ValueError('新分支也修改了候選程式：'+name+'。需要重新規劃以免覆蓋。')
    return {**base,'head':current}


def apply(task, *, require_version=False):
    if task.get('status')!='ACCEPTED':
        raise ValueError('只有驗收通過的本機任務可以交付到 Git')
    base=task.get('delivery_base')
    if not base:
        return None
    if base.get('error'):
        raise ValueError(base['error']+'。請在乾淨工作區重新驗證後交付。')
    options=workspace11.options(task['topic'])
    root=workspace11.mounted(options)
    if root is None or str(root)!=base['path'] or options.get('delivery_branch')!=base['branch']:
        raise ValueError('交付的工作區或授權分支已變更')
    folder=research117.task_dir(studio.ROOT,task['id'])
    work=folder/'workspace'
    journal=folder/'delivery.json'
    receipt=research117.read_json(journal,{})
    revision=task.get('revision') or {}
    proof=task.get('validation') or {}
    commit=receipt.get('commit')
    current=checked_head(root,base['branch'])
    if require_version and revision:
        if (proof.get('revision')!=revision or not proof.get('valid') or
            revision.get('base_commit')!=base['head'] or revision.get('spec_sha256')!=research117.fingerprint(task['spec']) or
            not research117.candidate_matches(work,revision) or
            revision['candidate_files']!={name:hashlib.sha256(body.encode('utf-8')).hexdigest()
                                          for name,body in task['changes'].items()}):
            raise ValueError('候選程式、驗收規格或執行證據與通過的版本不符')
        if commit and receipt.get('revision')!=revision['sha256']:
            raise ValueError('交付收據與已驗收版本不符')
        for name,item in proof.get('artifacts',{}).items():
            artifact=research117.validated_path(work,name)
            if not artifact or research117.path_hash(artifact)!=item['sha256']:
                raise ValueError('驗收產物在交付前已變更：'+name)
    if commit and current==commit and (not require_version or revision):
        return commit
    if require_version and (not revision or current!=base['head']):
        raise RevalidationRequired(revalidation_base(task,root,current))
    if current!=base['head']:
        raise ValueError('分支在驗證期間已有新提交，請以目前版本重新驗證')
    with tempfile.TemporaryDirectory(prefix='duo-delivery-') as directory:
        if not commit:
            commit=build_commit(task,root,work,base['head'],directory)
            research117.atomic(journal,{'commit':commit,'revision':revision.get('sha256')})
        latest=checked_head(root,base['branch'])
        if latest!=base['head']:
            if require_version:
                raise RevalidationRequired(revalidation_base(task,root,latest))
            raise ValueError('交付前分支已變更')
        git(root,'-c','core.hooksPath='+directory,'merge','--ff-only','--no-autostash','--no-overwrite-ignore',commit)
    return commit


def build_commit(task, root, work, head, directory):
    env={**{k:v for k,v in os.environ.items() if not k.startswith('GIT_')},
         'GIT_INDEX_FILE':str(Path(directory)/'index')}
    git(root,'read-tree',head,env=env)
    for name,body in task['changes'].items():
        workspace11.valid_relative(name)
        if any(part.casefold() in ('.git','.gitmodules','.gitattributes') for part in name.split('/')):
            raise ValueError('Git 設定檔需要人工交付')
        if workspace11.kind(name)=='model' or name.startswith('out/'):
            raise ValueError('模型及實驗產出須保存在研究成果中')
        artifact=work/name
        if not artifact.is_file() or artifact.resolve()!=work.resolve()/name or artifact.is_symlink():
            raise ValueError('找不到已驗證的一般檔案：'+name)
        data=body.encode('utf-8')
        actual=research117.path_hash(artifact)
        expected=[hashlib.sha256(data).hexdigest()]
        if os.name=='nt':
            expected.append(hashlib.sha256(data.replace(b'\n',b'\r\n')).hexdigest())
        if actual not in expected:
            raise ValueError('驗證的檔案與原本提交的變更不同：'+name)
        record=git(root,'--literal-pathspecs','ls-tree',head,'--',name)
        mode=record.split(b' ',1)[0].decode() if record else '100644'
        if mode not in ('100644','100755'):
            raise ValueError('交付路徑須為一般檔案：'+name)
        oid=git(root,'hash-object','-w','--stdin',content=data,env=env).decode().strip()
        git(root,'update-index','--add','--cacheinfo',f'{mode},{oid},{name}',env=env)
    tree=git(root,'write-tree',env=env).decode().strip()
    return git(root,'commit-tree',tree,'-p',head,'-m',
               'Duo: verified task '+task['id'][:8],env=env).decode().strip()
