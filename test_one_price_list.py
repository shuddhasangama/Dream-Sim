"""prd-pricing: billing_catalog.py is the ONLY price list.

Fails when a second price table appears anywhere in the server or app code: a price-like
key ("amount", "amount_inr", "price", "fee") written next to a literal number, or a known
catalogue amount written as a literal outside billing_catalog.py. Tests, fixtures and the
preview mock (which mirrors the catalogue for screenshots) are not product code and are
skipped; everything else must read prices from billing_catalog."""
import re
import unittest
from pathlib import Path

import billing_catalog
import payments

ROOT = Path(__file__).resolve().parent
SKIP_DIRS = {'.venv', 'node_modules', 'dist', 'build', 'android', 'ios', 'migrations', 'dev-reports', 'Claude outputs',
             'e2e', 'e2e-backend', 'tests', 'playwright-report', 'test-results', '.git', 'tools'}
SKIP_FILES = {'billing_catalog.py', 'preview.js', 'generate_users.py'}
PRICE_KEY = re.compile(r'''["']?(?:amount|amount_inr|price|fee|fee_inr|price_inr)["']?\s*[:=]\s*(\d{3,7})\b''', re.I)
CATALOGUE_AMOUNTS = {str(v['amount']) for v in billing_catalog.PRODUCTS.values()} | {str(billing_catalog.LATE_CANCELLATION)}
# Non-price numbers that legitimately sit next to such a key (rupee amounts of restaurant
# deposits are provider data, not our prices) are listed here with the reason.
ALLOWED = {
    ('restaurant_service.py', '0'),
}


def product_files():
    for path in ROOT.rglob('*'):
        if path.suffix not in ('.py', '.js', '.html') or path.name.startswith('test_') or path.name in SKIP_FILES:
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
            continue
        yield path


class OnePriceListTests(unittest.TestCase):
    def test_no_second_price_table_in_product_code(self):
        found = []
        for path in product_files():
            text = path.read_text(encoding='utf-8', errors='ignore')
            for n, line in enumerate(text.splitlines(), 1):
                for m in PRICE_KEY.finditer(line):
                    if int(m.group(1)) >= 100 and (path.name, m.group(1)) not in ALLOWED:
                        found.append(f'{path.relative_to(ROOT)}:{n}: {line.strip()[:120]}')
                for amount in CATALOGUE_AMOUNTS:
                    if re.search(r'(?<![\d.])' + amount + r'(?![\d])', line) and 'billing_catalog' not in line:
                        found.append(f'{path.relative_to(ROOT)}:{n}: catalogue amount {amount} written as a literal')
        self.assertEqual(found, [], 'Prices belong only in billing_catalog.py:\n' + '\n'.join(found))

    def test_legacy_fee_labels_carry_no_amounts(self):
        for purpose, row in payments.FEES.items():
            self.assertNotIn('amount_inr', row, purpose)
            self.assertEqual(payments.fee(purpose)['amount_inr'] * 100,
                             billing_catalog.LATE_CANCELLATION if purpose == payments.CANCELLATION
                             else billing_catalog.amount(payments.PURPOSE_PRODUCT[purpose]))

    def test_no_forced_one_rupee_in_test_or_live(self):
        import os
        from unittest import mock
        for mode in ('test', 'live'):
            with mock.patch.dict(os.environ, {'DHASHU_BILLING_MODE': mode, 'DHASHU_PAYMENT_BYPASS': '0', 'DHASHU_BILLING_TESTERS': ''}):
                for product, item in billing_catalog.PRODUCTS.items():
                    self.assertEqual(billing_catalog.price('member', product)['amount'], item['amount'], (mode, product))

    def test_guru_entitlement_has_one_source_with_a_provider_field(self):
        self.assertEqual(billing_catalog.GURU_PROVIDERS, (billing_catalog.LEGACY_GATEWAY, 'google_play', 'app_store'))
        self.assertIn('legacy', billing_catalog.provider_name(billing_catalog.LEGACY_GATEWAY))


if __name__ == '__main__':
    unittest.main()
