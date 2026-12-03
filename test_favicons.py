"""Full-journey (admin fix 1): every HTML page (member web and admin) links an icon, and every
linked icon answers 200 from its own service. CSP stays self-only (the icons are same-origin files)."""
import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
PAGES = sorted([p for p in (ROOT / 'templates').glob('*.html') if '<head' in p.read_text(encoding='utf-8')]) + [ROOT / 'admin_dashboard' / 'templates' / 'dashboard.html']
EXTENDS = re.compile(r'{%\s*extends\s+"([^"]+)"\s*%}')


def page_head(page):
    """The text that holds this page's <head>: its own, or the base it extends (dec3 phone fixes O: every
    public page now extends templates/public_base.html, so its icons are in that one head)."""
    text = page.read_text(encoding='utf-8')
    match = EXTENDS.search(text)
    return page_head(page.parent / match.group(1)) if match and '<head' not in text else text


class FaviconTests(unittest.TestCase):
    def test_every_page_with_a_head_links_the_icons(self):
        rendered = PAGES + sorted(p for p in (ROOT / 'templates').glob('*.html') if p not in PAGES and EXTENDS.search(p.read_text(encoding='utf-8')))
        self.assertGreaterEqual(len(rendered), 9)
        for page in rendered:
            text = page_head(page)
            self.assertRegex(text, r'<link rel="icon"[^>]*favicon\.svg', page.name)
            self.assertIn('apple-touch-icon', text, page.name)

    def test_member_web_icons_answer_200(self):
        import app as app_module
        client = app_module.app.test_client()
        for path in ('/static/favicon.svg', '/static/favicon-32.png', '/static/apple-touch-icon.png', '/favicon.ico'):
            r = client.get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assertGreater(len(r.data), 100, path)
        page = client.get('/delete-account').get_data(as_text=True)
        for href in re.findall(r'<link rel="(?:icon|apple-touch-icon)" href="([^"]+)"', page):
            self.assertEqual(client.get(href).status_code, 200, href)

    def test_admin_icons_answer_200_and_csp_stays_self(self):
        import tempfile
        from cryptography.fernet import Fernet
        import db
        from admin_dashboard.manage import initialize
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / 'a.db')
            with patch.dict(os.environ, {'DATABASE_URL': '', 'ADMIN_ALLOW_HTTP': '1', 'ADMIN_PUBLIC_ORIGIN': 'http://localhost', 'ADMIN_LOCAL_DB_PATH': path,
                                         'ADMIN_TOTP_ENCRYPTION_KEY': Fernet.generate_key().decode()}):
                conn = db.get_connection(path); db.init_db(conn); initialize(conn); conn.close()
                from admin_dashboard.app import create_app
                client = create_app().test_client()
                page = client.get('/')
                self.assertIn("default-src 'self'", page.headers['Content-Security-Policy'])
                for href in re.findall(r'<link rel="(?:icon|apple-touch-icon)" href="([^"]+)"', page.get_data(as_text=True)) + ['/favicon.ico']:
                    self.assertEqual(client.get(href).status_code, 200, href)


if __name__ == '__main__':
    unittest.main()
