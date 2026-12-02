// quick-fixes item 18 (owner, 2 Dec phone test): Guru "Need help?" showed an error. It must always work, at every
// stage, with no server topic: a clear support card (safety text, Report a problem, Contact support, and the
// emergency guidance). Never a raw error. Mocked API only.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

test.use({viewport: {width: 360, height: 800}});

test('Need help? opens the support card with no error and no server topic', async ({page}) => {
  const failed = [], posts = [];
  page.on('pageerror', (e) => failed.push(e.message));
  page.on('request', (r) => { if (r.method() === 'POST' && /guru/.test(r.url())) posts.push(r.url()); });
  await page.goto('/');
  await signInMember(page);
  await expect(page.locator('[data-ring]').first()).toBeVisible();
  await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://guru'})));
  const help = page.getByRole('button', {name: 'Need help?'});
  await expect(help).toBeVisible();
  await help.click();
  const card = page.locator('.guru-support');
  await expect(card).toBeVisible();
  await expect(card).toContainText('If you feel unsafe');
  await expect(card.getByRole('button', {name: 'Report a problem'})).toBeVisible();
  await expect(card.getByRole('link', {name: 'Contact support'})).toHaveAttribute('href', /^mailto:/);
  await expect(page.locator('.notice.is-error, [role="alert"].is-error')).toHaveCount(0);
  expect(posts).toEqual([]);                                                  // no server topic needed
  expect(failed).toEqual([]);
});
