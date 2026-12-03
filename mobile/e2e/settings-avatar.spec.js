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
  await expect(row.locator('.status-chip.is-done')).toHaveText('Verified');
  await expect(row.locator('.status-chip svg.icon-check')).toHaveCount(1);
  expect(await row.locator('.status-chip').evaluate((e) => getComputedStyle(e).color)).toBe('rgb(31, 107, 69)');
  await row.click();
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

test('once a day: the sheet says when the next one is possible and offers no new run', async ({page}) => {
  await settings(page, 'limited');
  await page.locator('#settings-avatar').click();
  const sheet = page.getByRole('dialog', {name: 'Make a new avatar'});
  await expect(sheet).toContainText('once a day');
  await expect(sheet.getByRole('button', {name: 'Make new options'})).toHaveCount(0);
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
});
