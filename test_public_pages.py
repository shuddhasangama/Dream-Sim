"""dec3 phone fixes O / O2 (owner, 3 Dec): every public web page on one base and one stylesheet, and /privacy.
No provider is called; pages are rendered through the app or straight from their templates."""
import html
import os
import re
import unittest
from pathlib import Path
from unittest import mock

import brand
import public_pages

ROOT = Path(__file__).resolve().parent
WORDMARK = '/static/dhashu-wordmark-20261209.png'
FOOTER_LINKS = ('href="/privacy">Privacy policy</a>', 'href="/refund-policy">Refund policy</a>',
                'href="/delete-account">Delete your account</a>')
PUBLIC_TEMPLATES = ('delete_account_info', 'refund_policy', 'invite', 'app_return', 'pay_checkout', 'signin', 'signup',
                    'verify_contact', 'account_delete', 'error', 'locked', 'privacy')


def app_module():
    import app
    return app


def visible(markup):
    text = re.sub(r'<svg\b.*?</svg>', ' ', markup, flags=re.S)
    text = re.sub(r'<[^>]+>', ' ', text)
    return re.sub(r'\s+', ' ', html.unescape(text)).strip()


class SharedLookTests(unittest.TestCase):
    def check_shared(self, text, name):
        self.assertIn('/static/public.css', text, name)
        self.assertNotIn('/static/pay.css', text, name)
        marks = re.findall(r'<img\b[^>]*class="site-wordmark"[^>]*>', text)
        self.assertEqual(len(marks), 2, name)  # approved wordmark in header and footer
        for mark in marks:
            self.assertIn(f'src="{WORDMARK}"', mark, name)
            self.assertIn('alt="DhaShu"', mark, name)
        for link in FOOTER_LINKS:
            self.assertIn(link, text, name)
        self.assertIn('Start with truth. Build with trust.', text, name)
        self.assertIn('© 2026 Shuddha Sangama Private Limited · Bangalore', html.unescape(text), name)
        self.assertIn(f'mailto:{brand.SUPPORT_EMAIL}', text, name)
        self.assertIn('favicon.svg', text, name)
        self.assertIn('apple-touch-icon.png', text, name)
        self.assertNotRegex(text, r'(?i)<style|\sstyle="|\son[a-z]+="', name)
        for attr, value in re.findall(r'\s(src|href)="([^"]*)"', text):
            if value.startswith(('http://', 'https://', '//')):
                if attr == 'src':
                    self.assertEqual(value, 'https://checkout.razorpay.com/v1/checkout.js', name)   # the one allowed script
                else:
                    self.assertFalse(value.endswith('.css') or 'fonts.' in value, f'{name}: {value}')
        self.assertNotRegex(text, r'fonts\.googleapis|fonts\.gstatic', name)

    def test_every_public_template_extends_the_shared_base(self):
        for name in PUBLIC_TEMPLATES:
            source = (ROOT / 'templates' / f'{name}.html').read_text(encoding='utf-8')
            self.assertIn('{% extends "public_base.html" %}', source, name)
            self.assertNotIn('<style', source, name)
            self.assertNotRegex(source, r'\sstyle="', name)

    def test_pages_served_by_the_app(self):
        client = app_module().app.test_client()
        tagline = "Opening in India's metro cities"
        for path, status, info in (('/delete-account', 200, True), ('/refund-policy', 200, True), ('/privacy', 200, True),
                                   ('/invite/ABCDE-23456', 200, True), ('/invite/%3Cscript%3E', 200, True),
                                   ('/signin', 200, False), ('/no-such-page', 404, False)):
            r = client.get(path)
            self.assertEqual(r.status_code, status, path)
            text = r.get_data(as_text=True)
            self.check_shared(text, path)
            self.assertEqual(tagline in html.unescape(text), info, path)    # the tagline on public info pages only

    def test_signin_keeps_its_forms(self):
        text = app_module().app.test_client().get('/signin').get_data(as_text=True)
        for field in ('name="action" value="password"', 'name="destination"', 'name="password"', 'name="action" value="request"',
                      'name="channel" value="phone"', 'password-eye.js'):
            self.assertIn(field, text)

    def render(self, template, **context):
        app = app_module().app
        from flask import render_template
        with app.test_request_context('/'):
            return render_template(template, **context)

    # dec3 phone fixes P (owner, 3 Dec): one form system on every public page with fields.
    def form_fields(self, text):
        """(label for=, input id=) pairs of every visible field, in order."""
        import re
        labels = re.findall(r'<label class="pf-label" for="([^"]+)"', text)
        inputs = [i for i in re.findall(r'<input ([^>]*)>', text) if 'type="hidden"' not in i]
        return labels, inputs

    def test_every_public_field_uses_the_one_form_system(self):
        import re
        pages = {
            'signin': app_module().app.test_client().get('/signin').get_data(as_text=True),
            'signup': self.render('signup.html', draft={'email': '', 'phone': ''}, hints=None, error=None, wizard_steps=[]),
            'verify': self.render('verify_contact.html', state={'satisfied': False, 'can_deliver': True, 'email': 'a@example.org',
                                  'phone': '+919876543210', 'verified_email': False, 'verified_phone': False},
                                  sent=None, channel_sent=None),
            'delete': self.render('account_delete.html', grace_days=30, scheduled=False, due_date=None),
        }
        for name, text in pages.items():
            labels, inputs = self.form_fields(text)
            self.assertTrue(inputs, name)
            self.assertEqual(len(labels), len(inputs), name)        # every field has its own label above it
            for label_for, attrs in zip(labels, inputs):
                self.assertIn(f'id="{label_for}"', attrs, name)
                self.assertIn('pf-input', attrs, name)
            self.assertNotIn('*', ''.join(re.findall(r'<label class="pf-label"[^>]*>(.*?)</label>', text)), name)
            self.assertEqual(text.count('(optional)'), 0, name)     # every field on these pages is required or advisory
            self.assertIn('class="pf-actions"', text, name)
            self.assertNotIn('Show</button>', text, name)

    def test_an_error_replaces_the_helper_with_its_own_icon(self):
        delete = self.render('account_delete.html', grace_days=30, scheduled=False, due_date=None, error='That password is not right.')
        self.assertIn('class="pf-error" role="alert" id="delete-password-error"', delete)
        self.assertIn('aria-invalid="true" aria-describedby="delete-password-error"', delete)
        self.assertIn('pf-error-icon', delete)
        self.assertEqual(delete.count('That password is not right.'), 1)     # shown once, not also as a banner
        signin = app_module().app.test_client().get('/signin').get_data(as_text=True)
        self.assertIn('class="pf-help" id="signin-code-phone-help"', signin)
        from flask import render_template_string
        with app_module().app.test_request_context('/'):
            both = render_template_string('{% from "_public_form.html" import field %}'
                                          '{% call field("x", "X", help="Helper", error="Wrong") %}<input class="pf-input" id="x">{% endcall %}')
            help_only = render_template_string('{% from "_public_form.html" import field %}'
                                               '{% call field("x", "X", help="Helper", optional=True) %}<input class="pf-input" id="x">{% endcall %}')
        self.assertIn('Wrong', both)
        self.assertNotIn('Helper', both)                               # never both stacked
        self.assertIn('pf-help', help_only)
        self.assertEqual(help_only.count('(optional)'), 1)

    def test_the_form_css_follows_the_spec(self):
        css = (ROOT / 'static' / 'public.css').read_text(encoding='utf-8')
        for rule in ('font:600 14px/1.35', 'height:48px', 'border-radius:12px', 'padding:0 14px', 'border:1px solid #E8DED6',
                     'outline:2px solid #25211F;outline-offset:2px', 'color:#6B605B', 'color:#B3261E', 'margin:0 0 6px',
                     'margin:0 0 16px', 'margin:0 0 24px', 'gap:16px', 'width:44px;height:44px'):
            self.assertIn(rule, css)
        eye = (ROOT / 'static' / 'password-eye.js').read_text(encoding='utf-8')
        self.assertIn('createElementNS', eye)                          # our own SVG eye, no text label
        self.assertNotIn("'Show'", eye)

    def test_templates_rendered_directly_keep_their_fields(self):
        signup = self.render('signup.html', draft={'email': 'a@example.org', 'phone': ''}, hints=None, error=None, wizard_steps=[])
        self.check_shared(signup, 'signup')
        for field in ('name="email"', 'name="phone"', 'action="/signup"'):
            self.assertIn(field, signup)
        state = {'satisfied': False, 'can_deliver': True, 'email': 'a@example.org', 'phone': None,
                 'verified_email': False, 'verified_phone': False}
        verify = self.render('verify_contact.html', state=state, sent=None, channel_sent=None)
        self.check_shared(verify, 'verify_contact')
        for field in ('name="channel" value="email"', 'name="code"', 'class="pf-form form-gap"'):
            self.assertIn(field, verify)
        delete = self.render('account_delete.html', grace_days=30, scheduled=False, due_date=None)
        self.check_shared(delete, 'account_delete')
        self.assertIn('name="password"', delete)
        self.assertIn('action="/account/delete"', delete)
        self.assertIn('sign in again within 30 days and choose <strong>Cancel deletion</strong>', delete)
        scheduled = self.render('account_delete.html', grace_days=30, scheduled=True, due_date='1 January 2027')
        self.assertIn('action="/account/delete/cancel"', scheduled)
        locked = self.render('locked.html', label='Plan', reason='This opens once a date is actually set.')
        self.check_shared(locked, 'locked')
        self.assertIn('This opens once a date is actually set.', locked)
        error = self.render('error.html', status=500, copy={'title': 'Something went wrong', 'body': 'Try again.'}, reference='ref-1')
        self.check_shared(error, 'error')
        self.assertIn('ref-1', error)
        offer = {'purchase_id': 'p1', 'label': 'Guru', 'amount': 19900, 'recurring': True, 'unlocks': 'Guru chat.', 'test_payment': True}
        pay = self.render('pay_checkout.html', token='t', offer=offer, already=False, options={'key': 'k'},
                          links={'refund_policy': '/refund-policy'}, error=None)
        self.check_shared(pay, 'pay_checkout')
        for field in ('id="pay" data-token="t"', 'data-purchase="p1"', 'id="pay-open"', 'id="pay-options"', 'pay-checkout.js',
                      'https://checkout.razorpay.com/v1/checkout.js', '₹199', 'class="pay-button"'):
            self.assertIn(field, pay)

    def test_return_page(self):
        from test_app_return import client
        r = client().get('/public/signzy/digilocker/callback/' + 'a' * 32)
        self.assertEqual(r.status_code, 200)
        text = r.get_data(as_text=True)
        self.check_shared(text, 'app_return')
        for field in ('id="return"', 'data-link=', 'data-intent=', 'return-to-app.js', 'Return to DhaShu'):
            self.assertIn(field, text)

    def test_one_stylesheet_with_the_theme(self):
        self.assertFalse((ROOT / 'static' / 'pay.css').exists())
        self.assertFalse((ROOT / 'static' / 'delete-account.css').exists())
        css = (ROOT / 'static' / 'public.css').read_text(encoding='utf-8')
        for token in ('#F7F3EC', '#FCFBF9', '#25211F', '#F3DFD5', '#9E4F35', '#ed7658', '#E8DED6', '#3A332F', 'border-radius:999px',
                      "'Newsreader'", "'DM Sans'", 'outline-offset:3px', 'min-height:44px', 'prefers-reduced-motion', '@media print',
                      '.check-row{display:flex;align-items:flex-start;gap:10px;min-height:44px'):
            self.assertIn(token, css)
        self.assertEqual(re.findall(r'url\(([^)]*)\)', css), ["'fonts/dmsans-variable.ttf'", "'fonts/newsreader-variable.ttf'"])
        self.assertNotRegex(css, r'@import|https?:')
        r = app_module().app.test_client().get('/static/public.css')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, 'text/css')            # nosniff drops a stylesheet of any other type
        for font in ('dmsans-variable.ttf', 'newsreader-variable.ttf'):
            self.assertTrue((ROOT / 'static' / 'fonts' / font).exists())


