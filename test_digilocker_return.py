"""dec3 (P0): after DigiLocker the member returns to the APP, not the dhashu.com website.

Root cause: signzy/digilocker_create_url.py sent successRedirectUrl / failureRedirectUrl =
https://dhashu.com/ (the marketing site), so Signzy's "Thank you" page forwarded the browser there.
They are now our own return page (the callback URL's GET page), which opens the installed app.
The logo is our dark-on-white file on the API host (the old one was white on Signzy's white page).
Signzy is mocked; nothing leaves the machine."""
import json
import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from signzy.digilocker_create_url import payload
import digilocker_signup as service
from test_digilocker_signup import DigiLockerSignupTests

_Base = type('_Base', (DigiLockerSignupTests,), {k: None for k in dir(DigiLockerSignupTests) if k.startswith('test_')})
CALLBACK = 'https://api.example.org/public/signzy/digilocker/callback'


class PayloadTests(unittest.TestCase):
    def base(self, **extra):
        return {'callbackUrl': CALLBACK + '/' + 'a' * 32, 'internalId': 'dhashu_' + 'b' * 32, 'serviceName': 'DhaShu', **extra}

    def test_both_redirects_are_our_return_page(self):
        out = payload(self.base(returnUrl=CALLBACK + '/' + 'c' * 32, logoUrl='https://api.example.org/static/dhashu-logo-on-white.png'))
        self.assertEqual(out['successRedirectUrl'], CALLBACK + '/' + 'c' * 32)
        self.assertEqual(out['failureRedirectUrl'], CALLBACK + '/' + 'c' * 32)
        self.assertEqual(out['logo'], 'https://api.example.org/static/dhashu-logo-on-white.png')
        self.assertNotIn('https://dhashu.com/', json.dumps(out))

    def test_without_a_return_url_the_callback_page_is_used(self):
        out = payload(self.base())
        self.assertEqual(out['successRedirectUrl'], out['callbackUrl'])
        self.assertEqual(out['failureRedirectUrl'], out['callbackUrl'])

    def test_the_member_is_back_quickly(self):
        out = payload(self.base())
        self.assertLessEqual(int(out['successRedirectTime']), 2)
        self.assertLessEqual(int(out['failureRedirectTime']), 2)

    def test_redirect_must_be_https(self):
        with self.assertRaises(ValueError):
            payload(self.base(returnUrl='dhashu://verify/digilocker'))
        with self.assertRaises(ValueError):
            payload(self.base(logoUrl='http://example.org/logo.png'))
        with self.assertRaises(ValueError):
            payload(self.base(unknown='x'))

    def test_the_logo_file_exists_and_is_dark_on_white(self):
        from PIL import Image
        image = Image.open(Path('static/dhashu-logo-on-white.png')).convert('RGB')
        self.assertEqual(image.getpixel((2, 2)), (255, 255, 255))              # solid white background
        darkest = min(sum(image.getpixel((x, y))) for x in range(0, image.width, 4) for y in range(0, image.height, 4))
        self.assertLess(darkest, 200)                                            # dark ink present (readable)


class RequestLinkTests(_Base):
    def test_the_provider_receives_our_return_page_and_logo(self):
        call = self.provider({'result': {'requestId': 'request_12345678', 'url': 'https://api.digitallocker.gov.in/public/oauth2/1/authorize?state=request_12345678'}})
        service.create(self.conn, 'u1', self.body)
        sent = json.loads(call.call_args.args[0].data)
        pattern = re.escape(os.environ['SIGNZY_DIGILOCKER_CALLBACK_BASE']) + r'/[a-f0-9]{32}$'
        self.assertRegex(sent['successRedirectUrl'], pattern)
        self.assertEqual(sent['failureRedirectUrl'], sent['successRedirectUrl'])
        self.assertEqual(sent['callbackUrl'], sent['successRedirectUrl'])
        self.assertEqual(sent['logo'], 'https://example.com/static/dhashu-logo-on-white.png')
        self.assertNotIn('https://dhashu.com/', json.dumps(sent))

    def test_logo_override(self):
        with patch.dict(os.environ, {'SIGNZY_DIGILOCKER_LOGO_URL': 'https://cdn.example.org/logo.png'}):
            self.assertEqual(service.logo_url(), 'https://cdn.example.org/logo.png')


