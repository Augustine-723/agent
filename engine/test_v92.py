import io,json,subprocess,sys,tempfile,unittest,pathlib,zipfile
import agent9,runner9,zip91

class MultiZip(unittest.TestCase):
    def setUp(self):
        self.files={}
        for folder in ['a','a (2)','b']:
            buf=io.BytesIO()
            with zipfile.ZipFile(buf,'w') as z:
                z.writestr('source/README.md',folder)
                z.writestr('source/run.py',"from pathlib import Path\nPath('out/result.txt').write_text(Path('README.md').read_text())")
            body=buf.getvalue()
            pack=zip91.receive(io.BytesIO(body),len(body),True)
            self.files.update({folder+'/'+name:value for name,value in pack['files'].items()})
        self.task=dict(files=self.files,goal='test',mode='local',profile='standard')
    def test_entry(self):
        r=agent9.start(dict(self.task,entry='a (2)/run.py'))
        with tempfile.TemporaryDirectory() as td:
            boot=runner9.BOOT.replace("'/tmp/work'",repr(str(pathlib.Path(td)/'work')))
            out=subprocess.run([sys.executable,'-IB','-c',boot],input=json.dumps([r['files'],{},r['entry']]),text=True,capture_output=True,timeout=10,check=True)
            self.assertEqual(json.loads(out.stdout)['files']['result.txt'],'a (2)')
    def test_no_wrong_entry(self):
        for key in ['','a/README.md','../run.py','other/run.py']:
            with self.assertRaises(ValueError):agent9.start(dict(self.task,entry=key))
    def test_unique(self):
        del self.files['a/run.py'],self.files['b/run.py']
        self.assertEqual(agent9.start(self.task)['entry'],'a (2)/run.py')
    def test_file_count(self):
        agent9.validate({str(i)+'/README.md':'x' for i in range(300)})
        with self.assertRaises(ValueError):agent9.validate({str(i)+'/README.md':'x' for i in range(301)})
