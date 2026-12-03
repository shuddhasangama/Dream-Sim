// dec3 (owner, 3 Dec): the solid success green is #287A4C in the app and the admin, so white button text
// passes WCAG AA (the old #2E8B57 gave 4.25:1).
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

const lum = (hex) => {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((x) => (x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
};
const contrast = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };

test('the success green is #287A4C everywhere and white text on it passes AA', () => {
  const app = readFileSync(new URL('../src/dec3.css', import.meta.url), 'utf8');
  const admin = readFileSync(new URL('../../admin_dashboard/static/dashboard.css', import.meta.url), 'utf8');
  assert.match(app, /--d3-green-solid:#287A4C/);
  assert.match(admin, /--success-solid:#287A4C/);
  for (const css of [app, admin]) assert.doesNotMatch(css, /#2E8B57/i);
  assert.ok(contrast('#287A4C', '#FFFFFF') >= 4.5);
});

// dec3 phone fixes J (owner, 3 Dec): the website / privacy-page theme. Every app and public-page button is a pill;
// primary charcoal #25211F with white text (hover/pressed #3A332F); secondary white with a #E8DED6 border (hover
// #F7F3EC); disabled #D8CFC8 / #8A7F79; focus ring 2px terracotta offset 3px. No button paints terracotta.
test('buttons: charcoal pill primary, the theme colours, AA in every state, no terracotta button background', () => {
  const app = readFileSync(new URL('../src/dec3.css', import.meta.url), 'utf8');
  const ui = readFileSync(new URL('../src/ui.css', import.meta.url), 'utf8');
  // dec3 phone fixes O: static/pay.css is folded into the one shared public stylesheet, static/public.css.
  const pay = readFileSync(new URL('../../static/public.css', import.meta.url), 'utf8');
  assert.match(app, /\.primary,\.btn-widen,button\.primary\{background:var\(--brand-charcoal\)!important;color:#fff!important/);
  assert.match(app, /--btn-line:#E8DED6;--btn-hover:#3A332F;--btn-soft:#F7F3EC;--btn-off-bg:#D8CFC8;--btn-off-ink:#8A7F79/);
  // dec3 phone fixes (deliberately changed): the 44 px floor moved into a zero-weight :where() rule, so a screen's own
  // taller button (lock screen 52 px, full-width 48 px) is no longer lowered to 44. Pill + padding + floor still checked.
  assert.match(app, /border-radius:999px!important;padding:0 18px/);                                  // pill, 0 18px
  assert.match(app, /:where\(\.primary,\.btn-widen,\.secondary,\.success,\.danger\)\{min-height:44px\}/); // never under 44 px
  assert.match(app, /font-weight:600;font-size:15px/);
  assert.match(app, /outline:2px solid var\(--brand-terracotta\)!important;outline-offset:3px/);
  assert.match(app, /\.confirm-sheet \.danger[^{]*\{background:var\(--btn-red\)!important/);       // red fill only on the sheet
  assert.match(app, /label\.choice-row\.is-selected\{background:var\(--brand-charcoal\)!important/);
  assert.match(pay, /\.pay-button\{[^}]*border-radius:999px;background:#25211F;color:#fff/);
  for (const [fg, bg] of [['#FFFFFF', '#25211F'], ['#FFFFFF', '#3A332F'], ['#25211F', '#FFFFFF'], ['#25211F', '#F7F3EC'], ['#8A7F79', '#D8CFC8'], ['#FFFFFF', '#287A4C'], ['#B3261E', '#FFFFFF'], ['#9E4F35', '#FCFBF9']]) {
    assert.ok(contrast(fg, bg) >= (fg === '#8A7F79' ? 2.2 : 4.5), `${fg} on ${bg}`);                   // disabled: readable, not AA-bound
  }
  const rules = (css) => [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)].map((m) => ({sel: m[1], body: m[2]}));
  const buttonish = /(^|[\s,>+~])(button|\.primary|\.secondary|\.btn-widen|\.pay-button|\.guru-send|\.wk-interest|\.vp-big|\.h-next-go)/;
  for (const {sel, body} of [...rules(app), ...rules(ui), ...rules(pay)]) {
    if (buttonish.test(sel) && /(^|;)\s*background(-color)?:\s*(var\(--brand-terracotta[^)]*\)|#9E4F35)/i.test(body)) assert.fail(`terracotta button background: ${sel.trim()}`);
  }
});
