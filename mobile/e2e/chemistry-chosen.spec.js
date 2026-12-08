// signup-pay (owner, real phone, 1 Dec): on Chemistry, chosen and unchosen activities looked the
// same. A chosen activity now has a filled brand row, a filled check mark (empty ring when not
// chosen), a bold name and an aria label on the mark; a live counter ("N selected · minimum 4",
// warning colour below 4) and a "Selected" summary sit at the top. Sign-up step 3 and Home.
import {test, expect} from '@playwright/test';
import {signUpWithCode, signInMember} from './fixtures/auth.js';

const SHOTS = '../dev-reports/signup-pay/';
async function signupChemistry(page) {
  await page.goto('/');
  await page.getByRole('button', {name: 'Sign up', exact: true}).click();
  await signUpWithCode(page);
  await page.getByRole('button', {name: 'Family', exact: true}).click();
  await page.getByRole('button', {name: 'Continue to Stats'}).click();
  await page.getByRole('button', {name: 'Continue to Chemistry'}).click();
  await expect(page.getByRole('heading', {name: 'Step 3 of 4 · Chemistry'})).toBeVisible();
}
const counter = (page) => page.locator('[data-chem-ring-num]');
const count = async (page) => Number((await counter(page).textContent()).match(/^(\d+)/)[1]);

async function selectAndClear(page, width, where) {
  for(const button of await page.locator('.chem-group .chevron-btn').all()) if(await button.getAttribute("aria-expanded")==="false") await button.click();
  await page.screenshot({path: `${SHOTS}${process.env.SHOT || 'after'}-chemistry-${where}-${width}.png`, fullPage: true});
  const before = await count(page);
  const index = await page.locator('details.activity-row').evaluateAll((rows) => rows.findIndex((r) => !r.classList.contains('is-chosen')));
  const row = page.locator('details.activity-row').nth(index);                    // pinned: stays this row after it is chosen
  const name = (await row.locator('.activity-name').textContent()).trim();
  await expect(row.locator('.activity-mark')).toHaveAttribute('aria-label', 'Not chosen');
  await row.locator('summary').click();
  await row.locator('label.bucket-pick').first().click();
  await expect(row).toHaveClass(/is-chosen/);
  await expect(row.locator('.activity-mark')).toHaveAttribute('aria-label', 'Chosen');
  // owner icon rule (1 Dec; deliberately changed): our SVG icon + the word, never emoji.
  await expect(row.locator('.activity-mark svg.icon-check')).toHaveCount(1);
  await expect(row.locator('label.bucket-pick').first()).toHaveClass(/is-selected/);
  await expect(counter(page)).toHaveText(String(before + 1));
  await expect(page.locator('.chem-selected')).toHaveCount(0);
  expect((await row.locator('summary').boundingBox()).height).toBeGreaterThanOrEqual(44);
  // the chosen row and an unchosen row really look different (background), plus the mark
  const bg = (sel) => page.locator(sel).first().evaluate((el) => getComputedStyle(el).backgroundColor);
  expect(await bg('details.activity-row.is-chosen')).not.toBe(await bg('details.activity-row:not(.is-chosen)'));
  await row.getByRole('button', {name: 'Clear this answer'}).click();               // deselect
  await expect(row).not.toHaveClass(/is-chosen/);
  await expect(row.locator('.activity-mark')).toHaveAttribute('aria-label', 'Not chosen');
  await expect(counter(page)).toHaveText(String(before));
  await expect(page.locator('.chem-selected')).toHaveCount(0);

  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
}

for (const width of [320, 375, 414]) {
  test.describe(`chemistry chosen state at ${width} px`, () => {
    test.use({viewport: {width, height: 800}});
    test('sign-up step 3: select and deselect show a clear chosen state and a live counter', async ({page}) => {
      await signupChemistry(page);
      await selectAndClear(page, width, 'signup');
    });
    test('Home Chemistry: the same chosen state and counter', async ({page}) => {
      await page.goto('/');
      await signInMember(page);
      await page.locator('[data-ring]').first().waitFor();
      await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://chemistry'})));
  await page.locator('[data-profile-details="chemistry"] > summary').click();
      await expect(page.locator('#activities-form')).toBeVisible();
      await selectAndClear(page, width, 'home');
    });
  });
}
