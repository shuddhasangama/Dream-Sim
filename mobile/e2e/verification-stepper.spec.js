// payments-verify Part B: the one verification stepper at 320/375/414 px. Five steps in order,
// one status each (Done / In progress / Needs attention / Locked / To do, each with its own SVG icon), one plain
// sentence, no double numbering, no developer text, age (never the date of birth), the face
// retry with tips, "Try again tomorrow", and the DigiLocker return that updates on its own.
// bgv-results 6b (owner, 2 Dec redesign; deliberately changed): "To do" is now "Your turn" for the current step, "Locked" is "Not started", "In progress" is "Working…" or "Waiting for our team".
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const SHOTS = '../dev-reports/payments-verify/screens/';
const PATCH = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, method, ...rest) => {
    const o = window.__override || {};
    if (method === 'POST' && /\\/verification\\/digilocker\\/sessions\\/[^/]+\\/complete$/.test(path)) {
      window.__retrieved = (window.__retrieved || 0) + 1;
      window.__override['/api/v1/verification/digilocker'] = window.__afterReturn;
      return {status: 200, data: {data: {}, error: null}};
    }
    if (method === 'GET' && Object.prototype.hasOwnProperty.call(o, path)) return {status: 200, data: {data: o[path], error: null}};
    return base(path, method, ...rest);
  };
}`;
const identity = {name: 'Test Member', age: 31, dob: '1995-01-01', age_as_of: '2026-11-30', document_address: 'Test address', age_source: 'aadhaar'};
const dl = (session, extra = {}) => ({enabled: true, environment: 'preproduction', consent_version: 'v3', consent_text: 'I agree to share.', cooldown_minutes: 30, provider_issue: {}, attempts_left: 4, daily_link_limit: 5, session, ...extra});
const PAID = {required: true, enabled: true, can_begin: true, flow: 'checkout', state: 'paid', amount: 199900, currency: 'INR', label: 'Verification', unlocks: 'x', test_payment: true, links: {refund_policy: '/refund-policy'}};
const UNPAID = {...PAID, can_begin: false, state: 'not_paid'};
const face = (state, extra = {}) => ({operation: 'liveness_secure', enabled: true, state, reference_ready: true, consent_version: 'hosted-liveness-aadhaar-v1', message: 'Working.',
  tips: ['Find good, even light.', 'Hold the phone at eye level.', 'Remove glasses or a mask.'], retry_limit: 3, ...extra});

const CASES = [
  {name: 'not paid: payment is next, everything else locked', overrides: {'/api/v1/verification/payment': UNPAID, '/api/v1/verification/digilocker': dl(null)},
    check: async (page) => {
      await expect(page.locator('.verify-step[data-step="payment"]')).toContainText('Your turn');
      await expect(page.locator('.verify-step.is-locked')).toHaveCount(4);
      await expect(page.locator('#verification-pay')).toContainText('Test payment');
    }},
  {name: 'paid: DigiLocker is next with tries left', overrides: {'/api/v1/verification/payment': PAID, '/api/v1/verification/digilocker': dl(null)},
    check: async (page) => {
      await expect(page.locator('.verify-step[data-step="payment"]')).toContainText('Done');
      await expect(page.locator('.verify-step[data-step="digilocker"]')).toContainText('Your turn');
      await expect(page.locator('[data-step-go=face]')).toHaveAttribute('aria-disabled','true');
    }},
  {name: 'face did not match: tips first, then Try again', overrides: {'/api/v1/verification/payment': PAID, '/api/v1/verification/digilocker': dl({id: 's1', state: 'complete', identity, reference_photo_available: true}),
    '/api/v1/profile/liveness': face('not_matched', {can_retry: true, retries_left: 2})},
    check: async (page) => {
      await expect(page.locator('.verify-step[data-step="face"]')).toContainText('Needs attention');
      const fold = page.locator('#verification-face');
      if (!(await fold.evaluate((d) => d.open))) await fold.locator('summary').click();
      await expect(fold.locator('.face-retry')).toContainText('Before you try again');
      await expect(fold.locator('.face-retry')).toContainText('2 of 3 tries left today');
      await expect(fold.locator('#face-retry')).toBeVisible();
    }},
  {name: 'face retries used: Try again tomorrow with the time', overrides: {'/api/v1/verification/payment': PAID, '/api/v1/verification/digilocker': dl({id: 's1', state: 'complete', identity, reference_photo_available: true}),
    '/api/v1/profile/liveness': face('not_matched', {can_retry: false, retries_left: 0, retry_after: new Date(Date.now() + 8 * 3600e3).toISOString()})},
    check: async (page) => {
      const fold = page.locator('#verification-face');
      if (!(await fold.evaluate((d) => d.open))) await fold.locator('summary').click();
      await expect(fold).toContainText('Try again tomorrow.');
      await expect(fold.locator('#face-retry')).toHaveCount(0);
    }},
  {name: 'identity received: age verified from Aadhaar, never the date of birth', overrides: {'/api/v1/verification/payment': PAID, '/api/v1/verification/digilocker': dl({id: 's1', state: 'complete', identity, reference_photo_available: true}),
    '/api/v1/profile/liveness': face('matched')},
    check: async (page) => {
      await expect(page.locator('#verification-details')).toContainText('31 · Verified from Aadhaar');   // verify-screen-reorg: the identity rows live in View document details
      await expect(page.locator('main.container')).not.toContainText('1995-01-01');
      await expect(page.locator('.verify-step[data-step="face"]')).toContainText('Done');
    }},
];

async function open(page, overrides, extra = {}) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response, body: source + PATCH});
  });
  await page.addInitScript(({overrides, extra}) => { window.__override = overrides; Object.assign(window, extra); }, {overrides, extra});
  await page.goto('/');
  await signInMember(page);
  await expect(page.locator('[data-ring]').first()).toBeVisible();
}
const link = (page, url) => page.evaluate((u) => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: u})), url);

for (const width of [320, 375, 414]) {
  test.describe(`verification stepper at ${width} px`, () => {
    test.use({viewport: {width, height: 760}});
    for (const [i, c] of CASES.entries()) {
      test(c.name, async ({page}) => {
        await open(page, c.overrides);
        await link(page, 'dhashu://verify');
        await expect(page.getByRole('heading', {name: 'Your verification'})).toBeVisible();
        const names = await page.locator('.verify-step > details > summary > .verify-fold-title, .verify-lock > span:first-child').evaluateAll((els) => els.map((e) => e.childNodes[0].textContent.trim()));
        expect(names).toEqual(['Payment', 'DigiLocker (Aadhaar)', 'Live face check', 'Your avatar', 'Background checks']);
        for (const step of await page.locator('.verify-step').all()) expect(await step.locator(':scope > details > summary > .bgv-badge, :scope > .verify-lock').count()).toBe(1);   // one status each
        await c.check(page);
        const text = await page.locator('main.container').innerText();
        expect(text).not.toMatch(/(\d)\.\s*\1\./);                                  // no "4. 4."
        expect(text).not.toMatch(/Sandbox|Overall account approval is separate|Support review/);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
        const buttons = await page.locator('main button:visible').evaluateAll((els) => els.map((b) => { const r = b.getBoundingClientRect(); return {l: r.left, r: r.right}; }));
        for (const b of buttons) { expect(b.l).toBeGreaterThanOrEqual(-1); expect(b.r).toBeLessThanOrEqual(width + 1); }
        await page.screenshot({path: `${SHOTS}stepper-${i + 1}-${width}.png`, fullPage: true});
      });
    }

    test('back from DigiLocker after Cancel: the step updates on its own and offers Try again', async ({page}) => {
      const waiting = dl({id: 's1', state: 'awaiting_consent', consent_url: 'https://api.digitallocker.gov.in/x', expires_at: new Date(Date.now() + 9e5).toISOString()});
      const cancelled = dl({id: 's1', state: 'not_confirmed', cooling_down: false, can_restart: true}, {attempts_left: 3});
      await open(page, {'/api/v1/verification/payment': PAID, '/api/v1/verification/digilocker': waiting}, {__afterReturn: cancelled});
      await link(page, 'dhashu://verify/digilocker');
      await expect(page.getByRole('heading', {name: 'Your verification'})).toBeVisible();
      await expect(page.getByText(/cancelled or not finished/).first()).toBeVisible();
      await expect(page.locator('#digilocker-start button[type="submit"]')).toHaveText('Try again');
      await expect(page.getByText('3 of 5 DigiLocker tries left today')).toBeVisible();
      expect(await page.evaluate(() => window.__retrieved)).toBe(1);               // asked the server exactly once
      await page.screenshot({path: `${SHOTS}digilocker-cancel-return-${width}.png`, fullPage: true});
    });
  });
}
