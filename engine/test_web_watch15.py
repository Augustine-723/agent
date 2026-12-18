import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import personal130
import scheduler15
import studio
import vision15
import web_watch15


class WebWatch15Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.orig_root = studio.ROOT
        studio.ROOT = self.root / 'state'
        studio.ROOT.mkdir(parents=True, exist_ok=True)
        studio.init()
        with studio.db() as c:
            personal130.init(c)
            scheduler15.init(c)
            web_watch15.init(c)

    def tearDown(self):
        studio.ROOT = self.orig_root
        self.tmp.cleanup()

    def test_filter_listing_rejects_installment_placeholder_and_unverified(self):
        rules = {
            'min_price': 300,
            'max_price': 2000,
            'allowed_servers': ['台灣', '台帳', '菲律賓', '菲帳'],
            'min_seller_reviews': 1,
            'require_initial_or_affidavit': True,
        }
        # $10 placeholder
        ok, _ = web_watch15.filter_listing({'price': 10, 'title': '紫金爪刀 自開價', 'server': '台灣',
                                            'seller_reviews': 5, 'has_initial': True}, rules)
        self.assertFalse(ok)
        # installment listing
        ok, _ = web_watch15.filter_listing({'price': 1200, 'title': '月繳1200 VCT爪刀', 'server': '台灣',
                                            'seller_reviews': 10, 'has_affidavit': True}, rules)
        self.assertFalse(ok)
        # 0 reviews
        ok, _ = web_watch15.filter_listing({'price': 1800, 'title': '紫金爪刀簡帳', 'server': '台灣',
                                            'seller_reviews': 0, 'has_initial': True}, rules)
        self.assertFalse(ok)
        # no initial and no affidavit
        ok, _ = web_watch15.filter_listing({'price': 1800, 'title': '紫金爪刀簡帳', 'server': '台灣',
                                            'seller_reviews': 10, 'has_initial': False, 'has_affidavit': False}, rules)
        self.assertFalse(ok)
        # valid listing
        ok, _ = web_watch15.filter_listing({'price': 1850, 'title': '台帳 爪刀簡帳', 'server': '台灣',
                                            'seller_reviews': 12, 'has_initial': True, 'has_affidavit': False}, rules)
        self.assertTrue(ok)

    def test_vision15_builds_codex_image_and_schema_argv(self):
        img = self.root / 'knife.png'
        img.write_bytes(b'\x89PNG\r\n\x1a\n' + b'0' * 1024)
        captured = {}

        def fake_run(args, input=None, cwd=None, capture_output=None, text=None, timeout=None, check=False):
            captured['args'] = args
            out_idx = args.index('-o') + 1
            Path(args[out_idx]).write_text(json.dumps({
                'matched': True,
                'targets': ['紫金爪刀'],
                'confidence': 'high',
                'summary': '確認為金白黑折疊紫金爪刀',
            }), encoding='utf-8')
            return subprocess.CompletedProcess(args, 0, '', '')

        with patch.object(vision15, 'codex_binary', return_value='/usr/bin/codex'), \
             patch('vision15.subprocess.run', side_effect=fake_run):
            res = vision15.inspect_images([img], '檢查是否為紫金爪刀', schema=web_watch15.VISION_MATCH_SCHEMA)

        self.assertTrue(res['matched'])
        self.assertIn('-i', captured['args'])
        self.assertIn(str(img.resolve()), captured['args'])
        self.assertIn('--output-schema', captured['args'])

    def test_run_watch_dedups_and_notifies_only_on_vision_match(self):
        img = self.root / 'shot.jpg'
        img.write_bytes(b'\xff\xd8\xff\xe0' + b'1' * 1024)
        listings = [
            {'id': '1001', 'price': 10, 'title': '自開價 紫金爪刀', 'server': '台灣',
             'seller_reviews': 0, 'has_initial': False, 'has_affidavit': False,
             'url': 'https://www.8591.com.tw/v3/mall/detail/1001', 'images': []},
            {'id': '1002', 'price': 1900, 'title': '台帳 簡帳 爪刀 如圖', 'server': '台灣',
             'seller_reviews': 15, 'has_initial': True, 'has_affidavit': True,
             'url': 'https://www.8591.com.tw/v3/mall/detail/1002', 'images': ['https://example.test/a.jpg']},
        ]
        cfg = {
            'min_price': 300, 'max_price': 2000,
            'require_initial_or_affidavit': True,
            'vision_prompt': '檢查是否含紫金爪刀、VCT 2025 爪刀或孤影叛客丁字拳刃',
        }
        vision_calls = []

        def fake_inspector(images, prompt, **kwargs):
            vision_calls.append(len(images))
            return {'matched': True, 'targets': ['紫金爪刀'], 'confidence': 'high', 'summary': '確認紫金爪刀'}

        with patch('web_watch15._download_images', return_value=[img]):
            r1 = web_watch15.run_watch('val-8591', cfg, fetcher=lambda c: listings, inspector=fake_inspector)
            self.assertTrue(r1['changed'])
            self.assertEqual(r1['notice_state'], 'done')
            self.assertEqual(len(vision_calls), 1)

            # Second run with same price -> skipped_seen, 0 vision calls, no duplicate alert
            r2 = web_watch15.run_watch('val-8591', cfg, fetcher=lambda c: listings, inspector=fake_inspector)
            self.assertFalse(r2['changed'])
            self.assertIsNone(r2['notice_state'])
            self.assertEqual(r2['detail']['skipped_seen'], 2)
            self.assertEqual(len(vision_calls), 1)

            # Price drops on 1002 -> re-checked!
            listings[1]['price'] = 1650
            r3 = web_watch15.run_watch('val-8591', cfg, fetcher=lambda c: listings, inspector=fake_inspector)
            self.assertTrue(r3['changed'])
            self.assertEqual(len(vision_calls), 2)

    def test_scheduler_runs_web_watch_and_enqueues_luna_notice(self):
        scheduler15.upsert('val-8591', 'web_watch', 'valorant', daily_at='21:00', config={'max_price': 2000})
        fake_outcome = {
            'status': 'ok', 'changed': True, 'fingerprint': 'abc',
            'summary': '命中 1 筆：$1800 紫金爪刀', 'detail': {'hits': [{'id': '1002'}]},
            'notice_state': 'done',
        }
        with patch('web_watch15.run_watch', return_value=fake_outcome):
            res = scheduler15.run_one('val-8591', slot='20261219T2100')
        self.assertEqual(res['status'], 'ok')
        self.assertIsNotNone(res['notice_id'])
        with studio.db() as c:
            outbox = c.execute('SELECT topic, state FROM duo_luna_outbox').fetchall()
        self.assertEqual(outbox, [('valorant', 'done')])


    def test_vision15_skips_codex_when_quota_exhausted_and_uses_gemini(self):
        img = self.root / 'knife.webp'
        img.write_bytes(b'RIFF' + b'0' * 1024)
        captured = {}

        def fake_run(args, input=None, cwd=None, capture_output=None, text=None, timeout=None, check=False):
            captured['args'] = args
            captured['input'] = input
            out = json.dumps({
                'matched': True,
                'targets': ['紫金爪刀'],
                'confidence': 'high',
                'summary': 'Gemini 辨識出紫金爪刀',
            })
            return subprocess.CompletedProcess(args, 0, out, '')

        with patch.object(vision15, '_codex_quota_exhausted', return_value=True),              patch('vision15.shutil.which', side_effect=lambda name: f'/usr/bin/{name}'),              patch('vision15.subprocess.run', side_effect=fake_run):
            res = vision15.inspect_images([img], '檢查是否為紫金爪刀', schema=web_watch15.VISION_MATCH_SCHEMA)

        self.assertTrue(res['matched'])
        self.assertEqual(captured['args'][0], '/usr/bin/agy')
        self.assertIn('--json-schema', captured['args'])
        self.assertIn('img_0.webp', captured['input'])

    def test_vision15_falls_back_to_gemini_on_codex_quota_error(self):
        img = self.root / 'knife2.png'
        img.write_bytes(b'\x89PNG\r\n\x1a\n' + b'0' * 1024)
        calls = []

        def fake_run(args, input=None, cwd=None, capture_output=None, text=None, timeout=None, check=False):
            calls.append(args[0])
            if args[0].endswith('codex'):
                return subprocess.CompletedProcess(args, 1, '', 'Error: usage limit reached (429)')
            return subprocess.CompletedProcess(args, 0, '{"matched": false, "targets": [], "confidence": "high", "summary": "無指定武器"}', '')

        with patch.object(vision15, '_codex_quota_exhausted', return_value=False),              patch('vision15.shutil.which', side_effect=lambda name: f'/usr/bin/{name}'),              patch('vision15.subprocess.run', side_effect=fake_run):
            res = vision15.inspect_images([img], '檢查武器', schema=web_watch15.VISION_MATCH_SCHEMA)

        self.assertFalse(res['matched'])
        self.assertEqual(calls, ['/usr/bin/codex', '/usr/bin/agy'])


    def test_web_watch_uses_persistent_profile_config(self):
        src = Path(__file__).resolve().parent / 'web_watch15.py'
        text = src.read_text(encoding='utf-8')
        self.assertIn('launch_persistent_context', text)
        self.assertIn('chrome-profile', text)
        self.assertIn('DUO_BROWSER_PROFILE', text)


if __name__ == '__main__':
    unittest.main()
