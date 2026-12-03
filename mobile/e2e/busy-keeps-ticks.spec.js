// dec3 batch (root cause: checkboxes untick while a button loads). The busy frame painted while a save runs
// used to rebuild the screen from the last SAVED data, so the member's new ticks flipped back until the
// answer arrived (and were lost if it failed). They now stay exactly as the member left them.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

// Same pattern as one-loader.spec.js: calls matching window.__slow wait window.__slowMs before the preview answers.
const PATCH = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, ...rest) => {
    if (window.__slow && path.includes(window.__slow)) await new Promise((r) => setTimeout(r, window.__slowMs || 1500));
    return base(path, ...rest);
  };
}`;
async function patchPreview(page) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response, body: source + PATCH});
  });
}

test('Settings notifications: ticks stay as chosen while Save is loading, and after', async ({page}) => {
  await page.setViewportSize({width: 390, height: 844});
  await patchPreview(page);
  await page.goto('/');
  await signInMember(page);
  await page.locator('#profile-settings').click();
  await page.locator('#open-settings').click();
  const news = page.locator('input[name="notify_news"]');
  const matches = page.locator('input[name="notify_matches"]');
  const before = {news: await news.isChecked(), matches: await matches.isChecked()};
  await news.setChecked(!before.news);
  await matches.setChecked(!before.matches);
  await page.evaluate(() => { window.__slow = '/settings/notifications'; window.__slowMs = 1200; });
  await page.evaluate(() => { document.querySelector('input[name="notify_news"]').__old = true; });
  await page.getByRole('button', {name: 'Save notification choices'}).click();
  // The busy frame really is a new paint (the bug needs one), and the ticks survive it.
  await expect.poll(() => page.evaluate(() => !document.querySelector('input[name="notify_news"]').__old)).toBe(true);
  for (let i = 0; i < 6; i++) {
    expect(await news.isChecked()).toBe(!before.news);
    expect(await matches.isChecked()).toBe(!before.matches);
    await page.waitForTimeout(100);
  }
  await expect(page.getByText('Saved.', {exact: true})).toBeVisible({timeout: 5000});
  expect(await news.isChecked()).toBe(!before.news);
  expect(await matches.isChecked()).toBe(!before.matches);
});
