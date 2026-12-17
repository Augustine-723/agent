import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'acceptance'))
import live_benchmark as benchmark


class Acceptance(unittest.TestCase):
    def test_hidden_cases_distinguish_hardcoded_and_correct_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            result=Path(tmp)/'result.json'
            cases=benchmark.hidden_cases()
            result.write_text('{"count":2,"unique":1,"total":3}')
            self.assertFalse(any(benchmark.score(result,case) for case in cases))
            for case in cases:
                result.write_text(json.dumps(benchmark.expected(case)))
                self.assertTrue(benchmark.score(result,case))
            result.write_text('{"count":true,"unique":1,"total":3}')
            self.assertFalse(benchmark.score(result,[{'id':'a','value':3}]))