class ReturnPageLayoutTests(unittest.TestCase):
    def setUp(self):
        from test_app_return import client
        self.client = client()

    def test_done_moment_is_branded_and_readable(self):
        html = self.client.get('/public/signzy/digilocker/callback/' + 'a' * 32).get_data(as_text=True)
        self.assertIn('app-return-tick', html)
        self.assertIn('DigiLocker step finished', html)
        self.assertIn('Return to DhaShu', html)
        css = Path('static/public.css').read_text(encoding='utf-8')   # dec3 phone fixes O: pay.css folded into the shared public.css
        self.assertIn('.app-return h1{color:var(--brand-charcoal)}', css)
        self.assertRegex(css, r'prefers-reduced-motion:reduce\)\{\.pay-card\{animation:none\}\.app-return-check\{animation:none')

    def test_web_fallback_offers_open_the_app(self):
        html = self.client.get('/public/signzy/digilocker/callback/' + 'a' * 32 + '?app=missing').get_data(as_text=True)
        self.assertIn('id="return-open-app"', html)
        self.assertIn('href="dhashu://verify/digilocker"', html)
        self.assertIn('Open DhaShu app', html)


class ReturnUrlConfigTests(_Base):
    """dec3 (P0, owner follow-up): the return page is configuration (SIGNZY_DIGILOCKER_RETURN_URL), never the
    website; the logo default is our own file on the API host, never https://dhashu.com/media/dhashu-logo.png."""
    def test_the_return_url_variable_is_sent_to_signzy(self):
        with patch.dict(os.environ, {'SIGNZY_DIGILOCKER_RETURN_URL': 'https://api.example.org/public/digilocker/return'}):
            call = self.provider({'result': {'requestId': 'request_12345678', 'url': 'https://api.digitallocker.gov.in/public/oauth2/1/authorize?state=request_12345678'}})
            service.create(self.conn, 'u1', self.body)
        sent = json.loads(call.call_args.args[0].data)
        self.assertEqual(sent['successRedirectUrl'], 'https://api.example.org/public/digilocker/return')
        self.assertEqual(sent['failureRedirectUrl'], 'https://api.example.org/public/digilocker/return')
        self.assertRegex(sent['callbackUrl'], re.escape(os.environ['SIGNZY_DIGILOCKER_CALLBACK_BASE']) + r'/[a-f0-9]{32}$')
        self.assertNotIn('dhashu.com', json.dumps(sent))

    def test_the_return_url_must_be_https(self):
        for bad in ('http://api.example.org/public/digilocker/return', 'dhashu://verify/digilocker', 'https://<api host>/x', 'https://user:pw@api.example.org/x'):
            with patch.dict(os.environ, {'SIGNZY_DIGILOCKER_RETURN_URL': bad}):
                with self.assertRaises(ValueError, msg=bad):
                    service.return_url()

    def test_unset_falls_back_to_the_callback_page(self):
        with patch.dict(os.environ, {'SIGNZY_DIGILOCKER_RETURN_URL': ''}):
            self.assertRegex(service.return_url(), re.escape(os.environ['SIGNZY_DIGILOCKER_CALLBACK_BASE']) + r'/[a-f0-9]{32}$')

    def test_logo_override_is_validated(self):
        with patch.dict(os.environ, {'SIGNZY_DIGILOCKER_LOGO_URL': 'http://cdn.example.org/logo.png'}):
            with self.assertRaises(ValueError):
                service.logo_url()


class LogoDefaultTests(unittest.TestCase):
    def test_without_logo_url_the_payload_uses_our_logo_on_the_api_host(self):
        out = payload({'callbackUrl': CALLBACK + '/' + 'a' * 32, 'internalId': 'dhashu_' + 'b' * 32, 'serviceName': 'DhaShu'})
        self.assertEqual(out['logo'], 'https://api.example.org/static/dhashu-logo-on-white.png')
        self.assertNotIn('dhashu.com', json.dumps(out))

    def test_no_website_urls_remain_in_the_payload_code(self):
        source = Path('signzy/digilocker_create_url.py').read_text(encoding='utf-8')
        self.assertNotIn("'https://dhashu.com", source)


class FixedReturnPageTests(unittest.TestCase):
    def setUp(self):
        from test_app_return import client
        self.client = client()

    def test_the_return_page_opens_the_app_on_the_verification_step(self):
        r = self.client.get('/public/digilocker/return')
        self.assertEqual(r.status_code, 200)
        html = r.get_data(as_text=True)
        self.assertIn('dhashu://verify/digilocker', html)
        self.assertIn('intent://verify/digilocker#Intent;scheme=dhashu;package=com.dhashu.app', html)
        self.assertEqual(r.headers['Cache-Control'], 'no-store')
        self.assertEqual(r.headers['Referrer-Policy'], 'no-referrer')

    def test_its_web_fallback_offers_open_the_app(self):
        html = self.client.get('/public/digilocker/return?app=missing').get_data(as_text=True)
        self.assertIn('Open DhaShu app', html)
        self.assertIn('href="dhashu://verify/digilocker"', html)

    def test_the_logo_is_served(self):
        r = self.client.get('/static/dhashu-logo-on-white.png')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, 'image/png')
