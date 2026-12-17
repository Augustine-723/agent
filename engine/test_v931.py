import unittest
from unittest.mock import patch
import test_v82,studio
class Roles(unittest.TestCase):
    def test_custom(self):
        x={'roleo':'方法甲','roleg':'審查乙','rolec':'統計丙','omitGPT':True}
        self.assertIn('方法甲',studio.duties931(x,'g'))
        self.assertIn('審查乙',studio.duties931(x,'g'))
        self.assertEqual('統計丙',studio.duties931(x,'c'))
        x['omitGPT']=False
        self.assertEqual('審查乙',studio.duties931(x,'g'))
    def test_paused(self):
        m=test_v82.Manual()
        m.setUp()
        self.addCleanup(m.doCleanups)
        m.setoff()
        m.x.update(third=False,roleo='設計甲',roleg='審查乙')
        m.job()
        with patch('routing.choose',return_value=('g','')),patch('accounts.invoke',return_value='ok') as ask:
            for _ in range(3):studio.tick()
            self.assertEqual(ask.call_count,3)
            for call in ask.call_args_list:
                self.assertEqual(call.args[0],'g')
                self.assertIn('設計甲',call.args[2])
                self.assertIn('審查乙',call.args[2])
            self.assertIn('自我審查',ask.call_args_list[1].args[2])
