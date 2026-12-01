// full-journey (sections 6-7): a screenshot of every main screen and sign-up step at 375 px for the
// final report (dev-reports/final/screens/<SHOT>-app-<screen>-375.png). SHOT=before is run once on
// the original app source for the before/after pairs. Synthetic preview data only.
import {test, expect} from '@playwright/test';
import {signUpWithCode, signInMember} from './fixtures/auth.js';

test.use({viewport: {width: 375, height: 812}});
const SHOTS = '../dev-reports/final/screens/';
const tag = process.env.SHOT || 'after';
const link = (page, url) => page.evaluate((u) => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: u})), url);
async function shot(page, name) {
  await page.waitForFunction(() => !document.querySelector('[data-skeleton]'), null, {timeout: 6000}).catch(() => {});
  await page.waitForTimeout(350);
  await page.screenshot({path: `${SHOTS}${tag}-app-${name}-375.png`, fullPage: true});
}

test('sign-up steps', async ({page}) => {
  await page.goto('/');
  await shot(page, 'signin');
  await page.getByRole('button', {name: 'Sign up', exact: true}).click();
  await signUpWithCode(page);
  await expect(page.getByRole('heading', {name: 'Step 1 of 4 · Vision'})).toBeVisible();
  await shot(page, 'signup-1-vision');
  await page.getByRole('button', {name: 'Family', exact: true}).click();
  await page.getByRole('button', {name: 'Continue to Stats'}).click();
  await shot(page, 'signup-2-stats');
  await page.getByRole('button', {name: 'Continue to Chemistry'}).click();
  await shot(page, 'signup-3-chemistry');
  await page.getByRole('button', {name: 'Continue to Verification'}).click();
  await shot(page, 'signup-4-verification');
});

test('main screens', async ({page}) => {
  await page.goto('/');
  await signInMember(page);
  await page.locator('[data-ring]').first().waitFor();
  await shot(page, 'home');
  for (const key of ['reach', 'week', 'guru', 'stats', 'chemistry', 'verify', 'settings']) {
    await link(page, 'dhashu://' + key);
    await shot(page, key);
  }
});
