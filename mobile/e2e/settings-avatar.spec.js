// dec3 batch (Settings): Verified badge row, and tap the avatar to make a new one (preview, Save, Cancel,
// once-a-day). The preview mock stands in for the server (avatar_service.regenerate); no provider call.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

test.use({viewport: {width: 390, height: 844}});

async function settings(page, flag = '1') {
  await page.addInitScript((f) => { window.__previewAvatarAccepted = f; window.__avatarPollMs = 150; }, flag);
  await page.goto('/');
  await signInMember(page);
  await page.locator('#profile-settings').click();
  await page.locator('#open-settings').click();
  await expect(page.getByRole('heading', {level: 1, name: 'Settings'})).toBeVisible();
}

test('a verified member sees a green Verified badge on Verification, and it still opens verification', async ({page}) => {
  await settings(page);
  const row = page.locator('#settings-verification');
  // dec3 phone fixes L2 (owner, 3 Dec; deliberately changed): the badge has the Home header chip's look (verify-pill).
  await expect(row.locator('.verify-pill.is-verified')).toHaveText('Verified');
  await expect(row.locator('.verify-pill svg.icon-check')).toHaveCount(1);
  expect(await row.locator('.verify-pill').evaluate((e) => getComputedStyle(e).color)).toBe('rgb(31, 107, 69)');
  await row.locator('.verify-pill').click();                       // tapping the badge itself
  await expect(page.getByRole('heading', {level: 1, name: 'Your verification'})).toBeVisible();
  await expect(page.locator('[role="dialog"], [role="alertdialog"], dialog[open], .p-sheet')).toHaveCount(0);   // no popup on the way
});

// dec3 phone fixes L/L2: in the Settings sheet the Verified badge is there the moment it opens (from the journey in
// memory, no flash of a Verify button); tapping it closes the sheet and opens Verification directly.
test('Settings sheet: Verified badge shows at once and goes straight to Verification, closing the sheet', async ({page}) => {
  await page.addInitScript(() => { window.__previewAvatarAccepted = '1'; });
  await page.goto('/');
  await signInMember(page);
  await page.locator('#profile-settings').click();
  const badge = page.locator('.p-sheet #sheet-verify');
  await expect(badge).toHaveText('Verified');                       // first frame of the sheet: no Verify flash
  await expect(page.locator('.p-sheet #sheet-verify.is-pending')).toHaveCount(0);
  expect((await badge.boundingBox()).height).toBeGreaterThanOrEqual(24);
  await badge.click();
  await expect(page.getByRole('heading', {level: 1, name: 'Your verification'})).toBeVisible();
  await expect(page.locator('.p-sheet, [role="dialog"], [role="alertdialog"]')).toHaveCount(0);
  // the top bar chip goes the same way
  await page.locator('#back').click().catch(() => {});
  await page.locator('#brand-verify').click();
  await expect(page.getByRole('heading', {level: 1, name: 'Your verification'})).toBeVisible();
});

test('make a new avatar: preview two options, Save keeps the chosen one', async ({page}) => {
  await settings(page);
  const before = await page.locator('#settings-avatar img').getAttribute('src');
  await page.locator('#settings-avatar').click();
  const sheet = page.getByRole('dialog', {name: 'Make a new avatar'});
  await expect(sheet).toBeVisible();
  await sheet.getByRole('button', {name: 'Make new options'}).click();
  const choose = page.getByRole('dialog', {name: 'Choose your new avatar'});
  await expect(choose).toBeVisible();
  await expect(choose.getByRole('button', {name: 'Save'})).toBeDisabled();
  await expect(page.locator('#settings-avatar img')).toHaveAttribute('src', before);      // nothing changed yet
  await choose.getByRole('radio', {name: /Option 2/}).click();
  await expect(choose.getByRole('radio', {name: /Option 2/})).toHaveAttribute('aria-checked', 'true');
  await choose.getByRole('button', {name: 'Save'}).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.locator('#settings-avatar img')).not.toHaveAttribute('src', before);
  await page.locator('#settings-avatar').click();
  await page.getByText('Previous avatar', {exact:true}).click();
  await page.getByRole('button', {name:'Restore previous avatar'}).click();
  await expect(page.locator('#settings-avatar img')).toHaveAttribute('src', before);
  await page.locator('#settings-avatar').click();
  await page.getByText('Previous avatar', {exact:true}).click();
  await page.getByText('Delete backup', {exact:true}).click();
  await page.getByRole('button', {name:'Permanently delete backup'}).click();
  await page.locator('#settings-avatar').click();
  await expect(page.locator('.avatar-backup')).toHaveCount(0);
  await expect(page.locator('#settings-avatar img')).toHaveAttribute('src', before);
});

test('make a new avatar: Cancel keeps the current one', async ({page}) => {
  await settings(page);
  const before = await page.locator('#settings-avatar img').getAttribute('src');
  await page.locator('#settings-avatar').click();
  await page.getByRole('button', {name: 'Make new options'}).click();
  const choose = page.getByRole('dialog', {name: 'Choose your new avatar'});
  await choose.getByRole('radio', {name: /Option 1/}).click();
  await choose.getByRole('button', {name: 'Cancel'}).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.locator('#settings-avatar img')).toHaveAttribute('src', before);
});

test('once every 30 days: the sheet says when the next one is possible and offers no new run', async ({page}) => {
  await settings(page, 'limited');
  await page.locator('#settings-avatar').click();
  const sheet = page.getByRole('dialog', {name: 'Make a new avatar'});
  await expect(sheet).toContainText('once every 30 days');
  await expect(sheet.getByRole('link', {name: 'Request to Customer Support'})).toHaveAttribute('href', /^mailto:hello@dhashu\.com\?subject=Request%3A%20new%20avatar&body=/);
  await expect(sheet.getByRole('button', {name: 'Make new options'})).toHaveCount(0);
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
});

test('Home avatar: shows the avatar without any face check, and Change avatar opens the Settings sheet', async ({page}) => {
  await page.addInitScript(() => { window.__previewAvatarAccepted = '1'; });
  await page.goto('/');
  await signInMember(page);
  await page.locator('#p-avatar').click();
  await expect(page.getByRole('heading', {level: 1, name: 'Your avatar'})).toBeVisible();
  await expect(page.getByAltText('Your selected avatar')).toBeVisible();
  await expect(page.locator('#avatar-camera, #avatar-generate, .face-comparison')).toHaveCount(0);
  await expect(page.getByText(/Face verification|Face match/)).toHaveCount(0);
  if (process.env.SHOT) await page.screenshot({path: process.env.SHOT});
  await page.getByRole('button', {name: 'Change avatar'}).click();
  await expect(page.getByRole('dialog', {name: 'Make a new avatar'})).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('heading', {level: 1, name: 'Settings'})).toBeVisible();
});
