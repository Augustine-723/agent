import pathlib,subprocess,sys,lab,tempfile
name=sys.argv[1] if len(sys.argv)>1 else input('Profile (sumo / torch): ').strip()
if name not in ('sumo','torch'):sys.exit('Unsupported profile')
lab.local_docker()
with tempfile.TemporaryDirectory() as folder:
    pathlib.Path(folder,'Dockerfile').write_bytes(pathlib.Path(__file__).with_name('Dockerfile.'+name).read_bytes())
    subprocess.run(['docker','build','--pull','-t','duo-'+name+':6',folder],check=True)
code='import subprocess,traci,sumolib\nsubprocess.run(["sumo","--version"],check=True)' if name=='sumo' else 'import torch\nassert torch.tensor([2,3]).sum().item()==5'
r=lab.run_python({'code':code,'tests':'print("DUO_PROFILE_OK")','profile':name})
print(r['output'])
if r['exit'] or 'DUO_PROFILE_OK' not in r['output']:sys.exit('CHECK FAILED')
