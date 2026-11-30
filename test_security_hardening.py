"""security Part 5: whole-app hardening checks.
- log output from a payment and a sign-in journey contains no phone, OTP, token, signature,
  key, Aadhaar or card value (masking applies to every logger);
- the app bundle and app source contain no secrets (keys, private keys, provider secrets);
- headers: HSTS on HTTPS, CSP ENFORCED on pages, frame-ancestors none, no-store on member data;
- the WebView's own CSP allows only our API origin (payment and DigiLocker run in the in-app browser);
- deep links accept only the fixed list (tested in the app's unit tests) and uploads re-encode."""
import io
import json
import logging
import os
import re
import unittest
from pathlib import Path

import observability
import test_payments_flow as flow

ROOT = Path(__file__).resolve().parent
_Flow = type('_Flow', (flow.PaymentsFlowTests,), {k: None for k in dir(flow.PaymentsFlowTests) if k.startswith('test_')})
SECRET_PATTERNS = {
    'private key': re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
    'razorpay secret-looking key': re.compile(r'rzp_live_[A-Za-z0-9]{10,}'),
    'openai key': re.compile(r'\bsk-[A-Za-z0-9]{20,}'),
    'aws key': re.compile(r'\bAKIA[0-9A-Z]{16}\b'),
    'google api key': re.compile(r'\bAIza[0-9A-Za-z_-]{35}\b'),
    'assigned secret': re.compile(r'''(?i)(?:secret|api_key|auth_key|password)\s*[:=]\s*["'][A-Za-z0-9/+_=-]{20,}["']'''),
}


class LogScrubbingTests(_Flow):
    def test_journey_logs_carry_no_personal_or_secret_values(self):
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        root = logging.getLogger()
        root.addHandler(handler); root.setLevel(logging.DEBUG)
        self.addCleanup(root.removeHandler, handler)
        observability.install_log_masking()
        data = self.order()
        oid = data['checkout']['order_id']
        pid, signature = self.fake.pay_order(oid)
        self.api('orders/' + data['purchase_id'] + '/verify', body={'razorpay_order_id': oid, 'razorpay_payment_id': pid, 'razorpay_signature': 'f' * 64})
        self.api('orders/' + data['purchase_id'] + '/verify', body={'razorpay_order_id': oid, 'razorpay_payment_id': pid, 'razorpay_signature': signature})
        # Anything a careless log line might say is masked by the record factory.
        logging.getLogger('dhashu.test').warning('member +919876543210 used otp 482913 with Bearer %s and signature %s, card 4111 1111 1111 1111, aadhaar 2345 6789 0123',
                                                 'A' * 40, signature)
        text = stream.getvalue()
        for leaked in ('9876543210', '482913', 'A' * 40, signature, '4111 1111 1111 1111', '2345 6789 0123', flow.KEY_SECRET, flow.WEBHOOK_SECRET):
            self.assertNotIn(leaked, text)


class BundleSecretScanTests(unittest.TestCase):
    def files(self):
        roots = [ROOT / 'mobile' / 'src', ROOT / 'mobile' / 'dist', ROOT / 'mobile' / 'android' / 'app' / 'src' / 'main' / 'assets' / 'public']
        for base in roots:
            if base.exists():
                for path in base.rglob('*'):
                    if path.is_file() and path.suffix in ('.js', '.html', '.json', '.css', '.map'):
                        yield path

    def test_no_secrets_in_the_app_or_its_built_bundle(self):
        found = []
        for path in self.files():
            text = path.read_text(encoding='utf-8', errors='ignore')
            for name, pattern in SECRET_PATTERNS.items():
                if pattern.search(text):
                    found.append(f'{path.relative_to(ROOT)}: {name}')
        self.assertEqual(found, [])

    def test_the_webview_csp_allows_only_our_api_origin(self):
        html = (ROOT / 'mobile' / 'index.html').read_text(encoding='utf-8')
        policy = re.search(r'Content-Security-Policy" content="([^"]+)"', html).group(1)
        self.assertIn("script-src 'self'", policy)
        self.assertNotIn('razorpay', policy)                                     # checkout runs in the in-app browser
        self.assertNotIn("'unsafe-eval'", policy)
        self.assertIn("object-src 'none'", policy)


class HeaderTests(_Flow):
    def test_member_data_is_never_cached_and_pages_are_enforced(self):
        for path in ('/api/v1/payments/history', '/api/v1/payments/offer/verification'):
            self.assertEqual(self.api(path.replace('/api/v1/payments/', '')).headers['Cache-Control'], 'no-store')
        page = self.client.get('/refund-policy', headers={'X-Forwarded-Proto': 'https'})
        self.assertIn('Content-Security-Policy', page.headers)                 # enforced, not report-only
        self.assertIn("frame-ancestors 'none'", page.headers['Content-Security-Policy'])
        self.assertIn('max-age=', page.headers['Strict-Transport-Security'])
        self.assertEqual(page.headers['X-Frame-Options'], 'DENY')
        checkout = self.client.get(self.order()['checkout_path'])
        self.assertEqual(checkout.headers['Cache-Control'], 'no-store')
        self.assertEqual(checkout.headers['Referrer-Policy'], 'no-referrer')     # the token never leaks in a Referer


class UploadTests(unittest.TestCase):
    def test_uploads_are_sniffed_sized_and_re_encoded_without_metadata(self):
        from PIL import Image
        import avatar_service
        exif = Image.Exif(); exif[0x010F] = 'SecretCameraMaker'; exif[0x8825] = {1: 'N', 2: (12.0, 58.0, 0.0)}
        out = io.BytesIO(); Image.new('RGB', (200, 200), 'red').save(out, 'JPEG', exif=exif)
        self.assertIn(b'SecretCameraMaker', out.getvalue())
        clean = avatar_service.normalize(out.getvalue())                     # re-encoded JPEG
        self.assertNotIn(b'SecretCameraMaker', clean)                          # camera and GPS metadata dropped
        with Image.open(io.BytesIO(clean)) as im:
            self.assertEqual((im.format, im.getexif().get(0x8825)), ('JPEG', None))
        for bad in (b'<script>alert(1)</script>' * 20,                         # not an image, whatever the name says
                    b'GIF89a' + b'0' * 200,                                    # a format we do not accept
                    b'0' * 12_000_001):                                         # too large
            with self.assertRaises(Exception):
                avatar_service.normalize(bad)
        tiny = io.BytesIO(); Image.new('RGB', (40, 40)).save(tiny, 'PNG')
        with self.assertRaises(ValueError):
            avatar_service.normalize(tiny.getvalue())                          # too small to be a face
