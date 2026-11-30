// security Part 6: every sign-in and payment state has a clear, kind, themed message with one
// action and no stuck spinner, at 320/375/414 px. The preview API is patched per test to
// answer exactly what the server sends for that state (no real service is called).
import {test, expect} from '@playwright/test';
import {MEMBER_PHONE, MEMBER_PASSWORD} from './fixtures/auth.js';

const SHOTS = '../dev-reports/security/screens/';
const PATCH = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, method, ...rest) => {
    const fail = (window.__fail || {})[path];
    if (fail) return {status: fail.status, data: {data: null, error: {code: fail.code, message: fail.message}}};
    return base(path, method, ...rest);
  };
}`;
const LOGIN = '/api/v1/auth/password/login';
const STATES = [
  {name: 'rate limited (wait shown)', fail: {status: 429, code: 'rate_limited', message: 'Please wait 15 minutes before trying again.'}, text: /Please wait 15 minutes/},
  {name: 'locked after repeated failures', fail: {status: 429, code: 'login_locked', message: 'Too many tries. Please wait 15 minutes, or sign in with a code instead.'}, text: /Too many tries\. Please wait 15 minutes/},
  {name: 'wrong password or no account (same words)', fail: {status: 400, code: 'invalid_credentials', message: 'Phone number or password was not accepted. Use a code to set or reset your password.'}, text: /not accepted/},
  {name: 'service unavailable', fail: {status: 503, code: 'maintenance', message: 'x'}, text: /./},
];

async function open(page, fail) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response, body: source + PATCH});
  });
  await page.addInitScript((f) => { window.__fail = f; }, fail);
  await page.goto('/');
}

for (const width of [320, 375, 414]) {
  test.describe(`security states at ${width} px`, () => {
    test.use({viewport: {width, height: 760}});
    for (const [i, s] of STATES.entries()) {
      test(`sign-in: ${s.name}`, async ({page}) => {
        await open(page, {[LOGIN]: s.fail});
        await page.getByLabel('Phone number', {exact: true}).fill(MEMBER_PHONE);
        await page.getByLabel('Password', {exact: true}).fill(MEMBER_PASSWORD);
        await page.getByRole('button', {name: 'Sign in', exact: true}).click();
        const alert = page.locator('[role="alert"]').first();
        await expect(alert).toBeVisible();
        await expect(alert).toContainText(s.text);
        await expect(alert).not.toContainText(/Traceback|undefined|\[object Object\]|login_locked|rate_limited/);
        await expect(page.locator('.busy-bar:visible')).toHaveCount(0);                     // no stuck loader
        await expect(page.getByRole('button', {name: 'Sign in', exact: true})).toBeEnabled();   // one clear next step
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
        await page.screenshot({path: `${SHOTS}signin-${i + 1}-${width}.png`, fullPage: true});
      });
    }

    test('signed in: an expired session returns to sign-in with a calm message', async ({page}) => {
      await open(page, {});
      await page.getByLabel('Phone number', {exact: true}).fill(MEMBER_PHONE);
      await page.getByLabel('Password', {exact: true}).fill(MEMBER_PASSWORD);
      await page.getByRole('button', {name: 'Sign in', exact: true}).click();
      await expect(page.locator('[data-ring]').first()).toBeVisible();
      await page.evaluate(() => { window.__fail = {'/api/v1/payments/history': {status: 401, code: 'session_expired', message: 'Sign in again.'}}; });
      await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://settings'})));
      await page.locator('#settings-payments').click();
      await expect(page.getByLabel('Phone number', {exact: true})).toBeVisible();
      await expect(page.locator('#app')).toContainText(/sign in/i);
      await expect(page.locator('.busy-bar:visible')).toHaveCount(0);
    });
  });
}
