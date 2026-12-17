import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import studio
import duoctl


class DevRuntimeTest(unittest.TestCase):
    def setUp(self):
        self.tmp=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.production=self.tmp/'.duo-research'
        self.production.mkdir()
        (self.production/'sentinel').write_text('unchanged')
        self.enterContext(patch.object(Path,'home',return_value=self.tmp))
        self.enterContext(patch.object(studio,'ROOT',self.production))
        self.enterContext(patch.dict(os.environ,{'DUO_MEMORY_ROOT':''}))

    def test_state_and_port_guards(self):
        path=self.tmp/'dev'
        for root,port in [(None,18748),(path,None),(path,18747),(self.production,18748),
                          (self.production/'child',18748),(self.tmp,18748)]:
            with self.subTest(root=root,port=port), self.assertRaises(ValueError):
                studio.configure_development(root,port)
        occupied=self.tmp/'occupied'
        occupied.mkdir()
        (occupied/'data').touch()
        with self.assertRaises(ValueError):
            studio.configure_development(occupied,18748)
        self.assertEqual(studio.ROOT,self.production)
        self.assertEqual(studio.configure_development(path,18748),18748)
        studio.init()
        self.assertTrue((path/'studio.sqlite').exists())
        self.assertEqual(studio.configure_development(path,18748),18748)
        self.assertEqual(list(self.production.iterdir()),[self.production/'sentinel'])

    def test_shared_memory_refused_and_cli_routes(self):
        path=self.tmp/'dev'
        with patch.dict(os.environ,{'DUO_MEMORY_ROOT':'/some/vault'}),self.assertRaises(ValueError):
            studio.configure_development(path,18748)
        self.assertFalse(path.exists())
        with patch.object(duoctl,'request',return_value={'ok':True}) as request:
            duoctl.run(['--dev-state',str(path),'--port','18748','workspace-set','test',str(self.tmp/'work')])
        request.assert_called_once_with('/workspace11',{'action':'configure','topic':'test',
                    'settings':{'path':str(self.tmp/'work')}},'http://127.0.0.1:18748')
        self.assertEqual(studio.ROOT,path)


if __name__=='__main__':
    unittest.main()
