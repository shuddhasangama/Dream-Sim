"""forms 10: the app's strength meter uses EXACTLY the server's password rules. Fails if the
two copies drift (password_policy.py is the authority)."""
import re
import unittest
from pathlib import Path

import password_policy

JS = (Path(__file__).resolve().parent / 'mobile' / 'src' / 'ui' / 'passwordRules.js').read_text(encoding='utf-8')


class PasswordRuleParityTests(unittest.TestCase):
    def test_lengths_common_list_and_words_match(self):
        self.assertEqual(int(re.search(r'MIN = (\d+)', JS).group(1)), password_policy.MIN_LENGTH)
        self.assertEqual(int(re.search(r'MAX = (\d+)', JS).group(1)), password_policy.MAX_LENGTH)
        common = set(re.search(r"COMMON = new Set\('([^']+)'", JS).group(1).split(' '))
        self.assertEqual(common, set(password_policy.COMMON))
        words = set(re.findall(r"'([a-z]+)'", re.search(r'COMMON_WORDS = new Set\(\[([^\]]+)\]', JS).group(1)))
        self.assertEqual(words, set(password_policy.COMMON_WORDS))


if __name__ == '__main__':
    unittest.main()
