"""e2e-flow 6: the mobile error catalogue covers every error code the server can return,
and every entry is short, plain and has exactly one action.

Fails when a new ApiError code (or failure(..., code) / code= constant) is added to the
server without a member-facing entry in mobile/src/errorCatalogue.json."""
import json
import pathlib
import re
import unittest

from tools.error_codes import server_error_codes

ROOT = pathlib.Path(__file__).resolve().parent
CATALOGUE = json.loads((ROOT / 'mobile' / 'src' / 'errorCatalogue.json').read_text(encoding='utf-8'))
ACTIONS = {'retry', 'fix', 'refresh', 'signin', 'support', 'update', 'wait', 'back',
           'go:dashboard', 'go:reach', 'go:week', 'go:guru', 'go:verify', 'go:prefs', 'go:settings'}
CLIENT_CASES = {'network', 'timeout', 'offline', 'server_error', 'maintenance', 'unknown',
                'session_expired', 'session_revoked', 'update_required', 'rate_limited'}
FORBIDDEN = re.compile(r'\b(signzy|razorpay|openai|gpt|msg91|sql|postgres|exception|traceback|stack trace|null|undefined)\b|[a-z]+_[a-z]+', re.I)


class ErrorCatalogueTests(unittest.TestCase):
    def test_scanner_finds_the_known_raise_sites(self):
        codes = server_error_codes()
        self.assertGreater(len(codes), 150)
        for code in ('validation_error', 'rate_limited', 'date_preferences_required', 'account_locked',
                     'invite_invalid', 'change_window_closed', 'app_session_required', 'internal_error'):
            self.assertIn(code, codes)

    def test_every_server_error_code_has_a_catalogue_entry(self):
        missing = sorted(set(server_error_codes()) - set(CATALOGUE['codes']))
        self.assertEqual(missing, [], 'Add these codes to mobile/src/errorCatalogue.json: ' + ', '.join(missing))

    def test_client_side_cases_are_covered(self):
        self.assertLessEqual(CLIENT_CASES, set(CATALOGUE['codes']))

    def test_every_entry_is_short_plain_and_has_one_action(self):
        for code, entry in CATALOGUE['codes'].items():
            with self.subTest(code=code):
                self.assertTrue(entry['title'].strip())
                self.assertLessEqual(len(entry['message']), 140)
                self.assertIn(entry['action'], ACTIONS)
                self.assertIsNone(FORBIDDEN.search(entry['title'] + ' ' + entry['message']))
        self.assertEqual(CATALOGUE['support'], 'hello@dhashu.com')


if __name__ == '__main__':
    unittest.main()
