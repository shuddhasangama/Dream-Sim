// bug-setup + vis-about (Dec): "About you" asks for the required basics first (age, gender, city),
// keeps everything optional in one "Optional" section with "Set up later", blocks only on the
// required fields with the error next to each field and a summary above Save (focus on the first
// error, typed values kept), and never loses answers: unsaved typing survives an app close
// (a device-only draft), and saved answers are there when the member goes Back.
import {test, expect} from '@playwright/test';
import {signUpWithCode} from './fixtures/auth.js';
import {shotPath} from './fixtures/shots.js';

test.use({viewport: {width: 375, height: 812}});

async function toStats(page) {
  await page.goto('/?modern=1');   // the modern sign-up real members get (preview opt-in)
  await page.getByRole('button', {name: 'Sign up', exact: true}).click();
  await signUpWithCode(page);
  await expect(page.getByRole('heading', {name: 'Step 1 of 4 · Vision'})).toBeVisible();
  await page.getByRole('button', {name: 'Family', exact: true}).click();
  await page.getByRole('button', {name: 'Continue to Stats'}).click();
  await expect(page.getByRole('heading', {name: 'Step 2 of 4 · Stats'})).toBeVisible();
}
const form = (page) => page.locator('#signup-stats-modern');

test('required basics come first; five collapsed groups with health inside Lifestyle', async ({page}) => {
  await toStats(page);
  await expect(page.locator('[data-explainer=how-stats] ~ .signup-stats-modern')).toHaveCount(1);
  const basics = form(page).locator('fieldset').first();
  await expect(basics.locator('legend')).toHaveText('Basics · required');
  for (const name of ['age', 'gender', 'city']) await expect(basics.locator(`[name="${name}"]`)).toHaveCount(1);
  const toggle = form(page).locator('.is-basics > summary');
  await expect(basics).toBeHidden();
  await toggle.click();
  await expect(basics).toBeVisible();
  await toggle.click();
  await expect(basics).toBeHidden();
  await expect(form(page).locator(':scope > details')).toHaveCount(5);
  await expect(form(page).locator('#signup-lifestyle #signup-health')).toHaveCount(1);
  await expect(form(page).locator('#date-preferences-later')).toHaveText('Set up later');
  for(const id of ['signup-date-preferences','signup-work','signup-background','signup-lifestyle','signup-health']) {
    if(id==='signup-health')await form(page).locator('#signup-lifestyle > summary').click();
    const section = form(page).locator('#'+id);
    const body = section.locator('> .form-section-body');
    await expect(body).toBeHidden();
    const toggle = section.locator('> summary');
    await toggle.click();
    await expect(body).toBeVisible();
    await toggle.click();
    await expect(body).toBeHidden();
  }
  await page.screenshot({path: shotPath('about-you-375.png'), fullPage: true});
});

