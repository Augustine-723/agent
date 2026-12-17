import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import Duo
import agent9
import project116
import routing
import studio
import takeover12


def official_limits(codex, gemini, reset_at, codex_window='5 h'):
    return {
        'o': {'rows': [{'limitId':'codex','window':codex_window,'left':codex,'reset':reset_at}]},
        'g': {'rows': [{'bucket':'gemini-5h','window':'5h','left':gemini,'reset':reset_at}]},
    }


class QuotaPause(unittest.TestCase):
    def setUp(self):
        folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(studio,'ROOT',folder))
        Duo.initialize_runtime()
        self.reset=time.time()*1000+60_000

    def test_switches_before_pausing_and_does_not_guess_missing_quota(self):
        with patch('usage.snapshot',return_value=official_limits(0,35,self.reset)):
            self.assertEqual(routing.choose({},'o',{}),('g',''))
        with patch('usage.snapshot',return_value=official_limits(0,None,self.reset)):
            provider,memo=routing.choose({},'o',{})
            self.assertIsNone(provider)
            self.assertIsInstance(memo,str)
        with patch('usage.snapshot',return_value=official_limits(0,35,self.reset,'weekly')):
            provider,memo=routing.choose({'disabled':['g']},'o',{})
            self.assertIsNone(provider)
            self.assertIsInstance(memo,str)
        with patch('usage.snapshot',return_value=official_limits(0,35,self.reset)):
            provider,memo=routing.choose({'disabled':['g']},'o',{})
            self.assertIsNone(provider)
            self.assertIsInstance(memo,routing.FiveHourPause)

    def test_worker_requires_explicit_resume_even_after_reset_and_keeps_evidence(self):
        job=agent9.api(dict(action='new',mode='agent',goal='驗證研究',profile='standard',gm='gemini-test'))
        with studio.db() as c:
            record=agent9.get(c,job['id'])
            record['conclusion']={'summary':'原版已保存'}
            record['report']='原版已保存'
            agent9.save(c,record)
        with patch('usage.snapshot',return_value=official_limits(0,0,self.reset)),patch('accounts.invoke') as invoke:
            self.assertTrue(agent9.tick(job['id']))
            held=agent9.api(dict(action='get',id=job['id']))
            self.assertEqual(held['state'],'paused')
            self.assertEqual(held['report'],'原版已保存')
            self.assertEqual(held['quotaPause']['resets']['o'],int(self.reset))
            invoke.assert_not_called()
            agent9.api(dict(action='continue',id=job['id']))
            agent9.tick(job['id'])
            self.assertEqual(agent9.api(dict(action='get',id=job['id']))['state'],'paused')
            invoke.assert_not_called()
        with patch('usage.snapshot',return_value=official_limits(70,70,self.reset)),patch(
                'accounts.invoke',return_value='{"action":"finish","reason":"完成"}') as invoke:
            self.assertFalse(agent9.tick(job['id']))
            invoke.assert_not_called()
            agent9.api(dict(action='continue',id=job['id']))
            self.assertTrue(agent9.tick(job['id']))
            invoke.assert_called_once()

    def test_opening_the_existing_preset_does_not_unpause_quota(self):
        preset=takeover12.enroll()
        with studio.db() as c:
            record=agent9.get(c,preset['job'])
            record.update(state='paused',phase='think',quotaPause={'resets':{'o':int(self.reset)}})
            agent9.save(c,record)
        takeover12.enroll(retry=True)
        state=agent9.api(dict(action='get',id=preset['job']))
        self.assertEqual(state['state'],'paused')
        self.assertIsNotNone(state['quotaPause'])


