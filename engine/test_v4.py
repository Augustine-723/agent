import os,sys,json,io,unittest,zipfile,threading,http.client,tempfile,base64
from unittest.mock import patch
import Duo,research,stream
class Research(unittest.TestCase):
    def test_bootstrap(self):
        x={'text':'seed,baseline,candidate\n1,10,8\n2,13,11\n3,7,5'}
        self.assertIn('[2, 2]',research.experiment(x))
        self.assertIn('[-2, -2]',research.experiment(dict(x,direction='max')))
    def test_archive(self):
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:
            for name in ['app.py','../bad.py','.env','token.json','node_modules/app.js','notes.md']:z.writestr(name,name)
        text=research.archive(b.getvalue())
        self.assertIn('app.py',text);self.assertIn('notes.md',text)
        for name in ['bad.py','token.json','.env','app.js']:self.assertNotIn(name,text)
    def test_repo(self):
        with patch('lab.read',side_effect=[json.dumps({'sha':'a'*40}),json.dumps({'tree':[{'type':'blob','path':'demo.py'}]}),'print(1)']) as f:
            result=research.repo({'query':'https://github.com/org/proj','ref':'feat/nchu-traffic-control'})
            self.assertIn('%2F',f.call_args_list[0].args[0]);self.assertIn('a'*40,f.call_args_list[2].args[0]);self.assertIn('print(1)',result)
    def test_stream(self):
        for p in ('o','g','c'):
            lines=[{'type':'item.completed','item':{'type':'reasoning','text':'hidden'}},{'type':'item.completed','item':{'type':'agent_message','text':'answer'}}] if p=='o' else [{'event':'step_update','step_update':{'step_type':'tool','text_delta':'hidden'}},{'event':'step_update','step_update':{'step_type':'agent_response','text_delta':'answer'}},{'event':'result','result':{'response':'answer','status':'SUCCESS'}}]
            out=[]
            cmd=[sys.executable,'-c','import sys;sys.stdin.read();print('+repr('\n'.join(map(json.dumps,lines)))+')']
            self.assertEqual('answer',stream.run(cmd,b'input',os.getcwd(),os.environ,p,out.append))
            self.assertEqual(out,[{'preview' if p=='o' else 'delta':'answer'}])
    def test_http(self):
        with Duo.ThreadingHTTPServer(('127.0.0.1',0),Duo.Handler) as server:
            Duo.host='127.0.0.1:'+str(server.server_port)
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                conn=http.client.HTTPConnection(Duo.host)
                def request(origin):
                    conn.request('POST','/stream',json.dumps(dict(p='o',prompt='abc',model='')),{'Content-Type':'application/json','Origin':origin})
                    return conn.getresponse()
                self.assertEqual(request('https://example.org').status,403)
                def fake(p,m,q,emit):emit({'delta':'測試'});return '測試回答'
                with patch('accounts.invoke',side_effect=fake):
                    self.assertEqual([json.loads(s) for s in request('http://'+Duo.host).read().splitlines()],[{'delta':'測試'},{'answer':'測試回答'}])
            finally:server.shutdown()
if __name__=='__main__':unittest.main()
