"""Full-journey (admin fix 1): favicons from the existing brand mark (the D path plus the coral dot
#ed7658, as inline in admin_dashboard/templates/dashboard.html). Writes favicon.svg, favicon-32.png,
apple-touch-icon.png (180 px) and favicon.ico into static/ (member web app) and
admin_dashboard/static/ (admin). Run once after a brand change:

    python tools/make_favicons.py

Pillow is used only here, at authoring time; the app serves the generated files.
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
CHARCOAL, CORAL, CREAM = (0x25, 0x21, 0x1F, 255), (0xED, 0x76, 0x58, 255), (0xFC, 0xFB, 0xF9, 255)   # brand charcoal, logo coral, brand warm white
SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="#FCFBF9"/>'
       '<path d="M15 8h13a24 24 0 0 1 0 48H15V8zm9 9v30h4a15 15 0 0 0 0-30z" fill="#25211F"/>'
       '<circle cx="33" cy="32" r="5" fill="#ed7658"/></svg>\n')


def mark(size, background=True):
    k = 8                                           # draw large, then scale down smoothly
    s = size * k / 64
    img = Image.new('RGBA', (size * k, size * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if background:
        d.rounded_rectangle([0, 0, size * k - 1, size * k - 1], radius=int(14 * s), fill=CREAM)
    # Outer D: the bar 15..28 and a half circle r24 around (28,32).
    d.rectangle([15 * s, 8 * s, 28 * s, 56 * s], fill=CHARCOAL)
    d.pieslice([4 * s, 8 * s, 52 * s, 56 * s], -90, 90, fill=CHARCOAL)
    # Inner counter: 24..28 and a half circle r15 around (28,32), cut back to the background.
    hole = CREAM if background else (0, 0, 0, 0)
    d.rectangle([24 * s, 17 * s, 28 * s, 47 * s], fill=hole)
    d.pieslice([13 * s, 17 * s, 43 * s, 47 * s], -90, 90, fill=hole)
    d.ellipse([28 * s, 27 * s, 38 * s, 37 * s], fill=CORAL)
    return img.resize((size, size), Image.LANCZOS)


def main():
    for folder in (ROOT / 'static', ROOT / 'admin_dashboard' / 'static'):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'favicon.svg').write_text(SVG, encoding='utf-8')
        mark(32).save(folder / 'favicon-32.png')
        mark(180).save(folder / 'apple-touch-icon.png')
        mark(64).save(folder / 'favicon.ico', sizes=[(16, 16), (32, 32), (48, 48)])
        print('wrote', folder.relative_to(ROOT))


if __name__ == '__main__':
    main()
