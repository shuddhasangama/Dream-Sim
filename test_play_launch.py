"""Play launch readiness (3 Dec): the public account-deletion page and the facts the privacy policy and
the Play "Data safety" form rely on. No provider is called."""
import os
import re
import unittest
from pathlib import Path
from unittest import mock

import account_deletion
import brand

ROOT = Path(__file__).resolve().parent


def page(env=None):
    import app as app_module
    with mock.patch.dict(os.environ, env or {}):
        r = app_module.app.test_client().get('/delete-account')
    return r, r.get_data(as_text=True)


class DeletionPageTests(unittest.TestCase):
    def client_get(self, path):
        import app as app_module
        return app_module.app.test_client().get(path).status_code

    def test_served_publicly_with_the_key_facts(self):
        r, text = page()
        self.assertEqual(r.status_code, 200)
        self.assertIn('text/html', r.headers['Content-Type'])
        flat = re.sub(r'\s+', ' ', text)
        for words in ('Settings', 'Delete account', 'Cancel deletion', f'{account_deletion.grace_days()} days',
                      'sign in again', 'Payment records', 'hashed', f'{account_deletion.deleted_retention_days()} days',
                      '(2 years)', f'{account_deletion.retention_days()} days', '/account/delete', 'By email',
                      'Razorpay', 'Signzy', '6 months', 'Delete my account'):
            self.assertIn(words, flat, words)
        self.assertEqual(account_deletion.grace_days(), 30)
        self.assertIn(f'mailto:{brand.SUPPORT_EMAIL}', text)

    def test_numbers_follow_the_settings(self):
        env = {'DHASHU_DELETE_GRACE_DAYS': '14', 'DHASHU_DELETED_RETENTION_DAYS': '365', 'DHASHU_SECURITY_RETENTION_DAYS': '90'}
        _, text = page(env)
        flat = re.sub(r'\s+', ' ', text)
        self.assertIn('For 14 days', flat)
        self.assertIn('for 365 days', flat)
        self.assertNotIn('(2 years)', flat)          # only said when it is really 2 years
        self.assertIn('at most 90 days', flat)

    def test_brand_look_without_inline_style_or_script(self):
        _, text = page()
        # dec3 phone fixes O: the one shared public stylesheet (pay.css and delete-account.css folded into it).
        self.assertIn('href="/static/public.css"', text)
        self.assertIn('class="public-page delete-info-page"', text)
        self.assertNotRegex(text, r'(?i)<style|<script|\sstyle=|\son[a-z]+=')
        css = (ROOT / 'static' / 'public.css').read_text(encoding='utf-8')
        for token in ('#FCFBF9', '#25211F', "'Newsreader'", "'DM Sans'"):
            self.assertIn(token, css)
        # Owner theme (3 Dec): pill buttons, white cards, eyebrow, clay note, numbered step cards.
        for cls in ('site-eyebrow', 'site-card', 'site-note', 'site-step-tile', 'class="site-button"', 'site-button site-button-secondary'):
            self.assertIn(cls, text)
        for token in ('border-radius:999px', '#25211F', '#3A332F', '#E8DED6', '#F7F3EC', '#9E4F35', '#7d3d29', '#F3DFD5',
                      'text-underline-offset:3px', 'outline:2px solid var(--brand-terracotta)', 'outline-offset:3px', 'min-height:44px',
                      'prefers-reduced-motion'):
            self.assertIn(token, css)
        self.assertNotRegex(css, r'(?i)@import|https?:')                   # nothing from another site
        self.assertIn('@media (prefers-reduced-motion:reduce){.public-page *{transition:none!important;animation:none!important}', css)
        self.assertEqual(self.client_get('/static/public.css'), 200)

    def test_no_outside_requests_and_no_personal_data(self):
        _, text = page()
        import public_pages
        own = public_pages.origin()   # dec3 phone fixes O: the page names the app's own web address (AUTH_PUBLIC_ORIGIN)
        for attr, value in re.findall(r'\s(src|href|action|srcset)="([^"]*)"', text):
            same_host = value.startswith(('/', '#', 'mailto:')) or (attr == 'href' and own and value.startswith(own + '/'))
            self.assertTrue(same_host, f'{attr}={value}')   # same host, in-page or email
        self.assertNotIn('http://', text)
        self.assertEqual(set(re.findall(r'[\w.+-]+@[\w-]+\.[\w.]+', text)), {brand.SUPPORT_EMAIL})
        visible = re.sub(r'<[^>]*>', ' ', text)                     # the words a reader sees (not SVG coordinates)
        self.assertNotRegex(visible, r'\+?\d[\d\s-]{9,}\d')       # no phone numbers

    def test_app_config_points_at_this_page(self):
        import member_support
        with mock.patch.dict(os.environ, {'AUTH_PUBLIC_ORIGIN': 'https://api.example.org'}):
            self.assertEqual(member_support.app_config()['delete_account_url'], 'https://api.example.org/delete-account')
        with mock.patch.dict(os.environ, {'AUTH_PUBLIC_ORIGIN': 'http://insecure.example.org'}):
            self.assertIsNone(member_support.app_config()['delete_account_url'])


class PrivacyFactsTests(unittest.TestCase):
    """The page and dev-reports/play-data-safety.md state these; fail here if the code changes."""

    def read(self, name):
        return (ROOT / name).read_text(encoding='utf-8')

    def test_signzy_liveness_pii_deletion_is_six_months(self):
        self.assertIn("'piiDeletionTTL': '6 months'", self.read('liveness_secure_service.py'))

    def test_stored_selfie_expires_after_30_days(self):
        source = self.read('avatar_service.py')
        self.assertIn("'expires_at':(datetime.now(timezone.utc)+timedelta(days=30))", source)

    def test_payment_records_are_kept_and_retention_defaults(self):
        self.assertEqual(account_deletion.KEEP_FOR_LAW, {'BillingPurchase', 'BillingEntitlement', 'Payment', 'DateCharge'})
        with mock.patch.dict(os.environ, {}, clear=False):
            for name in ('DHASHU_DELETE_GRACE_DAYS', 'DHASHU_DELETED_RETENTION_DAYS', 'DHASHU_SECURITY_RETENTION_DAYS'):
                os.environ.pop(name, None)
            self.assertEqual((account_deletion.grace_days(), account_deletion.deleted_retention_days(), account_deletion.retention_days()),
                             (30, 730, 180))

    def test_android_app_declares_no_location_or_advertising_id(self):
        manifest = (ROOT / 'mobile' / 'android' / 'app' / 'src' / 'main' / 'AndroidManifest.xml').read_text(encoding='utf-8')
        for permission in ('AD_ID', 'ACCESS_FINE_LOCATION', 'ACCESS_COARSE_LOCATION', 'ACCESS_BACKGROUND_LOCATION'):
            self.assertNotIn(permission, manifest)
        package = (ROOT / 'mobile' / 'package.json').read_text(encoding='utf-8')
        self.assertNotRegex(package, r'(?i)admob|ads-|facebook|analytics|appsflyer|adjust|branch|geolocation')


if __name__ == '__main__':
    unittest.main()