class ProjectAcceptance(unittest.TestCase):
    def setUp(self):
        folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(studio,'ROOT',folder))
        Duo.initialize_runtime()
        self.topic='project-testing'
        self.goal='提升無碰撞左轉成功率'
        agent9.api(dict(action='acceptance-add',topic=self.topic,title=self.goal))

    def snapshot(self, topic=None):
        result=agent9.api(dict(action='list',topic=topic or self.topic,project=True))
        return result['project']

    def job(self):
        record=agent9.api(dict(action='new',topic=self.topic,mode='agent',goal='工作條目',
                               profile='standard',gm='gemini-test'))
        with studio.db() as c:
            raw=agent9.get(c,record['id'])
            raw.update(phase='run')
            raw['files']['run.py']='pass'
            # Model this as an older task with 31 completed invocations.
            raw['versions']=[{'changes':{},'hash':'old-run','result':{'exit':0,'log':'舊紀錄','files':{}}}
                             for _ in range(31)]
            raw['history']=[{'version':i,'exit':0} for i in range(1,32)]
            agent9.save(c,raw)
        return record['id']

    def force_four_rounds(self, key):
        def run(record):
            record['versions'].append(dict(changes={},hash='diagnostic',result=dict(exit=0,files={},log='僅工作紀錄')))
            record['history'].append(dict(version=len(record['versions']),exit=0))
        with patch('agent9.execute',side_effect=run),patch('accounts.invoke') as invoke:
            for streak in range(1,5):
                self.assertTrue(agent9.tick(key))
                self.assertEqual(self.snapshot()['noUpdateRounds'],streak)
            invoke.assert_not_called()
        task=agent9.api(dict(action='get',id=key))
        self.assertEqual(task['outcome']['runs'],35)
        self.assertEqual(task['phase'],'project-review')
        self.assertEqual(task['state'],'queued')

    def test_four_flat_rounds_trigger_discussion_and_new_plan_runs_through_normal_worker(self):
        key=self.job()
        self.force_four_rounds(key)
        plan=dict(action='continue',reason='能分辨衝突車造成的碰撞',target=self.goal,
                  plan='以未使用種子配對，先針對遮擋車流改成固定間距',
                  verify='使用相同種子，比較無碰撞左轉成功率是否上升')
        calls=['可能是遮擋，先核對反例。','建議增加等間距空白對照，避免不公平。',json.dumps(plan,ensure_ascii=False),
               '{"action":"run","changes":{"run.py":"pass\\nprint(17)"},"reason":"執行新的配對檢測"}']
        with patch('usage.snapshot',return_value=official_limits(80,70,0)),patch(
                'accounts.invoke',side_effect=calls) as invoke:
            for _ in range(4):
                self.assertTrue(agent9.tick(key))
            self.assertEqual([entry.args[0] for entry in invoke.call_args_list],['g','o','g','g'])
            self.assertIn('先針對遮擋車流',invoke.call_args_list[-1].args[2])
        self.assertEqual(self.snapshot()['noUpdateRounds'],0)
        task=agent9.api(dict(action='get',id=key))
        self.assertEqual(task['phase'],'run')
        self.assertEqual(task['projectReview']['decision'],'continue')
        self.assertEqual(self.snapshot()['completed'],0)

    def test_without_credible_next_step_saves_and_pauses(self):
        key=self.job()
        self.force_four_rounds(key)
        with patch('usage.snapshot',return_value=official_limits(70,70,0)),patch(
                'accounts.invoke',side_effect=['資料互相矛盾。','獨立資料仍缺。','{"action":"pause","reason":"缺少可用基準"}']):
            for _ in range(3):
                self.assertTrue(agent9.tick(key))
        task=agent9.api(dict(action='get',id=key))
        self.assertEqual(task['state'],'paused')
        self.assertEqual(task['projectPause']['consecutive'],4)
        self.assertIn('缺少可用基準',task['note'])
        self.assertFalse(agent9.tick(key))

    def test_manual_acceptance_aggregates_by_topic_not_task(self):
        expected=self.snapshot()
        self.assertEqual(expected['completed'],0)
        requirement=expected['items'][0]['id']
        with studio.db() as c:
            project116.set_rounds(c,self.topic,3)
        self.job()
        agent9.api(dict(action='acceptance-mark',topic=self.topic,requirement=requirement,evidence='獨立測試 CSV'))
        self.assertEqual(self.snapshot()['completed'],1)
        self.assertEqual(self.snapshot()['noUpdateRounds'],0)
        self.assertEqual(self.snapshot('another-topic')['total'],0)

    def test_development_pass_does_not_mark_final_requirement_complete(self):
        result=project116.summarize([dict(intersection=True,baseline=dict(episodes=30,crashes=9),
            diagnosis=dict(pairs=16,baseline_success=7,reset_lstm_success=7),
            improvement=dict(pairs=16,baseline_success=7,candidate_success=10))])
        self.assertEqual(result['completed'],3)
        self.assertEqual(result['total'],4)
        self.assertIn('獨立種子',result['items'][-1]['detail'])
        self.assertFalse(result['items'][-1]['done'])
