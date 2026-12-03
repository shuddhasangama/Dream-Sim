"""Public web pages: one shared look, the policy links, and the privacy policy page.

dec3 phone fixes O (owner, 3 Dec): every public page (delete-account, refund policy, invite, the
return-to-app pages, secure payment, sign-in / sign-up, contact confirmation, web account deletion,
error and "not yet" pages, and /privacy) extends templates/public_base.html and uses the one
stylesheet static/public.css: the DhaShu mark, the dhashu.com/privacy theme, local fonts only.

GET /privacy   public, cacheable. The approved policy is the owner's file docs/privacy-source.html
               (the dhashu.com page). Only its <main> content is used, rebuilt through an allow-list
               (no script, no style, no event handlers, no outside resources); the page's own header,
               footer and Google Fonts links are dropped in favour of ours. Its "Delete your account"
               links point at /delete-account on this host. There is no stand-in text: without the file
               the route answers 503 (test_public_pages checks the file ships).

privacy_url() / terms_url(): the one place the Privacy / Terms links come from (app config,
web footer, pay screens): DHASHU_PRIVACY_URL when it is an https URL, otherwise
<AUTH_PUBLIC_ORIGIN>/privacy when that origin is https; Terms only when DHASHU_TERMS_URL is set.
"""
from __future__ import annotations

import html
import mimetypes
import os
import re
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / 'docs' / 'privacy-source.html'
MAX_URL = 300
CACHE_SECONDS = 3600


def _https(value):
    value = (value or '').strip()
    return value if value.startswith('https://') and len(value) <= MAX_URL else None


def origin():
    value = os.getenv('AUTH_PUBLIC_ORIGIN', '').strip().rstrip('/')
    return value if value.startswith('https://') and len(value) <= MAX_URL else None


def privacy_url():
    """DHASHU_PRIVACY_URL (https), else our own /privacy on the public origin (https), else None."""
    own = origin()
    return _https(os.getenv('DHASHU_PRIVACY_URL')) or (own + '/privacy' if own else None)


def terms_url():
    return _https(os.getenv('DHASHU_TERMS_URL'))


def app_address(path=''):
    """The web version of the DhaShu app on this server (for page text), or None when unknown."""
    own = origin()
    return own + path if own else None


# ── the privacy policy body ──────────────────────────────────────────────────

TAGS = {'section', 'article', 'div', 'span', 'p', 'h1', 'h2', 'h3', 'h4', 'ul', 'ol', 'li', 'a', 'strong', 'b', 'em',
        'i', 'small', 'br', 'hr', 'table', 'thead', 'tbody', 'tr', 'th', 'td', 'nav', 'svg', 'path', 'circle', 'rect',
        'line', 'polyline', 'code', 'abbr', 'caption'}
VOID = {'br', 'hr', 'path', 'circle', 'rect', 'line', 'polyline'}
DROP_WITH_CONTENT = {'script', 'style', 'noscript', 'iframe', 'object', 'embed', 'template', 'form', 'img', 'video',
                     'audio', 'picture', 'source', 'link', 'meta', 'input', 'button', 'select', 'textarea'}
DROP_VOID = {'embed', 'img', 'source', 'link', 'meta', 'input'}
ATTRS = {'class', 'id', 'href', 'role', 'aria-hidden', 'aria-label', 'aria-labelledby', 'viewbox', 'd', 'cx', 'cy', 'r',
         'x', 'y', 'x1', 'y1', 'x2', 'y2', 'rx', 'ry', 'width', 'height', 'fill', 'stroke', 'stroke-width',
         'stroke-linecap', 'stroke-linejoin', 'points', 'colspan', 'rowspan', 'scope', 'title'}
SAFE_VALUE = re.compile(r'^[\w\s.,:;#%()/+\-?=&@]*$')


def _href(value):
    value = (value or '').strip()
    if value.startswith('#') or value.startswith('mailto:'):
        return value
    if re.search(r'/delete-account/?$', value):
        return '/delete-account'                   # our own page, on the host serving this one
    if value.startswith('/') and not value.startswith('//'):
        return value
    if value.startswith('https://'):
        return value                               # a plain link; nothing is loaded from it
    return None


