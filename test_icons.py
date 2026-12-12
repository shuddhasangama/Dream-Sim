"""Owner icon rule (1 Dec): ONE hand-drawn icon set used the same way everywhere.
- The app (mobile/src/icons.js), web (web_icons.py) and admin (dashboard.js ICON_PATHS) copies draw
  the same shapes for the same names.
- Every icon is 24 px grid line art in currentColor (no hard-coded colour), decorative (aria-hidden).
- No emoji or the old symbol icons in the app, web templates or admin code that renders screens.
- The favicon / notification icon is the brand mark (D + coral dot), not generated art."""
import base64
import re
import unittest
from pathlib import Path
from xml.etree import ElementTree

import web_icons
from tools import sync_icons

ROOT = Path(__file__).resolve().parent
OLD_ICONS = re.compile('[✓✔✕✗⚠⏳⏸✅⛔⚪✉★↗\U0001F512\U0001F44D\U0001F44E⭐]')
EMOJI = re.compile('[\U0001F300-\U0001FAFF☀-⛿✀-➿]️?')
COMMENT = re.compile(r'^\s*(//|\*|/\*|#|\{#|<!--)')


def code_lines(path):
    for n, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        if not COMMENT.match(line):
            yield n, line


class IconSetTests(unittest.TestCase):
    def test_app_and_web_copies_are_the_same_drawings(self):
        self.assertEqual(sync_icons.app_paths(), web_icons.PATHS, 'run: python tools/sync_icons.py')

    def test_admin_copy_draws_the_same_shapes(self):
        js = (ROOT / 'admin_dashboard' / 'static' / 'dashboard.js').read_text(encoding='utf-8')
        block = js[js.index('const ICON_PATHS={') + len('const ICON_PATHS={'):js.index('};', js.index('const ICON_PATHS={'))]
        admin = dict(re.findall(r"(\w+):'([^']*)'", block))
        self.assertTrue(admin)
        for name, path in admin.items():
            self.assertEqual(path, web_icons.PATHS[name], name)

    def test_line_art_in_current_colour_on_a_24_grid(self):
        markup = str(web_icons.icon('check'))
        self.assertIn('viewBox="0 0 24 24"', markup)
        self.assertIn('stroke="currentColor"', markup)
        self.assertIn('aria-hidden="true"', markup)
        self.assertIn('stroke-linecap="round"', markup)
        for name, path in web_icons.PATHS.items():
            self.assertNotRegex(path, r'#[0-9a-fA-F]{3,8}|rgb\(|fill="(?!none)', name)   # colour only via currentColor / CSS
        app = (ROOT / 'mobile' / 'src' / 'icons.js').read_text(encoding='utf-8')
        self.assertIn('stroke="currentColor" stroke-width="1.8"', app)

    def test_one_icon_per_meaning(self):
        for meaning in ('verified', 'payment', 'calendar', 'guru', 'lock', 'warning', 'success', 'back', 'close'):
            self.assertIn(meaning, web_icons.PATHS)

    def test_no_emoji_or_old_symbol_icons_in_screen_code(self):
        places = list((ROOT / 'mobile' / 'src').rglob('*.js')) + list((ROOT / 'templates').glob('*.html')) + \
                 [ROOT / 'admin_dashboard' / 'static' / 'dashboard.js', ROOT / 'admin_dashboard' / 'templates' / 'dashboard.html',
                  ROOT / 'static' / 'app.js', ROOT / 'static' / 'chemistry.js']
        problems = []
        for path in places:
            if path.name == 'preview.js':
                continue        # synthetic preview data only (words, checked by the screen scan in e2e/no-emoji)
            for n, line in code_lines(path):
                if OLD_ICONS.search(line) or EMOJI.search(line):
                    problems.append(f'{path.relative_to(ROOT)}:{n}')
        self.assertEqual(problems, [])

    def test_no_second_icon_set_in_the_app(self):
        # Dec: the tab bar, Guru chips, password eye, mic, send and plan check now use icons.js.
        # Only artwork stays hand-placed: welcome illustrations, Vision plan pictograms and the
        # avatar silhouette / camera frame (pictures, not icons with a meaning of their own).
        artwork = {'ui/welcome.js', 'ui/planRows.js', 'ui/avatar.js', 'screens/avatar.js'}
        found = []
        for path in (ROOT / 'mobile' / 'src').rglob('*.js'):
            rel = path.relative_to(ROOT / 'mobile' / 'src').as_posix()
            if rel == 'icons.js' or rel in artwork:
                continue
            if 'viewBox="0 0 24 24"' in path.read_text(encoding='utf-8'):
                found.append(rel)
        self.assertEqual(found, [])
        plan = (ROOT / 'mobile' / 'src' / 'ui' / 'planRows.js').read_text(encoding='utf-8')
        self.assertIn('data-icon="success"', plan)          # the plan check is the shared icon

    def test_favicon_and_notification_icon_are_the_brand_mark(self):
        # The approved wordmark supplies the web favicon's cropped D; Android
        # retains its existing monochrome notification vector.
        favicon = ElementTree.parse(ROOT / 'static' / 'favicon.svg').getroot()
        crop = favicon.find('{http://www.w3.org/2000/svg}svg')
        self.assertIsNotNone(crop)
        self.assertEqual(crop.get('viewBox'), '44 34 136 160')
        image = crop.find('{http://www.w3.org/2000/svg}image')
        self.assertIsNotNone(image)
        prefix, encoded = image.get('href').split(',', 1)
        self.assertEqual(prefix, 'data:image/png;base64')
        self.assertEqual(base64.b64decode(encoded, validate=True),
                         (ROOT / 'static' / 'dhashu-wordmark-20261209.png').read_bytes())
        drawable = (ROOT / 'mobile' / 'android' / 'app' / 'src' / 'main' / 'res' / 'drawable' / 'ic_stat_dhashu.xml').read_text(encoding='utf-8')
        self.assertIn('M15,8h13a24,24 0,0 1,0 48H15V8z', drawable)
        manifest = (ROOT / 'mobile' / 'android' / 'app' / 'src' / 'main' / 'AndroidManifest.xml').read_text(encoding='utf-8')
        self.assertIn('@drawable/ic_stat_dhashu', manifest)


if __name__ == '__main__':
    unittest.main()
