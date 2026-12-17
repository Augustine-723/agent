import contextlib
import io
import json
import pathlib
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import agent9
import evidence12
import routing
import studio
import takeover12
import workspace11 as ws


class IntersectionTakeoverTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=pathlib.Path(temp.name)
        root=patch.object(studio,'ROOT',self.root/'db')
        root.start()
        self.addCleanup(root.stop)
        studio.init()
        agent9.init()
        takeover12.init()

    def test_idempotent_enrollment_and_blocked_missing_real_path(self):
        missing=self.root/'not-present'
        item=takeover12.enroll(missing,self.root/'missing-python')
        second=takeover12.enroll(self.root/'other',self.root/'other-python')
        self.assertEqual(item,second)
        self.assertEqual(ws.options(item['topic'])['path'],str(missing))
        self.assertTrue(agent9.tick(item['job']))
        result=agent9.api({'action':'get','id':item['job']})
        self.assertEqual(result['state'],'blocked')
        self.assertEqual(result['calls'],0)
        self.assertFalse(result['outcome']['runs'])
        retry=takeover12.enroll(retry=True)
        self.assertEqual(retry['job'],item['job'])
        self.assertEqual(agent9.api({'action':'get','id':item['job']})['state'],'queued')

    def test_adopt_old_topic_preserves_job(self):
        old=agent9.api(dict(action='new',topic='previous',profile='standard',mode='stats',
                            goal='old results',files={'history.csv':'seed,result\n1,1\n'}))
        new=takeover12.enroll(self.root/'project',self.root/'python')
        takeover12.adopt_topic('previous')
        ids={r['id'] for r in agent9.api({'action':'list','topic':new['topic']})}
        self.assertIn(old['id'],ids)
        self.assertIn(new['job'],ids)
        self.assertEqual(len(ids),2)

    def test_archive_read_keeps_versions_separate_and_ignores_traversal(self):
        parts={}
        for version,label in [('a','old'),('b','new')]:
            path=self.root/(version+'.zip')
            with ZipFile(path,'w') as archive:
                archive.writestr('final_CC/RESULTS.md',label)
                archive.writestr('../problem.md','escape')
            parts[path.name]=path
        self.assertEqual(evidence12.versioned_text(parts,'a.zip!final_CC/RESULTS.md',100),'old')
        self.assertEqual(evidence12.versioned_text(parts,'b.zip!final_CC/RESULTS.md',100),'new')
        self.assertEqual(evidence12.catalog(parts)['archives']['a.zip'],['final_CC/RESULTS.md'])
        with self.assertRaises(ValueError):
            evidence12.versioned_text(parts,'a.zip!../problem.md',100)

    def test_paired_data_requires_identical_routes_and_seeds(self):
        standard={7:('o0->o1','collision'),8:('o0->o3','success')}
        self.assertIsNone(evidence12.compare(standard,{7:('o0->o1','success')}))
        self.assertIsNone(evidence12.compare(standard,{7:('o1->o2','success'),8:standard[8]}))
        result=evidence12.compare(standard,{7:('o0->o1','success'),8:standard[8]})
        self.assertEqual(result['overall']['rescued'],1)
        self.assertEqual(result['left']['episodes'],1)

    def test_routing_skips_unavailable_providers(self):
        with patch('usage.snapshot',return_value={
            'o':{'rows':[{'limitId':'codex','left':100}]},'g':{'rows':[{'bucket':'gemini-5h','left':12}]}
        }):
            picked,_=routing.choose({'third':False,'disabled':['o']},'o',{})
            self.assertEqual(picked,'g')
            picked,_=routing.choose({'third':False,'disabled':['o','g']},'o',{})
            self.assertIsNone(picked)

    def test_reviewer_cannot_repeat_and_checkpoint_keeps_main_provider(self):
        item=takeover12.enroll(self.root/'project',self.root/'python')
        with studio.db() as c:r=agent9.get(c,item['job'])
        request=json.dumps({'action':'review','category':'conflicting_evidence','reason':'歷史資料出現矛盾'})
        agent9.decide(r,request,'g')
        self.assertEqual(r['review12Pending']['primary'],'g')
        with self.assertRaises(ValueError):agent9.decide(r,request,'o')


class CourseReportTests(unittest.TestCase):
    def test_public_log_separates_non_collision_and_arrival(self):
        text='\n'.join(f'Episode {i}/30 | Reward= 1.0 | Steps=20 | Crashed={i<=9}' for i in range(1,31))
        text+='\nTest episodes : 30\nAverage reward: 35.755\nBest reward: 50.000\nWorst reward: 14.420\nAverage steps: 37.3\nCrash count: 9/30\n'
        summary,rows=takeover12.parse_public(text)
        self.assertEqual(summary['collision_free_rate'],.7)
        self.assertIsNone(summary['arrival_rate'])
        self.assertTrue(all(summary['matches_reported'].values()))
        self.assertEqual(rows[0]['seed'],1000)
        with self.assertRaises(ValueError):
            takeover12.parse_public(text.replace('Crash count: 9/30','Crash count: 8/30'))
