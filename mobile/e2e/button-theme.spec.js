// dec3 phone fixes J (owner, 3 Dec): buttons follow the DhaShu website / privacy-page theme. The primary button on
// Home, Verification, Stats and the admin sign-in is a charcoal pill (#25211F) with white text (on Home's dark Next
// step card, the owner's white pill with charcoal text), at least 44 px tall,
// and its text passes WCAG AA on its background. Preview data only.
import {test, expect} from '@playwright/test';
import {readFileSync} from 'node:fs';
import {signInMember} from './fixtures/auth.js';

const rgb = (s) => (s.match(/\d+(\.\d+)?/g) || []).slice(0, 3).map(Number);
const lum = ([r, g, b]) => { const f = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };

// The owner's one exception (3 Dec): on Home's DARK Next step card the button is the inverse, a white pill with
// charcoal text (design A). Same pill, size and AA check.
async function expectPill(button, where, bg, fg) {
  await expect(button, where).toBeVisible();
  const s = await button.evaluate((b) => { const c = getComputedStyle(b); const r = b.getBoundingClientRect(); return {bg: c.backgroundColor, fg: c.color, radius: parseFloat(c.borderTopLeftRadius), h: r.height}; });
  expect(s.bg, `${where} background`).toBe(bg);
  expect(s.fg, `${where} text`).toBe(fg);
  expect(s.radius, `${where} pill`).toBeGreaterThanOrEqual(Math.floor(s.h / 2) - 1);
  expect(s.h, `${where} touch target`).toBeGreaterThanOrEqual(44);
  expect(ratio(rgb(s.fg), rgb(s.bg)), `${where} AA`).toBeGreaterThanOrEqual(4.5);
}
async function expectCharcoalPill(button, where) {
  await expect(button, where).toBeVisible();
  const s = await button.evaluate((b) => { const c = getComputedStyle(b); const r = b.getBoundingClientRect(); return {bg: c.backgroundColor, fg: c.color, radius: parseFloat(c.borderTopLeftRadius), h: r.height}; });
  expect(s.bg, `${where} background`).toBe('rgb(37, 33, 31)');
  expect(s.fg, `${where} text`).toBe('rgb(255, 255, 255)');
  expect(s.radius, `${where} pill`).toBeGreaterThanOrEqual(Math.floor(s.h / 2) - 1);
  expect(s.h, `${where} touch target`).toBeGreaterThanOrEqual(44);
  expect(ratio(rgb(s.fg), rgb(s.bg)), `${where} AA`).toBeGreaterThanOrEqual(4.5);
}
const link = (page, url) => page.evaluate((u) => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: u})), url);

test.use({viewport: {width: 390, height: 844}});

test('app: Home, Verification and Stats primaries are charcoal pills with white text (AA)', async ({page}) => {
  await page.goto('/');
  await signInMember(page);
  await expect(page.locator('[data-ring]').first()).toBeVisible();
  await expectPill(page.locator('#home-next-step'), 'Home (dark Next step card)', 'rgb(252, 251, 249)', 'rgb(37, 33, 31)');
  // a charcoal primary elsewhere on Home's screen family: the Stats part panel's Save (checked below) and the shared rule
  await page.locator('main.container').evaluate((m) => m.insertAdjacentHTML('beforeend', '<button type="button" class="primary" id="zz-home-probe">Probe</button>'));
  await expectCharcoalPill(page.locator('#zz-home-probe'), 'Home');
  await link(page, 'dhashu://verify');
  await expect(page.locator('#verify-title')).toBeVisible();
  // Verification: the step action (Connect DigiLocker / consent) or, with nothing to do, the shared rule itself.
  const verifyPrimary = page.locator('main .verify-flow button.primary').first();
  if (await verifyPrimary.count()) await expectCharcoalPill(verifyPrimary, 'Verification');
  else {
    await page.locator('main .verify-flow').evaluate((el) => el.insertAdjacentHTML('beforeend', '<button type="button" class="primary" id="zz-theme-probe">Probe</button>'));
    await expectCharcoalPill(page.locator('#zz-theme-probe'), 'Verification');
  }
  await link(page, 'dhashu://stats');
  await expectCharcoalPill(page.locator('main button.primary', {hasText: 'Save changes'}).first(), 'Stats');
});

test('admin sign-in: the Sign in button is a charcoal pill with white text (AA)', async ({page}) => {
  const base = new URL('../../admin_dashboard/', import.meta.url);
  await page.route(/\/admin-preview(\?.*)?$/, (r) => r.fulfill({contentType: 'text/html', body: readFileSync(new URL('templates/dashboard.html', base), 'utf8')}));
  await page.route(/\/static\//, (r) => {
    const name = new URL(r.request().url()).pathname.replace('/static/', '');
    const type = name.endsWith('.js') ? 'text/javascript' : name.endsWith('.css') ? 'text/css' : name.endsWith('.svg') ? 'image/svg+xml' : name.endsWith('.png') ? 'image/png' : 'font/ttf';
    return r.fulfill({contentType: type, body: readFileSync(new URL('static/' + name, base))});
  });
  await page.route(/\/api\//, (r) => r.fulfill({status: 401, json: {error: 'Sign in again.'}}));
  await page.goto('/admin-preview');
  await expect(page.locator('#login')).toBeVisible();
  await expectCharcoalPill(page.locator('#login button[type="submit"], #login .login-submit').first(), 'Admin sign-in');
});
