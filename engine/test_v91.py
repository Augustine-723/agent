import base64,io,tempfile,pathlib,zipfile,unittest
from unittest.mock import patch
import agent9,zip91,studio

class ZipTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=patch.object(studio,'ROOT',pathlib.Path(tmp.name))
        p.start()
        self.addCleanup(p.stop)
    def pack(self,files):
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:
            for name,data in files.items():z.writestr(name,data)
        return b.getvalue()
    def test_large(self):
        data=b'Z'*(9*1024**2)
        raw=self.pack({'project/run.py':'pass','project/models/net.keras':data,'project/x.npz':b'demo','project/a.csv':'x\n2'})
        self.assertIn('run.py',zip91.receive(io.BytesIO(raw),len(raw),False))
        pack=zip91.receive(io.BytesIO(raw),len(raw),True)
        self.assertEqual(pack['skipped'],0)
        r=agent9.start(dict(mode='local',goal='',profile='standard',**pack))
        out=zipfile.ZipFile(io.BytesIO(base64.b64decode(agent9.archive(r))))
        self.assertEqual(out.read('assets/models/net.keras'),data)
        self.assertEqual(out.read('assets/x.npz'),b'demo')
    def test_rejected(self):
        for n in (0,zip91.MAX+1,100):
            with self.assertRaises(ValueError):zip91.receive(io.BytesIO(),n,True)
    def test_filter(self):
        raw=self.pack({'main.py':'pass','../bad.py':'a','/file.npy':'a','.env':'a','secret.json':'a','node_modules/a.py':'bad'})
        self.assertEqual(zip91.receive(io.BytesIO(raw),len(raw),True)['skipped'],5)
    def test_collision(self):
        raw=self.pack({'test.py':'a','TEST.py':'b'})
        with self.assertRaises(ValueError):zip91.receive(io.BytesIO(raw),len(raw),True)
    def test_assets(self):
        with self.assertRaises(ValueError):zip91.validate_assets({'x.keras':'../x'})
