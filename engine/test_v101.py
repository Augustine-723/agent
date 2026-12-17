import unittest
from unittest.mock import patch

import usage


class CodexAccountQuota(unittest.TestCase):
    def test_preserve_zero_credit_balance_and_reported_plan(self):
        payload = {
            'rateLimits': {
                'planType': 'plus',
                'credits': {'hasCredits': False, 'unlimited': False, 'balance': '0'},
                'primary': {'usedPercent': 9, 'windowDurationMins': 300},
            }
        }
        view = usage.codex_usage(payload)
        self.assertEqual(view['plan'], 'plus')
        self.assertEqual(view['credits'], {'balance': '0'})
        self.assertEqual(view['rows'][0]['left'], 91)

    def test_missing_balance_is_not_zero_or_reset_credits(self):
        payload = {
            'rateLimits': {
                'planType': 'unknown',
                'credits': {'hasCredits': False, 'balance': None},
                'secondary': {'usedPercent': 99, 'windowDurationMins': 10080},
            },
            'rateLimitResetCredits': {'remaining': 1}
        }
        view = usage.codex_usage(payload)
        self.assertNotIn('credits', view)
        self.assertNotIn('plan', view)
        self.assertEqual(view['rows'][0]['left'], 1)

    def test_account_metadata_in_default_bucket(self):
        payload = {
            'rateLimits': {},
            'rateLimitsByLimitId': {
                'codex': {'planType': 'pro', 'credits': {'unlimited': True, 'balance': None}},
                'codex_other': {'credits': {'balance': '999'}},
            },
        }
        view = usage.codex_usage(payload)
        self.assertEqual(view['plan'], 'pro')
        self.assertEqual(view['credits'], {'unlimited': True})

    def test_usage_queries_codex_once(self):
        live = {'rows': [], 'credits': {'balance': '3.25'}}
        with patch('accounts.resolve', return_value=('test', [], {})), patch('usage.rpc', return_value=live) as rpc:
            self.assertEqual(usage.fetch('o'), live)
        self.assertEqual(rpc.call_count, 1)