class DeletionPageTextTests(unittest.TestCase):
    def test_owner_text_fixes(self):
        client = app_module().app.test_client()
        with mock.patch.dict(os.environ, {'AUTH_PUBLIC_ORIGIN': 'https://app.example.org'}):
            text = visible(client.get('/delete-account').get_data(as_text=True))
        self.assertIn('web version of the DhaShu app at app.example.org', text.replace('https://', ''))
        self.assertIn('not dhashu.com', text)
        self.assertIn('Sign in at https://app.example.org/signin', text)
        self.assertIn('Go to https://app.example.org/account/delete', text)
        self.assertIn('Our identity-check partner keeps the captured verification images for up to 6 months on its side, then deletes them.', text)
        self.assertIn('If you shared a match, date or agreement with someone, they keep that shared record with your identity removed; '
                      'your side of shared text is cleared.', text)
        with mock.patch.dict(os.environ, {'AUTH_PUBLIC_ORIGIN': ''}):
            plain = visible(client.get('/delete-account').get_data(as_text=True))
        self.assertIn('Go to /account/delete', plain)


class PrivacyPageTests(unittest.TestCase):
    def test_the_owner_source_ships(self):
        self.assertTrue(public_pages.SOURCE.exists(), 'docs/privacy-source.html must be in the repository')

    def test_keeps_the_source_text_word_for_word(self):
        source = public_pages.SOURCE.read_text(encoding='utf-8')
        main = re.search(r'<main\b[^>]*>(.*)</main>', source, re.S).group(1)
        r = app_module().app.test_client().get('/privacy')
        self.assertEqual(r.status_code, 200)
        page = r.get_data(as_text=True)
        article = re.search(r'<article class="privacy-doc" id="privacy-policy">(.*)</article>', page, re.S).group(1)
        self.assertEqual(visible(article), visible(main))
        self.assertGreater(len(visible(article)), 5000)

    def test_safe_cacheable_and_linked_to_deletion(self):
        r = app_module().app.test_client().get('/privacy')
        self.assertEqual(r.headers['Cache-Control'], 'public, max-age=3600')
        self.assertIn('Content-Security-Policy', r.headers)
        page = r.get_data(as_text=True)
        self.assertIn('<a href="/delete-account">How account deletion works</a>', page)
        self.assertNotIn('railway.app', page)
        self.assertNotRegex(page, r'(?i)<script|<style|\sstyle=|\son[a-z]+=|fonts\.googleapis|fonts\.gstatic|share-card')
        images = re.findall(r'<img\b[^>]*>', page, flags=re.I)
        self.assertEqual(len(images), 2)
        for image in images:
            self.assertIn(f'src="{WORDMARK}"', image)
            self.assertIn('class="site-wordmark"', image)
            self.assertIn('alt="DhaShu"', image)
        self.assertNotRegex(public_pages.clean('<img src="https://x/y.png">'), r'(?i)<img')
        self.assertIn('Privacy Policy | DhaShu', page)

    def test_cleaner_drops_scripts_styles_handlers_and_outside_resources(self):
        dirty = ('<p onclick="x()" style="color:red">Hi <script>bad()</script><style>p{}</style><img src="https://x/y.png">'
                 '<a href="javascript:alert(1)">j</a> <a href="https://dream.example/delete-account">del</a>'
                 '<a href="//evil.example/x">e</a><iframe src="https://x"></iframe><b>ok</b></p>')
        out = public_pages.clean(dirty)
        self.assertEqual(out, '<p>Hi <a>j</a> <a href="/delete-account">del</a><a>e</a><b>ok</b></p>')

    def test_missing_source_is_an_error_not_a_stand_in(self):
        with mock.patch.object(public_pages, 'privacy_body', return_value=None):
            r = app_module().app.test_client().get('/privacy')
        self.assertEqual(r.status_code, 503)
        self.assertNotIn('being published', r.get_data(as_text=True))


