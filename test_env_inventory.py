"""rel-docs: docs/ENVIRONMENT.md is generated from the code and must stay current; it never holds a value."""
import re
import unittest
from pathlib import Path

from tools import env_inventory


class EnvInventoryTests(unittest.TestCase):
    def test_document_is_current(self):
        self.assertEqual(env_inventory.main(['--check']), 0, 'run: python tools/env_inventory.py')

    def test_the_settings_people_set_are_listed_with_a_purpose(self):
        rows = env_inventory.collect()
        for name in ('DATABASE_URL', 'SECRET_KEY', 'AUTH_PUBLIC_ORIGIN', 'DHASHU_BILLING_MODE', 'RAZORPAY_KEY_SECRET',
                     'MSG91_AUTH_KEY', 'OPENAI_API_KEY', 'FIREBASE_SERVICE_ACCOUNT_JSON', 'SENTRY_DSN', 'ADMIN_PUBLIC_ORIGIN'):
            self.assertIn(name, rows, name)
            self.assertNotEqual(env_inventory.purpose(name), 'Read by the code; see the file named.', name)

    def test_no_value_is_ever_written(self):
        text = Path(env_inventory.DOC).read_text(encoding='utf-8')
        self.assertNotRegex(text, r'rzp_(test|live)_[A-Za-z0-9]{6,}|sk-[A-Za-z0-9]{10,}|postgres(ql)?://[^…\s]*@|-----BEGIN')
        for line in text.splitlines():
            if re.match(r'\| `[A-Z0-9_]*(KEY|SECRET|TOKEN|PASSWORD)[A-Z0-9_]*`', line):
                self.assertIn('(secret', line)


if __name__ == '__main__':
    unittest.main()
