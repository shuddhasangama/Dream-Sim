// chemistry-ui (owner, 2 Dec): before / after pictures of the Chemistry screen (sign-up step 3 and
// Home > Chemistry) at 320 / 375 / 414 px. SHOT=before|after names the files; they go to the test
// output folder and dev-reports/bgv-results/chemistry/. Pictures only: the behaviour is checked in
// chemistry-premium.spec.js.
import {test, expect} from '@playwright/test';
import {mkdirSync, copyFileSync} from 'node:fs';
import {signUpWithCode, signInMember} from './fixtures/auth.js';

const DEST = '../dev-reports/bgv-results/chemistry/';
const shot = async (page, info, name) => {
  const file = info.outputPath(`${process.env.SHOT || 'after'}-${name}.png`);
  await page.waitForTimeout(500);                                     // entry animation settled
  await page.screenshot({path: file, fullPage: true});
  mkdirSync(DEST, {recursive: true});
  copyFileSync(file, DEST + `${process.env.SHOT || 'after'}-${name}.png`);
};

for (const width of [320, 375, 414]) {
  test.describe(`chemistry pictures at ${width} px`, () => {
    test.use({viewport: {width, height: 860}});
    test('sign-up step 3', async ({page}, info) => {
      await page.goto('/');
      await page.getByRole('button', {name: 'Sign up', exact: true}).click();
      await signUpWithCode(page);
      await page.getByRole('button', {name: 'Family', exact: true}).click();
      await page.getByRole('button', {name: 'Continue to Stats'}).click();
      await page.getByRole('button', {name: 'Continue to Chemistry'}).click();
      await expect(page.locator('#activities-form')).toBeVisible();
      for(const button of await page.locator('.chem-group .chevron-btn').all()) await button.click();
      await page.locator('details.activity-row').first().locator('summary').click();
      await shot(page, info, `chemistry-signup-${width}`);
    });
    test('Home > Chemistry', async ({page}, info) => {
      await page.goto('/');
      await signInMember(page);
      await page.locator('[data-ring]').first().waitFor();
      await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://chemistry'})));
  await page.locator('[data-profile-details="chemistry"] > summary').click();
      await expect(page.locator('#activities-form')).toBeVisible();
      for(const button of await page.locator('.chem-group .chevron-btn').all()) await button.click();
      await page.locator('details.activity-row').nth(1).locator('summary').click();
      await shot(page, info, `chemistry-home-${width}`);
    });
  });
}
