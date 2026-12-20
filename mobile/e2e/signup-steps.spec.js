// signup-pay (owner request, 1 Dec): the sign-up progress numbers are tappable, and so is the
// Verification stepper. A reached step opens with its saved answers; the current step is marked
// and does nothing; a step not reached yet is locked ("Finish this step first"). Unsaved edits ask
// "Leave without saving?" first. 44 px targets, aria-current / aria-disabled, keyboard works.
import {test, expect} from '@playwright/test';
import {signUpWithCode} from './fixtures/auth.js';

const step = (page, n) => page.locator(`[data-signup-go="${n}"]`);
async function start(page) {
  await page.goto('/');
  await page.getByRole('button', {name: 'Sign up', exact: true}).click();
  await signUpWithCode(page);
  await expect(page.getByRole('heading', {name: 'Step 1 of 4 · Vision'})).toBeVisible();
}
async function toStats(page) {
  await page.getByRole('button', {name: 'Family', exact: true}).click();
  await page.getByRole('button', {name: 'Continue to Stats'}).click();
  await expect(page.getByRole('heading', {name: 'Step 2 of 4 · Stats'})).toBeVisible();
}

for (const width of [320, 375, 414]) {
  test.describe(`sign-up steps at ${width} px`, () => {
    test.use({viewport: {width, height: 760}});

    test('current step is marked, steps ahead are locked, every number is a 44 px target', async ({page}) => {
      await start(page);
      await expect(step(page, 0)).toHaveAttribute('aria-current', 'step');
      for (const n of [1, 2, 3]) await expect(step(page, n)).toHaveAttribute('aria-disabled', 'true');
      for (const n of [0, 1, 2, 3]) expect((await step(page, n).boundingBox()).height).toBeGreaterThanOrEqual(44);
      await step(page, 0).click();                                                     // current: nothing happens
      await expect(page.getByRole('heading', {name: 'Step 1 of 4 · Vision'})).toBeVisible();
      await step(page, 2).click({force: true});                                        // locked ahead (aria-disabled still takes the tap)
      await expect(page.locator('.signup-step-note')).toHaveText('Finish this step first.');
      await expect(page.getByRole('heading', {name: 'Step 1 of 4 · Vision'})).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    });

    test('a completed step opens with its saved answers, by tap and by keyboard', async ({page}) => {
      await start(page);
      await toStats(page);
      await expect(step(page, 0).locator('svg.icon-check')).toHaveCount(1);   // owner icon rule (1 Dec; deliberately changed): our SVG icon + the word, never emoji.
      await step(page, 0).click();
      await expect(page.getByRole('heading', {name: 'Step 1 of 4 · Vision'})).toBeVisible();
      await expect(page.locator('[data-signup-plan][aria-pressed=true]')).toContainText('Family');   // saved answer kept
      await step(page, 1).focus();                                                     // reached before: open
      await page.keyboard.press('Enter');
      await expect(page.getByRole('heading', {name: 'Step 2 of 4 · Stats'})).toBeVisible();
    });

    test('unsaved changes ask "Leave without saving?" before switching', async ({page}) => {
      await start(page);
      await toStats(page);
      await page.locator('input[name="weight_kg"]').fill('68');
      await step(page, 0).click();
      const sheet = page.getByRole('alertdialog').filter({hasText: 'Leave without saving?'});
      await expect(sheet).toBeVisible();
      await sheet.getByRole('button', {name: 'Keep editing'}).click();
      await expect(page.getByRole('heading', {name: 'Step 2 of 4 · Stats'})).toBeVisible();
      await expect(page.locator('input[name="weight_kg"]')).toHaveValue('68');
      await step(page, 0).click();
      await page.getByRole('alertdialog').filter({hasText: 'Leave without saving?'}).getByRole('button', {name: 'Leave'}).click();
      await expect(page.getByRole('heading', {name: 'Step 1 of 4 · Vision'})).toBeVisible();
    });

    test('Verification stepper: a step scrolls to and opens its card; a locked step says why', async ({page},info) => {
      await start(page);
      await page.getByRole('button', {name: 'Go to identity & background checks'}).click();
      await expect(page.getByRole('heading', {name: 'Step 4 of 4 · Verification'})).toBeVisible();
      const summary=page.locator('#verification-steps > summary');
      await expect(summary).toContainText('1 of 5 steps done');
      await expect(page.locator('.verify-steps')).toBeHidden();
      await expect(page.locator('[data-here-go=digilocker]')).toBeVisible();
      await expect(page.locator('[data-step-card=digilocker]')).toBeVisible();
      await page.locator('.verify-group').screenshot({path:info.outputPath('steps-'+width+'.png'),animations:'disabled',style:'.brandbar{visibility:hidden!important}'});
      await summary.click();
      await expect(page.locator('.verify-steps')).toBeVisible();
      await summary.click();
      await expect(page.locator('.verify-steps')).toBeHidden();
      await summary.click();
      const btn = (key) => page.locator(`[data-step-go="${key}"]`);
      for (const key of ['payment', 'digilocker', 'face', 'avatar', 'checks']) expect((await btn(key).boundingBox()).height).toBeGreaterThanOrEqual(44);
      await expect(btn('face')).toHaveAttribute('aria-disabled', 'true');
      // aria-disabled steps intentionally explain their prerequisite on a tap.
      // A forced click skips stability checks: wait for layout before targeting it.
      await btn('face').scrollIntoViewIfNeeded();
      await btn('face').click({force: true});
      await expect(page.locator('#verify-step-note')).toHaveText('Live face check is locked. Opens after DigiLocker.');
      await btn('digilocker').click();
      await expect(page.locator('[data-step-card="digilocker"]')).toBeInViewport();
      await expect(page.locator('#verify-step-note')).toHaveText('');
      await page.evaluate(() => window.scrollTo(0, 0));
      await btn('payment').click();
      const paid=page.locator('details[data-step-card="payment"]');
      await expect(paid).toHaveAttribute('open','');
      await expect(paid).toBeInViewport();
      await expect(paid.locator(':scope > summary')).toContainText('Done');
      await expect(page.locator('#verify-step-note')).toHaveText('');
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    });
  });
}
