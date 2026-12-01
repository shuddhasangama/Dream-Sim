// payments-verify Part A: every pay state has a clear, themed screen with one action, at
// 320/375/414 px, and the redirect after a result goes back to where the member came from.
// The preview API answers payments (no gateway is ever called); window.__payPreview sets the
// server state a test wants to see. Screenshots go to dev-reports (local only, synthetic data).
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const SHOTS = '../dev-reports/payments-verify/screens/';
const PAID_OVERRIDE = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, method, ...rest) => {
    const o = window.__override || {};
    if (method === 'GET' && Object.prototype.hasOwnProperty.call(o, path)) return {status: 200, data: {data: o[path], error: null}};
    return base(path, method, ...rest);
  };
}`;
const VERIFY_PAYMENT = {required: true, enabled: true, can_begin: false, flow: 'checkout', state: 'not_paid', amount: 199900, currency: 'INR',
  label: 'Verification', unlocks: 'Opens DigiLocker, the live face check and your background checks.', test_payment: true, mode: 'test', links: {refund_policy: '/refund-policy'}};

async function start(page, overrides = {}, preview = {}) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response, body: source + PAID_OVERRIDE});
  });
  await page.addInitScript(({overrides, preview}) => { window.__override = overrides; Object.assign(window, preview); }, {overrides, preview});
  await page.goto('/');
  await signInMember(page);
  await expect(page.locator('[data-ring]').first()).toBeVisible();
}
const link = (page, url) => page.evaluate((u) => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: u})), url);
async function noOverflow(page, width) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const boxes = await page.locator('main button:visible, main a:visible').evaluateAll((els) => els.map((b) => { const r = b.getBoundingClientRect(); return {l: r.left, r: r.right, h: r.height, t: b.textContent.trim()}; }));
  for (const b of boxes) { expect(b.l).toBeGreaterThanOrEqual(-1); expect(b.r).toBeLessThanOrEqual(width + 1); }
  for (const b of boxes.filter((x) => /^(Pay|Try again|Continue|Back|Open Guru|View receipt|Cancel Guru|Renew|Subscribe)/.test(x.t))) expect(b.h).toBeGreaterThanOrEqual(44);
}
async function openPay(page) {
  await link(page, 'dhashu://verify');
  await expect(page.getByRole('heading', {name: 'Your verification'})).toBeVisible();
  await page.locator('#verification-pay .pay-open').click();
  await expect(page.locator('#pay-title')).toHaveText('Verification');
}

for (const width of [320, 375, 414]) {
  test.describe(`payments at ${width} px`, () => {
    test.use({viewport: {width, height: 760}});

    test('before paying: price, what it unlocks, Test payment label and the policy link', async ({page}) => {
      await start(page, {'/api/v1/verification/payment': VERIFY_PAYMENT});
      await link(page, 'dhashu://verify');
      const card = page.locator('#verification-pay');
      await expect(card).toContainText('₹1,999');
      await expect(card).toContainText('Test payment');
      await expect(card).toContainText('Opens DigiLocker');
      await expect(card.getByText('Refund & cancellation policy')).toBeVisible();
      await page.locator('#verification-pay .pay-open').click();
      await expect(page.locator('.pay-screen')).toContainText('Pay ₹1,999');
      await expect(page.locator('.pay-screen')).toContainText('never sees your card');
      await noOverflow(page, width);
      await page.screenshot({path: `${SHOTS}pay-before-${width}.png`, fullPage: true});
    });

    test('Paying… then Paid with receipt, and Continue goes back to Verification', async ({page, context}) => {
      context.on('page', (p) => p.close().catch(() => {}));            // the hosted checkout popup (preview: nothing real)
      await start(page, {'/api/v1/verification/payment': VERIFY_PAYMENT});
      await openPay(page);
      await page.locator('#pay-start').click();
      await expect(page.getByText('Paying…')).toBeVisible();
      await expect(page.locator('.busy-bar:visible')).toHaveCount(0);   // one loader: the state text, no bar or spinner left running
      await page.screenshot({path: `${SHOTS}pay-paying-${width}.png`, fullPage: true});
      await page.evaluate(() => { window.__payPreview.verification = 'paid'; });
      await link(page, 'dhashu://pay/return?purchase=' + 'a'.repeat(32));
      // owner icon rule (1 Dec; deliberately changed): our SVG icon + the word, never emoji.
      await expect(page.locator('#pay-result-title')).toHaveText('Paid');
      await expect(page.locator('#pay-result-title svg.icon-success')).toHaveCount(1);
      await expect(page.getByRole('button', {name: 'View receipt'})).toBeVisible();
      await noOverflow(page, width);
      await page.screenshot({path: `${SHOTS}pay-paid-${width}.png`, fullPage: true});
      await page.getByRole('button', {name: 'Continue verification'}).click();
      await expect(page.getByRole('heading', {name: 'Your verification'})).toBeVisible();
    });

    for (const [state, text, action] of [
      ['failed', 'Payment did not go through', 'Try again'], ['cancelled', 'Payment cancelled', 'Try again'],
      ['pending', 'Confirming your payment', 'Check again'], ['waiting_for_match', 'Waiting for your match', 'Continue verification'],
      ['already_paid', 'Already paid', 'Continue verification'], ['unavailable', 'Payments are not open yet', 'Back']]) {
      test(`state: ${state} has one clear message and one action`, async ({page}) => {
        await start(page, {'/api/v1/verification/payment': VERIFY_PAYMENT}, {__payPreview: {verification: state}});
        await openPay(page);
        await expect(page.locator('main.container')).toContainText(text);
        await expect(page.locator('main.container').getByRole('button', {name: action, exact: true})).toBeVisible();
        await noOverflow(page, width);
        await page.screenshot({path: `${SHOTS}pay-${state}-${width}.png`, fullPage: true});
      });
    }

    test('Settings › Payments: history with Test label, receipt, Guru cancel with a confirm sheet', async ({page}) => {
      const history = [{id: 'a'.repeat(32), product: 'verification', label: 'Verification', amount: 199900, currency: 'INR', date: 1796000000, status: 'paid', status_label: 'Paid', test_payment: true, receipt: true}];
      const guru = {required: true, state: 'active', locked: false, next_renewal: 1798600000, paid_until: 1798600000, purchase_id: 'c'.repeat(32), test_payment: true};
      await start(page, {}, {__payHistory: history, __guruAccess: guru});
      await link(page, 'dhashu://settings');
      await page.locator('#settings-payments').click();
      await expect(page.locator('#payments-title')).toHaveText('Payments');
      await expect(page.locator('.pay-history')).toContainText('Verification');
      await expect(page.locator('.pay-history')).toContainText('Test');
      await expect(page.locator('main.container')).toContainText('Active · renews on');
      await page.locator('[data-receipt]').first().click();
      await expect(page.locator('#receipt-title')).toContainText('DS-');
      await expect(page.locator('#pay-receipt-card')).toContainText('Not a tax invoice');
      await noOverflow(page, width);
      await page.screenshot({path: `${SHOTS}settings-payments-${width}.png`, fullPage: true});
      await page.locator('#guru-cancel').click();
      await expect(page.getByRole('alertdialog')).toContainText('Cancel Guru?');
      await page.getByRole('alertdialog').getByRole('button', {name: 'Cancel Guru'}).click();
      await expect(page.locator('main.container')).toContainText('Cancelled · Guru stays open until');
    });
  });
}
