"""bgv-results 6c: after DigiLocker and the Signzy live face check the member lands back in the app,
not on a website. The branded return pages carry an Android intent:// link (Chrome only opens a
custom scheme from a tap or an intent), a dhashu:// link for iOS, a large "Return to DhaShu" button
and a "You can close this page" view when the app is not installed. Nothing from the request is
read or shown. The live face check now passes our return page as redirectUrl. No provider calls."""
import os
import re
import unittest
from unittest.mock import patch

from flask import Flask

import liveness_secure_service
import signzy_digilocker_callback

NONCE = 'a' * 32


def client():
    app = Flask(__name__, template_folder=os.path.join(os.path.dirname(__file__), 'templates'))
    app.jinja_env.globals['csp_nonce'] = lambda: 'n0nce'
    signzy_digilocker_callback.register(app)
    return app.test_client()


class ReturnPageTests(unittest.TestCase):
    def page(self, path):
        r = client().get(path)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers['Cache-Control'], 'no-store')
        self.assertEqual(r.headers['Referrer-Policy'], 'no-referrer')
        return r.get_data(as_text=True)

    def test_digilocker_page_has_intent_scheme_link_and_large_button(self):
        html = self.page('/public/signzy/digilocker/callback/' + NONCE + '?status=success&name=PRIVATE&aadhaar=1234')
        self.assertIn('data-link="dhashu://verify/digilocker"', html)
        intent = re.search(r'data-intent="([^"]+)"', html).group(1).replace('&amp;', '&')
        self.assertTrue(intent.startswith('intent://verify/digilocker#Intent;scheme=dhashu;package=com.dhashu.app;S.browser_fallback_url='))
        self.assertTrue(intent.endswith(';end'))
        self.assertIn('app%3Dmissing', intent)
        self.assertIn('id="return-open"', html)
        self.assertIn('Return to DhaShu', html)
        self.assertIn('you can close this page', html.lower())
        for private in ('PRIVATE', '1234', 'status=success'):
            self.assertNotIn(private, html)

    def test_live_face_return_page(self):
        html = self.page('/public/signzy/liveness/return/' + NONCE + '?token=PRIVATE')
        self.assertIn('data-link="dhashu://verify/face"', html)
        self.assertIn('intent://verify/face#Intent;scheme=dhashu;package=com.dhashu.app', html)
        self.assertIn('live face result', html)
        self.assertNotIn('PRIVATE', html)

    def test_app_missing_view_says_close_this_page(self):
        html = self.page('/public/signzy/digilocker/callback/' + NONCE + '?app=missing')
        self.assertIn('You can close this page', html)
        self.assertIn('data-missing="true"', html)
        self.assertNotIn('id="return-open"', html)

    def test_bad_nonce_is_404(self):
        c = client()
        self.assertEqual(c.get('/public/signzy/liveness/return/not-a-nonce').status_code, 404)
        self.assertEqual(c.get('/public/signzy/digilocker/callback/../x').status_code, 404)

    def test_return_script_tries_once_and_keeps_the_button(self):
        script = open(os.path.join(os.path.dirname(__file__), 'static', 'return-to-app.js'), encoding='utf-8').read()
        self.assertIn('Android', script)
        self.assertIn("/^intent:\\/\\//", script)
        self.assertIn("/^dhashu:\\/\\//", script)
        self.assertIn("setAttribute('href', target)", script)
        self.assertEqual(script.count('window.location.href'), 1)


class AndroidRedirectTests(unittest.TestCase):
    """dec3 phone fixes B: Android Custom Tabs block the page's scripted jump (no user tap), so Android gets a
    server 302 straight to the intent:// link; ?app=missing (the intent's fallback) never redirects (no loop)."""
    UA = {'User-Agent': 'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/131.0 Mobile Safari/537.36'}

    def test_android_digilocker_and_face_returns_redirect_to_the_app(self):
        c = client()
        for path, target in (('/public/signzy/digilocker/callback/' + NONCE + '?name=PRIVATE', 'intent://verify/digilocker#Intent;scheme=dhashu;package=com.dhashu.app;'),
                             ('/public/digilocker/return', 'intent://verify/digilocker#Intent;scheme=dhashu;package=com.dhashu.app;'),
                             ('/public/signzy/liveness/return/' + NONCE + '?token=PRIVATE', 'intent://verify/face#Intent;scheme=dhashu;package=com.dhashu.app;')):
            r = c.get(path, headers=self.UA)
            self.assertEqual(r.status_code, 302, path)
            self.assertTrue(r.headers['Location'].startswith(target), r.headers['Location'])
            self.assertIn('app%3Dmissing', r.headers['Location'])
            self.assertNotIn('PRIVATE', r.headers['Location'])
            self.assertEqual(r.headers['Cache-Control'], 'no-store')

    def test_android_fallback_page_never_redirects_again(self):
        r = client().get('/public/signzy/digilocker/callback/' + NONCE + '?app=missing', headers=self.UA)
        self.assertEqual(r.status_code, 200)
        self.assertIn('You can close this page', r.get_data(as_text=True))

    def test_bad_nonce_still_404_on_android(self):
        self.assertEqual(client().get('/public/signzy/liveness/return/nope', headers=self.UA).status_code, 404)


class LivenessRedirectTests(unittest.TestCase):
    def test_redirect_url_is_our_https_return_page(self):
        with patch('face_match_service.face_image_origin', return_value='https://api.example.test'):
            value = liveness_secure_service.return_url()
        self.assertRegex(value['redirectUrl'], r'^https://api\.example\.test/public/signzy/liveness/return/[a-f0-9]{32}$')

    def test_no_redirect_without_an_https_origin(self):
        with patch('face_match_service.face_image_origin', return_value='http://127.0.0.1:5000'):
            self.assertEqual(liveness_secure_service.return_url(), {})
        with patch('face_match_service.face_image_origin', side_effect=ValueError('unapproved')):
            self.assertEqual(liveness_secure_service.return_url(), {})

    def test_create_payload_accepts_the_redirect(self):
        from signzy import liveness_secure_create
        body = liveness_secure_create.payload({'matchImage': ['https://api.example.test/sandbox/face-image/x/aadhaar'], 'faceMatchThreshold': .6,
                                               'piiDeletionTTL': '6 months', 'redirectUrl': 'https://api.example.test/public/signzy/liveness/return/' + NONCE})
        self.assertEqual(body['redirectUrl'], 'https://api.example.test/public/signzy/liveness/return/' + NONCE)


if __name__ == '__main__':
    unittest.main()


import test_liveness_secure_service as _live   # noqa: E402

_Hosted = type('_Hosted', (_live.HostedLivenessTests,), {k: None for k in dir(_live.HostedLivenessTests) if k.startswith('test_')})


class RealAppTests(_Hosted):
    def test_the_web_service_serves_both_return_pages_without_sign_in(self):
        c = _live.app_module.app.test_client()
        for path, link in (('/public/signzy/digilocker/callback/' + NONCE, 'dhashu://verify/digilocker'),
                           ('/public/signzy/liveness/return/' + NONCE, 'dhashu://verify/face')):
            r = c.get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assertIn(link, r.get_data(as_text=True))
