// dec3 batch item 1a: the shared "How it works" dropdown on each page: one per page, a full-row 44 px+
// button, Enter/Space toggles it, aria-expanded follows, and the open/closed choice holds for the session.
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

test.use({viewport: {width: 390, height: 844}});
const tab = (page, name) => page.locator('.p-tabbar').getByRole('button', {name: new RegExp('^' + name)}).first().click();

test('Week, Guru, Payments and Verification each have exactly one, and it works from the keyboard', async ({page}) => {
  await page.goto('/');
  await signInMember(page);
  const pages = [
    ['how-week', () => tab(page, 'Week')],
    ['how-guru', async () => { await tab(page, 'Guru'); const start = page.getByRole('button', {name: 'Start'}); if (await start.count()) await start.click(); }],
    ['how-payments', async () => { await page.locator('#profile-settings').click(); await page.locator('#open-settings').click(); await page.locator('#settings-payments').click(); }],
    ['how-verify', async () => { await page.locator('#profile-settings').click(); await page.locator('#open-settings').click(); await page.locator('#settings-verification').click(); }],
  ];
  await tab(page, 'Reach');
  await expect(page.locator('[data-explainer]')).toHaveCount(0);
  const filters = page.locator('.reach-filter-review');
  await filters.locator('summary').focus();await page.keyboard.press('Enter');
  await expect(filters).toHaveAttribute('open','');
  await page.keyboard.press(' ');await expect(filters).not.toHaveAttribute('open','');
  for (const [id, open] of pages) {
    await open();
    if(id==='how-guru') await page.locator('.guide-policy>summary').click();
    const box = page.locator(`[data-explainer="${id}"]`);
    await expect(box, id).toHaveCount(1);
    await expect(page.locator('[data-explainer]'), id).toHaveCount(1);          // no duplicates on a page
    const head = box.locator('.explainer-head');
    expect((await head.boundingBox()).height, id).toBeGreaterThanOrEqual(44);
    const was = await head.getAttribute('aria-expanded');
    await head.focus(); await page.keyboard.press('Enter');
    await expect(head).toHaveAttribute('aria-expanded', was === 'true' ? 'false' : 'true');
    await page.keyboard.press(' ');
    await expect(head).toHaveAttribute('aria-expanded', was);
    await expect(box.locator('.explainer-body')).toBeVisible({visible: was === 'true'});
  }
});

test('a closed dropdown stays closed after leaving and coming back (session)', async ({page}) => {
  await page.goto('/');
  await signInMember(page);
  await tab(page, 'Week');
  const head = page.locator('[data-explainer="how-week"] .explainer-head');
  if ((await head.getAttribute('aria-expanded')) === 'true') await head.click();
  await expect(head).toHaveAttribute('aria-expanded', 'false');
  await tab(page, 'Home'); await tab(page, 'Week');
  await expect(page.locator('[data-explainer="how-week"] .explainer-head')).toHaveAttribute('aria-expanded', 'false');
  await expect(page.locator('#how-week-body')).toBeHidden();
});
