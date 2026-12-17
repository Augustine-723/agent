import json
import unittest

import agent9
import progress115


def branch():
    return {
        'arms': {
            'prefix_coverage': {'counts': {'branches': 60}, 'tested_seeds': [48310, 48317, 48331],
                                'replay_confirmed_rescues': []},
            'second_timing': {'counts': {'branches': 54}, 'tested_seeds': [48310, 48317, 48320, 48331, 48347],
                              'replay_confirmed_rescues': []},
        },
        'strict_rescue_seeds': [48312],
        'next': '對三個種子做更早與未介入的配對測試。',
    }


def job():
    return agent9.start(dict(topic='test', mode='agent', profile='standard', goal='提升無碰撞左轉成功率',
                             gm='gemini-test'))


def add(record, result, kind='research'):
    record['versions'].append(dict(changes={},hash='test',result=result))
    record['history'].append(dict(version=len(record['versions']),exit=result['exit'],kind=kind))


class ProgressEvidence(unittest.TestCase):
    def test_reads_legacy_partial_replay_json_without_inventing_success(self):
        tail = 'previous bytes truncated, '+json.dumps(branch(), ensure_ascii=False)[1:]
        result = dict(files={}, log=tail, exit=0)
        extracted = progress115.collect(result)
        self.assertIn('3 個種子、60 個分支，重播確認救援 0 例', extracted['finding'])
        self.assertIn('5 個種子、54 個分支，重播確認救援 0 例', extracted['finding'])
        self.assertIn('48312', extracted['finding'])
        self.assertEqual(extracted['rank'], 2)
        self.assertIn('未介入', extracted['next'])

    def test_missing_or_invalid_denominator_is_not_reported_as_zero(self):
        value = branch()
        value['arms']['prefix_coverage']['tested_seeds'] = None
        value['arms']['second_timing']['replay_confirmed_rescues'] = [123]
        self.assertIsNone(progress115.branch_result(value))
        self.assertIsNone(progress115.collect(dict(files={}, log=json.dumps(branch()), exit=1)))

    def test_latest_negative_result_is_kept_and_older_verified_pair_has_priority(self):
        record = job()
        pair = json.dumps({'left':{'pairs':16,'baseline_success':7,'reset_lstm_success':7}})
        add(record,dict(log='', files={'lstm-paired.json':pair}, exit=0),'LSTM 配對消融')
        for i in range(8):
            add(record,dict(log='',files={},exit=0))
        add(record, dict(log=json.dumps(branch(), ensure_ascii=False), files={}, exit=0))
        record.update(state='busy',phase='think')
        payload = agent9.view(record)
        self.assertEqual(payload['progress']['latest']['run'], 10)
        self.assertTrue(payload['progress']['reviewing'])
        self.assertIn('未介入',payload['progress']['next'])
        evidence = progress115.evidence_context(record)
        self.assertIn('第 10 次｜程式回報的重播診斷',evidence)
        self.assertIn('第 1 次｜同種子配對',evidence)
        self.assertLess(evidence.index('第 10 次'),evidence.index('第 1 次'))
        self.assertNotIn('第 9 次',evidence)
        self.assertIn(evidence,agent9.prompt(record))

    def test_generated_file_cannot_be_mistaken_for_independent_candidate_test(self):
        data={'left':{'pairs':9,'baseline_success':0,'candidate_success':9}}
        result=dict(log='',files={'candidate-paired.json':json.dumps(data)},exit=0)
        self.assertIsNone(progress115.collect(result))
        self.assertEqual(progress115.collect(result,'候選配對診斷')['rank'],3)

    def test_keeps_model_plan_separate_from_previous_measured_result(self):
        record=job()
        add(record,dict(log=json.dumps(branch(),ensure_ascii=False),files={},exit=0))
        agent9.decide(record,json.dumps(dict(action='run',reason='進一步檢查',
                            changes={'run.py':'pass'},test='比較更早介入與未介入',
                            criterion='同種子重播，確認是否降低碰撞',
                            finding='目前未確認這兩組有救援案例'),ensure_ascii=False),'o')
        payload=agent9.view(record)['progress']
        self.assertEqual(payload['plan'],'比較更早介入與未介入')
        self.assertIn('同種子',payload['criterion'])
        self.assertIn('0 例',payload['latest']['finding'])
        self.assertIn('目前未確認',payload['review'])
