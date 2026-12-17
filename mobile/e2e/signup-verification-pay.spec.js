// signup-pay (production bug, 1 Dec): in sign-up step 4 (Verification), "Pay ₹1,999" and the
// "Refund & cancellation policy" link did nothing, because sign-up gave the Verification screen a
// ctx without navigateTo/payments. These tests reach step 4 THROUGH the sign-up flow (the old
// specs opened Verification from the main navigation, where every helper exists).
// The preview API answers payments (no gateway is called); window.__payPreview sets the result.
// window.open is recorded: on the web build the in-app browser (@capacitor/browser) opens there.
// bgv-results 6b (owner, 2 Dec redesign; deliberately changed): "To do" is now "Your turn" for the current step, "Locked" is "Not started", "In progress" is "Working…" or "Waiting for our team".
import {test, expect} from '@playwright/test';
import {signUpWithCode} from './fixtures/auth.js';
import {patchPreview} from './fixtures/payPreview.js';

const SHOTS = '../dev-reports/signup-pay/';
const link = (page, url) => page.evaluate((u) => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: u})), url);
const opened = (page) => page.evaluate(() => window.__opened.slice());

// Sign up as a new member and reach step 4 through the sign-up flow itself.
export async function toVerificationStep(page) {
  await page.goto('/');
  await page.getByRole('button', {name: 'Sign up', exact: true}).click();
  await signUpWithCode(page);
  await expect(page.getByRole('heading', {name: 'Step 1 of 4 · Vision'})).toBeVisible();
  await page.getByRole('button', {name: 'Go to identity & background checks'}).click();
  await expect(page.getByRole('heading', {name: 'Step 4 of 4 · Verification'})).toBeVisible();
}
async function inSignup(page) {
  await expect(page.locator('.signup-intro')).toBeVisible();
  await expect(page.getByRole('heading', {name: 'Step 4 of 4 · Verification'})).toBeVisible();
  await expect(page.locator('.p-tabbar')).toHaveCount(0);          // never Home or the tab bar mid sign-up
  await expect(page.locator('[data-ring]')).toHaveCount(0);
}
async function openPay(page) {
  const card = page.locator('#verification-pay');
  await expect(card).toContainText('₹1,999');
  await card.getByRole('button', {name: 'Pay ₹1,999'}).click();
  await expect(page.locator('.pay-screen')).toBeVisible();
  await expect(page.locator('.pay-screen .pay-chip')).toHaveText('Test payment');
  await inSignup(page);
}

for (const width of [320, 375, 414]) {
  test.describe(`sign-up verification pay at ${width} px`, () => {
    test.use({viewport: {width, height: 760}});

    test('Pay ₹1,999 opens the pay screen inside sign-up; paid returns to step 4 with Payment Done and DigiLocker next', async ({page}) => {
      await patchPreview(page);
      await toVerificationStep(page);
      await expect(page.locator('.verify-step[data-step="payment"]')).toContainText('Your turn');
      await expect(page.locator('.verify-step[data-step="digilocker"]')).toContainText('Not started');
      await openPay(page);
      await page.screenshot({path: `${SHOTS}signup-pay-screen-${width}.png`, fullPage: true});
      await page.locator('#pay-start').click();
      await expect(page.getByText('Paying…')).toBeVisible();
      expect((await opened(page)).some((u) => u.includes('/pay/checkout/'))).toBe(true);   // hosted checkout in the in-app browser
      await page.evaluate(() => { window.__payPreview.verification = 'paid'; });
      await link(page, 'dhashu://pay/return?purchase=' + 'a'.repeat(32));
      await inSignup(page);
      await expect(page.locator('.verify-step[data-step="payment"]')).toContainText('Done');
      await expect(page.locator('.verify-step[data-step="digilocker"]')).toContainText('Your turn');
      // dec3 phone fixes C (deliberately changed): the duplicate "Next:" line is gone; the step's own row says it.
      await expect(page.locator('.verify-step[data-step="digilocker"]')).toContainText('Share your Aadhaar details and photo from DigiLocker.');
      await expect(page.locator('#verification-pay')).toHaveCount(0);
      await page.screenshot({path: `${SHOTS}signup-paid-step4-${width}.png`, fullPage: true});
    });

    for (const [result, shown] of [['cancelled', 'Payment cancelled'], ['failed', 'Payment did not go through']]) {
      test(`checkout ${result}: back on step 4 with "${shown}" and Try again`, async ({page}) => {
        await patchPreview(page);
        await toVerificationStep(page);
        await openPay(page);
        await page.locator('#pay-start').click();
        await expect(page.getByText('Paying…')).toBeVisible();
        if (result === 'failed') await page.evaluate(() => { window.__payPreview.verification = 'failed'; });
        await link(page, 'dhashu://pay/return');
        await inSignup(page);
        await expect(page.locator('#verification-pay')).toContainText(shown);
        await expect(page.locator('#verification-pay').getByRole('button', {name: 'Try again'})).toBeVisible();
        await expect(page.locator('.verify-step[data-step="payment"]')).not.toContainText('Done');
      });
    }

    test('already paid: the pay button returns to step 4 with Payment Done (no second charge)', async ({page}) => {
      await patchPreview(page);
      await toVerificationStep(page);
      await openPay(page);
      await page.evaluate(() => { window.__payPreview.verification = 'already_paid'; });
      await page.locator('#pay-start').click();
      await inSignup(page);
      await expect(page.locator('.verify-step[data-step="payment"]')).toContainText('Done');
    });

    test('Back from the pay screen returns to sign-up step 4', async ({page}) => {
      await patchPreview(page);
      await toVerificationStep(page);
      await openPay(page);
      await page.getByRole('button', {name: 'Back to verification'}).click();
      await inSignup(page);
      await expect(page.locator('#verification-pay')).toBeVisible();
      await expect(page.locator('.pay-screen')).toHaveCount(0);
    });

    test('Refund policy, Terms and Privacy open in the in-app browser from sign-up', async ({page}) => {
      await patchPreview(page);
      await toVerificationStep(page);
      await page.locator('#verification-pay').getByText('Refund & cancellation policy').click();
      await expect.poll(async () => (await opened(page)).some((u) => u.endsWith('/refund-policy'))).toBe(true);
      await page.locator('#verification-pay').getByRole('link', {name: 'Terms'}).click();
      await expect.poll(async () => (await opened(page)).some((u) => u.endsWith('/terms'))).toBe(true);
      await openPay(page);
      await page.locator('.pay-screen').getByText('Refund & cancellation policy').click();
      await expect.poll(async () => (await opened(page)).filter((u) => u.endsWith('/refund-policy')).length).toBe(2);
      await page.locator('.pay-screen').getByRole('link', {name: 'Privacy'}).click();
      await expect.poll(async () => (await opened(page)).some((u) => u.endsWith('/privacy'))).toBe(true);
      await inSignup(page);
    });

    test('back from DigiLocker during sign-up stays on sign-up step 4', async ({page}) => {
      await patchPreview(page);
      await toVerificationStep(page);
      await link(page, 'dhashu://verify/digilocker?state=done');
      await inSignup(page);
    });
  });
}