test('the required fields block with the error next to each field, a summary above Save and focus on the first', async ({page}) => {
  // The shared form behaviour (ui/forms.js): inline error under each field, a summary above the
  // main button, focus on the first error, typed values kept.
  // ci-73: and the page then stays still. The error handler used to re-run itself forever
  // (checkValidity() fires "invalid" again), focusing and scrolling back to the first error over
  // and over, so Save could not be tapped (CI #73 timed out on the second Save).
  await page.addInitScript(() => {
    window.__scrolls = 0;
    const scroll = Element.prototype.scrollIntoView;
    Element.prototype.scrollIntoView = function (...args) { window.__scrolls++; return scroll.apply(this, args); };
  });
  await toStats(page);
  await page.locator('#signup-basics > summary').click();
  await form(page).locator('[name="age"]').selectOption('');
  await form(page).getByRole('button', {name: 'Save and continue'}).click();
  for (const key of ['age', 'gender', 'city']) {
    await expect(form(page).locator(`[name="${key}"]`)).toHaveAttribute('aria-invalid', 'true');
    await expect(form(page).locator(`[data-live-for="${key}"]`)).toHaveText('This is required.');
  }
  const summary = form(page).locator('.form-error-summary');
  await expect(summary).toHaveText('Please fix 3 fields above.');
  expect(await page.evaluate(() => {                                         // above Save, outside any closed section
    const box = document.querySelector('#signup-stats-modern .form-error-summary');
    const save = [...document.querySelectorAll('#signup-stats-modern button[type=submit]')].pop();
    return !!box && !box.closest('details:not([open])') && !!(box.compareDocumentPosition(save) & Node.DOCUMENT_POSITION_FOLLOWING);
  })).toBe(true);
  await expect(form(page).locator('[name="age"]')).toBeFocused();            // the first error
  await page.waitForTimeout(1000);                                           // the one-off moves finish (summary + keyboard reveal)…
  await page.evaluate(() => { window.__scrolls = 0; });
  await page.waitForTimeout(1000);                                           // …a field is still invalid…
  expect(await page.evaluate(() => window.__scrolls)).toBe(0);               // …and the page is still: no loop (was hundreds a second)
  await expect(page.getByRole('heading', {name: 'Step 2 of 4 · Stats'})).toBeVisible();   // blocked: still here
  await page.screenshot({path: shotPath('about-you-errors-375.png'), fullPage: true});
  const age = form(page).locator('select[name="age"]');
  await expect(age.locator('option').nth(1)).toHaveText('18');
  await expect(age.locator('option[value="17"]')).toHaveCount(0);
  await age.selectOption('18');
  await form(page).getByRole('button', {name: 'Save and continue'}).click({timeout: 3000});   // Save is tappable at once
  await expect(form(page).locator('[name="gender"]')).toBeFocused();
  await expect(age).toHaveValue('18');
});

test('"Set up later" skips only the optional fields: the required basics alone continue', async ({page}) => {
  await toStats(page);
  await page.locator('#signup-basics > summary').click();
  await form(page).locator('[name="age"]').selectOption('18');
  await form(page).locator('[name="gender"]').selectOption({index: 1});
  await form(page).locator('[name="city"]').selectOption({index: 1});
  await form(page).locator('#signup-date-preferences > summary').click();
  await form(page).getByRole('button', {name: 'Set up later'}).click();
  await expect(form(page).locator('#signup-date-preferences')).not.toHaveAttribute('open', '');
  await form(page).getByRole('button', {name: 'Save and continue'}).click();
  await expect(page.getByRole('heading', {name: 'Step 3 of 4 · Chemistry'})).toBeVisible();
  await expect(page.locator('[data-explainer=how-chemistry] ~ #activities-form')).toHaveCount(1);
  // Back keeps answers: the saved basics are there.
  await page.locator('[data-signup-go="1"]').click();
  await expect(page.getByRole('heading', {name: 'Step 2 of 4 · Stats'})).toBeVisible();
  await expect(form(page).locator('[name="age"]')).toHaveValue('18');
  await expect(form(page).locator('[name="city"]')).not.toHaveValue('');
});

test('unsaved answers survive closing the app and come back on the same step', async ({page}) => {
  await toStats(page);
  await page.locator('#signup-basics > summary').click();
  await form(page).locator('[name="age"]').selectOption('29');
  await form(page).locator('[name="age"]').dispatchEvent('change');
  const stored = await page.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith('dhashu.signupDraft.')));
  expect(stored.length).toBeGreaterThan(0);
  expect(await page.evaluate((k) => localStorage.getItem(k), stored[0])).not.toMatch(/health|password/);
  // "Kill" the app: reload the page, sign in again, reopen the same step.
  await page.reload();
  await page.getByRole('button', {name: 'Sign up', exact: true}).click();
  await signUpWithCode(page);
  await page.getByRole('button', {name: 'Family', exact: true}).click().catch(() => {});
  const cont = page.getByRole('button', {name: 'Continue to Stats'});
  if (await cont.isVisible().catch(() => false)) await cont.click();
  await expect(page.getByRole('heading', {name: 'Step 2 of 4 · Stats'})).toBeVisible();
  await expect(form(page).locator('[name="age"]')).toHaveValue('29');
  await expect(form(page).locator('.draft-note')).toHaveText('Restored the answers you had not saved yet.');
});