class _Clean(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.out, self.skip, self.open = [], 0, []

    def handle_starttag(self, tag, attrs, closing=False):
        if tag in DROP_WITH_CONTENT:
            if tag not in DROP_VOID and not closing:
                self.skip += 1                     # dropped with everything inside it
            return
        if self.skip:
            return
        if tag not in TAGS:
            return
        kept = []
        for name, value in attrs:
            name = name.lower()
            if name not in ATTRS or name.startswith('on') or value is None:
                continue
            if name == 'href':
                value = _href(value)
                if value is None:
                    continue
            elif not SAFE_VALUE.match(value):
                continue
            if name == 'class':
                value = ' '.join(c for c in value.split() if c not in ('reveal', 'rise', 'd2', 'd3'))   # no scripted reveal
                if not value:
                    continue
            kept.append(('viewBox' if name == 'viewbox' else name, value))
        attr_text = ''.join(f' {n}="{html.escape(v, quote=True)}"' for n, v in kept)
        if tag in VOID:
            self.out.append(f'<{tag}>' if tag in ('br', 'hr') else f'<{tag}{attr_text}/>')
        else:
            self.out.append(f'<{tag}{attr_text}>')
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs, closing=True)
        if tag in TAGS and tag not in VOID and not self.skip:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in DROP_WITH_CONTENT:
            if tag not in DROP_VOID and self.skip:
                self.skip -= 1
            return
        if self.skip:
            return
        if tag in TAGS and tag not in VOID and tag in self.open:
            while self.open:
                last = self.open.pop()
                self.out.append(f'</{last}>')
                if last == tag:
                    break

    def handle_data(self, data):
        if not self.skip:
            self.out.append(html.escape(data, quote=False))

    def handle_entityref(self, name):
        if not self.skip:
            self.out.append(f'&{name};' if re.fullmatch(r'[a-zA-Z]{2,10}', name) else '')

    def handle_charref(self, name):
        if not self.skip:
            self.out.append(f'&#{name};' if re.fullmatch(r'x?[0-9a-fA-F]{1,6}', name) else '')

    def result(self):
        while self.open:
            self.out.append(f'</{self.open.pop()}>')
        return ''.join(self.out)


def clean(fragment: str) -> str:
    parser = _Clean()
    parser.feed(fragment)
    parser.close()
    return parser.result()


def _main(text: str) -> str | None:
    match = re.search(r'<main\b[^>]*>(.*)</main>', text, re.S | re.I)
    return match.group(1) if match else None


_cache = {'key': None, 'body': None}


def privacy_body(path: Path = SOURCE):
    """The cleaned policy body (markup string), or None while the owner's file is not there."""
    try:
        stat = path.stat()
    except OSError:
        return None
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    if _cache['key'] != key:
        inner = _main(path.read_text(encoding='utf-8'))
        _cache.update(key=key, body=clean(inner) if inner else None)
    return _cache['body']


def register(app):
    from flask import abort, render_template

    import brand

    # The shared stylesheet must be served as text/css: with X-Content-Type-Options: nosniff a browser drops a
    # stylesheet sent under any other type, and some Windows machines map .css to application/x-css.
    mimetypes.add_type('text/css', '.css')
    # The footer's support address on every public page, even where no context processor ran.
    app.jinja_env.globals['brand_support_email'] = brand.SUPPORT_EMAIL

    @app.get('/privacy')
    def privacy_policy():
        """Public: the DhaShu privacy policy (from docs/privacy-source.html), cacheable."""
        body = privacy_body()
        if not body:
            abort(503)                     # the approved source must ship with the app; never a stand-in text
        response = app.make_response(render_template('privacy.html', body=body,   # privacy.html marks it safe: an allow-listed rebuild (clean())
                                                      support_email=brand.SUPPORT_EMAIL))
        response.headers['Cache-Control'] = f'public, max-age={CACHE_SECONDS}'
        return response
