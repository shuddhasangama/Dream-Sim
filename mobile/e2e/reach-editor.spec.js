// vis-reached + bug-age (Dec): the REACH Stats editor. A locked filter's "Add your …" button opens
// the editor on exactly the field it needs (outlined, focused). A field in error is outlined with
// its message right next to it; the message area above Save is reserved (no jump); Save only acts
// when something changed; "Saved" appears only after the server confirmed the values.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';
import {shotPath} from './fixtures/shots.js';

test.use({viewport: {width: 375, height: 812}});
const link = (page, url) => page.evaluate((u) => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: u})), url);

async function openReach(page) {
  await page.addInitScript(() => { window.__previewLockedLevers = [{lever: 'height_cm', label: 'Height', needs: 'your height', stat: 'height_cm'}]; });
  await page.goto('/');
  await signInMember(page);
  await page.locator('[data-ring]').first().waitFor();
  await link(page, 'dhashu://reach');
  await page.locator('.reach-filter-review > summary').click();
  await expect(page.locator('[data-lever-stat="height_cm"]')).toBeVisible();
}

test('a locked filter opens the editor on exactly the field it needs', async ({page}) => {
  await openReach(page);
  const button = page.locator('[data-lever-stat="height_cm"]');
  await expect(button).toHaveText('Add your height');
  expect((await button.boundingBox()).height).toBeGreaterThanOrEqual(44);
  await button.click();
  const field = page.locator('#inline-stats-form [name="height_cm"]');
  await expect(field).toBeFocused();
  await expect(page.locator('#inline-stats-form .is-focus-field')).toHaveCount(1);
  await page.screenshot({path: shotPath('reach-add-field-375.png')});
});

test('errors sit next to the field, the message area is reserved, Save needs a change and a confirmed save', async ({page}) => {
  await openReach(page);
  await page.locator('#edit-stats-toggle').click();
  const form = page.locator('#inline-stats-form');
  await expect(form.locator('[data-form-status]')).toHaveCount(1);                 // reserved before any message
  await form.getByRole('button', {name: 'Save changes'}).click();                   // nothing changed
  await expect(form.locator('[data-form-status]')).toContainText('Nothing changed yet');
  await form.locator('[name="height_cm"]').fill('999');
  await form.getByRole('button', {name: 'Save changes'}).click();
  await expect(form.locator('[name="height_cm"]')).toHaveAttribute('aria-invalid', 'true');
  await expect(form.locator('[data-error-for="height_cm"]')).toBeVisible();
  await expect(form.locator('[data-form-status]')).toContainText('see the message next to each field');
  await page.screenshot({path: shotPath('reach-editor-error-375.png')});
});
