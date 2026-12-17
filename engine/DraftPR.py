"""User-run only. Open a draft PR from an already reviewed individual commit."""
import subprocess,sys,re,tempfile,pathlib,uuid
def git(*args):
    return subprocess.check_output(['git',*args],text=True).strip()
def main():
    if len(sys.argv)!=4:sys.exit('python DraftPR.py LOCAL_REPO BASE_BRANCH REVIEWED_COMMIT_SHA')
    path=pathlib.Path(sys.argv[1]).resolve(strict=True)
    base,sha=sys.argv[2:]
    if not re.fullmatch('[0-9a-fA-F]{40}',sha) or not re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9._/-]*',base):sys.exit('Invalid branch or SHA')
    def g(*args):return git('-C',str(path),*args)
    g('check-ref-format','--branch',base)
    remote=g('remote','get-url','--push','origin')
    m=re.fullmatch(r'(?:https://github.com/|git@github.com:)([\w.-]+/[\w.-]+)',remote)
    if not m:sys.exit('Expected github.com origin')
    repo=m[1].removesuffix('.git')
    parent=g('rev-parse',sha+'^')
    if g('rev-list','--parents','-n','1',sha).split()!=[sha.lower(),parent]:sys.exit('Single-parent commit required')
    ref=g('ls-remote','--heads',remote,'refs/heads/'+base).split()
    if not ref or ref[0]!=parent:sys.exit('Commit must directly follow the current remote base')
    branch='duo/review-'+uuid.uuid4().hex[:10]
    print(repo,base,branch,sha)
    print(g('show','--no-ext-diff','--no-textconv','--stat','--patch',sha))
    if input('Review the diff above. Type CREATE DRAFT to push this commit and open a draft PR: ')!='CREATE DRAFT':return
    print(g('push',remote,sha+':refs/heads/'+branch))
    subprocess.run(['gh','pr','create','--draft','--repo',repo,'--head',branch,'--base',base,'--title','Review '+sha[:12],'--body','Review commit '+sha+'. Verify tests before merging.'],cwd=path,check=True)
if __name__=='__main__':main()
