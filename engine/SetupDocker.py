import subprocess,shutil,lab,sys
def check():
    if not shutil.which('docker'):raise RuntimeError('請先安裝並啟動 Docker Desktop，使用 Linux containers。')
    info=subprocess.check_output(['docker','info','--format','{{.OSType}}'],timeout=25).strip()
    if info!=b'linux':raise RuntimeError('Docker 必須切換至 Linux containers')
    uri=subprocess.check_output(['docker','context','inspect','--format','{{.Endpoints.docker.Host}}'],timeout=10).decode().strip()
    if not uri.startswith(('npipe:', 'unix:')):raise RuntimeError('請切回本機 Docker context。')
    image='python:3.12-slim'
    if subprocess.run(['docker','image','inspect',image],capture_output=True).returncode:
        print('首次下載官方 Python 容器映像…')
        subprocess.run(['docker','pull',image],check=True)
    for test,expected in [('assert square(3)==9',0),('assert square(3)==8',1)]:
        r=lab.run_python({'code':'def square(x): return x*x','tests':test})
        if r['exit']!=expected or (expected and 'AssertionError' not in r['output']):raise RuntimeError(str(r))
    print('PASS：Docker 正常，成功與失敗測試都符合預期。可啟動 Start.bat。')
if __name__=='__main__':
    try:check()
    except Exception as e:sys.exit('設定失敗，請先確認 Docker Desktop 已啟動。'+str(e))
