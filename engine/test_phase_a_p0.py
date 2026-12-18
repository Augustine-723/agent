import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import execution11
import herdr14
import orca14
import research117
import studio
import workspace11


class PhaseAP0Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.orig_root = studio.ROOT
        studio.ROOT = self.root / 'state'
        studio.ROOT.mkdir(parents=True, exist_ok=True)
        studio.init()

    def tearDown(self):
        studio.ROOT = self.orig_root
        self.tmp.cleanup()

    # --- P0-1: Orca error transparency & safe retry ---
    def test_orca_launch_parses_runtime_unavailable_json(self):
        ws_dir = self.root / 'orca_ws'
        ws_dir.mkdir()
        req_dir = self.root / 'req'
        req_dir.mkdir()
        err_payload = json.dumps({
            'id': 'local',
            'ok': False,
            'error': {
                'code': 'runtime_unavailable',
                'message': 'Orca is not running: the process that last served this profile has exited.',
                'data': {'requestSent': False},
            },
        }).encode('utf-8')

        def fake_run(args, cwd=None, env=None, stdout=None, stderr=None, timeout=None, check=False):
            stdout.write(err_payload)
            return subprocess.CompletedProcess(args, 1)

        with patch.object(orca14, 'configuration', return_value=('/usr/bin/orca-ide', str(ws_dir))), \
             patch('orca14.subprocess.run', side_effect=fake_run):
            receipt = orca14.launch(req_dir, 'duo-m-test', ['python', 'x.py'], str(ws_dir))

        self.assertEqual(receipt['exit'], 1)
        self.assertEqual(receipt['code'], 'runtime_unavailable')
        self.assertIs(receipt['request_sent'], False)
        self.assertIn('runtime_unavailable', receipt['detail'])
        self.assertIn('Orca is not running', receipt['detail'])

    def test_herdr14_releases_claim_and_blocks_immediately_when_unsent(self):
        ws_dir = self.root / 'orca_ws'
        ws_dir.mkdir()
        pending = {
            'id': 'a' * 32,
            'terminal': 'duo-m-' + 'a' * 24,
            'stage': 'plan',
            'provider': 'g',
            'model': 'gemini-4-hydrogen-low',
            'effort': None,
            'created': time.time(),
            'transport': 'orca',
            'workspace': str(ws_dir),
        }
        folder = herdr14.model_folder(self.root, pending)
        folder.mkdir(parents=True)
        unsent_receipt = {
            'exit': 1,
            'code': 'runtime_unavailable',
            'request_sent': False,
            'detail': 'Orca 啟動失敗（runtime_unavailable）：Orca is not running',
        }
        with patch.object(orca14, 'configuration', return_value=('/usr/bin/orca-ide', str(ws_dir))), \
             patch.object(orca14, 'launch', return_value=unsent_receipt):
            herdr14.start_once(folder, pending['terminal'], ['python', 'x.py'],
                               transport='orca', workspace=str(ws_dir))

        # Request was confirmed unsent, so launch.claim is released for safe retry
        self.assertFalse((folder / 'launch.claim').exists())
        self.assertTrue((folder / 'launch.json').exists())

        # result() raises Blocked immediately without waiting 360s
        with self.assertRaises(execution11.Blocked) as ctx:
            herdr14.result(self.root, pending)
        self.assertEqual(ctx.exception.code, 'orca-unavailable')
        self.assertIn('runtime_unavailable', str(ctx.exception))

    def test_herdr14_keeps_claim_when_orca_outcome_is_unknown(self):
        ws_dir = self.root / 'orca_ws'
        ws_dir.mkdir()
        folder = self.root / 'herdr14' / ('b' * 32)
        folder.mkdir(parents=True)
        unknown_receipt = {'exit': 1, 'detail': 'Orca launch 未確認；不自動重試'}
        with patch.object(orca14, 'configuration', return_value=('/usr/bin/orca-ide', str(ws_dir))), \
             patch.object(orca14, 'launch', return_value=unknown_receipt):
            herdr14.start_once(folder, 'duo-m-test', ['python', 'x.py'],
                               transport='orca', workspace=str(ws_dir))
        self.assertTrue((folder / 'launch.claim').exists())

    # --- P0-2: Task-scoped environment detection ---
    def test_identify_scoped_stdlib_ignores_unrelated_tensorflow(self):
        proj = self.root / 'duo_repo'
        (proj / 'engine').mkdir(parents=True)
        inv = proj / 'phase0_inventory.py'
        inv.write_text('import json\nfrom pathlib import Path\nprint(json.dumps({"ok": True}))\n', encoding='utf-8')
        tf_file = proj / 'engine' / 'intersection11.py'
        tf_file.write_text('import tensorflow as tf\nimport highway_env\n', encoding='utf-8')
        entries = {
            'phase0_inventory.py': inv,
            'engine/intersection11.py': tf_file,
        }
        # Unscoped scan detects intersection/tensorflow as before
        full = execution11.identify(entries, {})
        self.assertEqual(full['family'], 'intersection')

        # Scoped scan for stdlib task stays pure python
        scoped = execution11.identify(entries, {}, scope={'phase0_inventory.py'})
        self.assertEqual(scoped['family'], 'python')
        self.assertEqual(scoped['modules'], [])

    def test_identify_scoped_traces_transitive_local_imports(self):
        proj = self.root / 'tf_repo'
        proj.mkdir()
        entry = proj / 'run_eval.py'
        entry.write_text('import helper\nhelper.check()\n', encoding='utf-8')
        helper = proj / 'helper.py'
        helper.write_text('import tensorflow as tf\ndef check(): pass\n', encoding='utf-8')
        entries = {'run_eval.py': entry, 'helper.py': helper}
        scoped = execution11.identify(entries, {}, scope={'run_eval.py'})
        self.assertEqual(scoped['family'], 'tensorflow')
        self.assertIn('tensorflow', scoped['modules'])

    # --- P0-3: Directory prerequisites & actionable TaskSpec errors ---
    def test_directory_prerequisites_expand_to_indexed_files(self):
        work = self.root / 'proj_dir'
        (work / 'engine').mkdir(parents=True)
        (work / 'tests').mkdir(parents=True)
        (work / 'README.md').write_text('# Duo\n', encoding='utf-8')
        (work / 'engine' / 'Duo.py').write_text('print("ok")\n', encoding='utf-8')
        (work / 'tests' / 'test_ok.py').write_text('assert True\n', encoding='utf-8')

        topic = 'dir-prereq-test'
        workspace11.configure(topic, {'path': str(work)})
        owner = {'id': 'job1', 'topic': topic, 'profile': 'auto'}
        spec = {
            'prerequisites': ['README.md', 'engine', 'tests/'],
            'commands': [['python', 'phase0.py']],
            'acceptance_criteria': {'protect': []},
            'artifact_inputs': {},
        }
        ident = research117.input_identity(owner, spec, changes={'phase0.py': 'print(1)\n'})
        self.assertIn('README.md', ident)
        self.assertIn('engine/Duo.py', ident)
        self.assertIn('tests/test_ok.py', ident)

        # Missing / empty directory still blocks
        bad_spec = {**spec, 'prerequisites': ['nonexistent_dir']}
        with self.assertRaises(execution11.Blocked) as ctx:
            research117.input_identity(owner, bad_spec, changes={'phase0.py': 'print(1)\n'})
        self.assertEqual(ctx.exception.code, 'prerequisites')

    def test_actionable_taskspec_error_messages(self):
        with self.assertRaises(ValueError) as ctx:
            research117.command(['python', '-c', 'print(1)'])
        self.assertIn('指令須執行工作區內的 Python 檔案', str(ctx.exception))
        self.assertIn('python -c', str(ctx.exception))

        owner = {'topic': 't1'}
        reqs = {'req-1': {'id': 'req-1'}}
        payload = {
            'task_type': 'analysis',
            'execution_backend': 'docker',
            'workspace': 'topic',
            'requirement_id': 'req-1',
            'hypothesis': 'check repo',
            'commands': [['python', 'run.py']],
            'expected_artifacts': [],
            'acceptance_criteria': {},
        }
        with self.assertRaises(ValueError) as ctx:
            research117.make_spec(owner, payload, reqs, research117.config(studio.ROOT))
        self.assertIn('每項任務需定義可檢查的預期產出', str(ctx.exception))
        self.assertIn('expected_artifacts', str(ctx.exception))


if __name__ == '__main__':
    unittest.main()