class PrivacyUrlTests(unittest.TestCase):
    def env(self, **values):
        base = {'DHASHU_PRIVACY_URL': '', 'DHASHU_TERMS_URL': '', 'AUTH_PUBLIC_ORIGIN': ''}
        return mock.patch.dict(os.environ, {**base, **values})

    def test_fallback_order_and_https_only(self):
        import member_support
        import pay_service
        with self.env(AUTH_PUBLIC_ORIGIN='https://api.example.org/'):
            self.assertEqual(public_pages.privacy_url(), 'https://api.example.org/privacy')
            self.assertEqual(member_support.app_config()['privacy_url'], 'https://api.example.org/privacy')
            self.assertEqual(pay_service.links()['privacy'], 'https://api.example.org/privacy')
            self.assertIsNone(member_support.app_config()['terms_url'])
            self.assertNotIn('terms', pay_service.links())
        with self.env(AUTH_PUBLIC_ORIGIN='https://api.example.org', DHASHU_PRIVACY_URL='https://dhashu.com/privacy',
                      DHASHU_TERMS_URL='https://dhashu.com/terms'):
            self.assertEqual(member_support.app_config()['privacy_url'], 'https://dhashu.com/privacy')
            self.assertEqual(pay_service.links()['terms'], 'https://dhashu.com/terms')
        with self.env(AUTH_PUBLIC_ORIGIN='http://insecure.example', DHASHU_PRIVACY_URL='http://insecure.example/p'):
            self.assertIsNone(public_pages.privacy_url())
            self.assertNotIn('privacy', pay_service.links())

    def test_web_footer_uses_the_same_fallback(self):
        app = app_module().app
        from flask import render_template_string
        with self.env(AUTH_PUBLIC_ORIGIN='https://api.example.org'), app.test_request_context('/'):
            self.assertEqual(render_template_string('{{ privacy_url }}|{{ terms_url }}'), 'https://api.example.org/privacy|')


if __name__ == '__main__':
    unittest.main()
