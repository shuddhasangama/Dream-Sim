// full-journey (section 1): no layout break on any main screen or sign-up step at 320/360/375/393/414
// px, with normal text and with Android's large system font (html font-size 130%). Checks: the page
// never scrolls sideways, and no two buttons / links / fields overlap each other.
import {test, expect} from '@playwright/test';
import {signUpWithCode, signInMember} from './fixtures/auth.js';

const link = (page, url) => page.evaluate((u) => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: u})), url);
async function settle(page) {
  await page.waitForFunction(() => !document.querySelector('[data-skeleton]'), null, {timeout: 6000}).catch(() => {});
  await page.waitForTimeout(200);
}
async function scale(page, on) { await page.evaluate((on) => { document.documentElement.style.fontSize = on ? '130%' : ''; }, on); await page.waitForTimeout(100); }
async function check(page, name) {
  await settle(page);
  const problems = await page.evaluate(() => {
    const out = [];
    if (document.documentElement.scrollWidth > innerWidth + 1) out.push(`scrolls sideways (${document.documentElement.scrollWidth} > ${innerWidth})`);
    const els = [...document.querySelectorAll('main button, main a[href], main input:not([type=hidden]):not([type=checkbox]):not([type=radio]), main select, main textarea, main summary')]
      .filter((e) => { const r = e.getBoundingClientRect(); const cs = getComputedStyle(e);
        // Not visible (inside a closed fold) or part of a fixed bar that content scrolls under: skipped.
        return r.width > 2 && r.height > 2 && cs.visibility !== 'hidden' && (e.checkVisibility ? e.checkVisibility({contentVisibilityAuto: true}) : true)
          && !e.closest('[aria-hidden="true"],.p-chip-sheet,.confirm-sheet,.p-tabbar'); })
      .map((e) => ({e, r: e.getBoundingClientRect()}));
    for (let i = 0; i < els.length; i++) for (let j = i + 1; j < els.length; j++) {
      const a = els[i], b = els[j];
      if (a.e.contains(b.e) || b.e.contains(a.e)) continue;
      const ox = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left), oy = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
      if (ox > 2 && oy > 2) out.push(`overlap: "${(a.e.textContent || a.e.name || a.e.tagName).trim().slice(0, 24)}" / "${(b.e.textContent || b.e.name || b.e.tagName).trim().slice(0, 24)}"`);
    }
    return out.slice(0, 6);
  });
  expect(problems, `${name}: ${problems.join(' | ')}`).toEqual([]);
}

for (const width of [320, 360, 375, 393, 414]) {
  for (const big of [false, true]) {
    test.describe(`layout at ${width} px${big ? ', font 130%' : ''}`, () => {
      test.use({viewport: {width, height: 800}});
      test('sign-up steps 1-4', async ({page}) => {
        await page.goto('/');
        await page.getByRole('button', {name: 'Sign up', exact: true}).click();
        await signUpWithCode(page);
        await expect(page.getByRole('heading', {name: 'Step 1 of 4 · Vision'})).toBeVisible();
        await scale(page, big);
        await check(page, 'Vision');
        await page.getByRole('button', {name: 'Family', exact: true}).click();
        await page.getByRole('button', {name: 'Continue to Stats'}).click();
        await check(page, 'Stats');
        await page.getByRole('button', {name: 'Continue to Chemistry'}).click();
        await check(page, 'Chemistry');
        await page.getByRole('button', {name: 'Continue to Verification'}).click();
        await check(page, 'Verification');
      });
      test('main screens', async ({page}) => {
        await page.goto('/');
        await signInMember(page);
        await page.locator('[data-ring]').first().waitFor();
        await scale(page, big);
        await check(page, 'Home');
        for (const key of ['reach', 'week', 'guru', 'stats', 'chemistry', 'verify', 'settings']) {
          await link(page, 'dhashu://' + key);
          await check(page, key);
        }
      });
    });
  }
}
