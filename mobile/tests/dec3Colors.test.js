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
