// signup-pay (owner, 1 Dec): opening Verification took ~2 s behind a loader. Now: the Verification
// skeleton shows at once and is the only loader (no busy bar, no button spinner); with the data
// prefetched while the member is on Chemistry, step 4 shows its content immediately.
// window.__slow delays one preview path (a slow phone network).
import {test, expect} from '@playwright/test';
import {signUpWithCode} from './fixtures/auth.js';

const SLOW = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, ...rest) => {
    if (window.__slow && path === window.__slow) await new Promise((r) => setTimeout(r, window.__slowMs || 1500));
    return base(path, ...rest);
  };
}`;
async function start(page) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    await route.fulfill({response, body: (await response.text()).replace('export function previewTransport()', 'function baseTransport()') + SLOW});
  });
  await page.goto('/');
  await page.getByRole('button', {name: 'Sign up', exact: true}).click();
  await signUpWithCode(page);
  await expect(page.getByRole('heading', {name: 'Step 1 of 4 · Vision'})).toBeVisible();
}

for (const width of [320, 375, 414]) {
  test.describe(`verification opens fast at ${width} px`, () => {
    test.use({viewport: {width, height: 800}});

    test('the skeleton shows at once and is the only loader', async ({page}) => {
      await start(page);
      await page.evaluate(() => { window.__slow = '/api/v1/verification'; window.__slowMs = 1500; });
      const t0 = Date.now();
      await page.getByRole('button', {name: 'Go to identity & background checks'}).click();
      await expect(page.locator('[data-skeleton="verify"]')).toBeVisible({timeout: 300});
      expect(Date.now() - t0).toBeLessThan(600);
      await expect(page.getByRole('heading', {name: 'Step 4 of 4 · Verification'})).toBeVisible();
      await expect(page.locator('.busy-bar:visible')).toHaveCount(0);                 // one loader: no second spinner
      await expect(page.locator('main .spinner:visible')).toHaveCount(0);
      await expect(page.getByRole('heading', {name: 'Your verification'})).toBeVisible({timeout: 5000});
      await expect(page.locator('[data-skeleton]')).toHaveCount(0);
    });

    test('prefetched on Chemistry: step 4 shows its content immediately, no skeleton', async ({page}) => {
      await start(page);
      await page.getByRole('button', {name: 'Family', exact: true}).click();
      await page.getByRole('button', {name: 'Continue to Stats'}).click();
      await page.evaluate(() => { window.__slow = '/api/v1/verification'; window.__slowMs = 800; });
      await page.getByRole('button', {name: 'Continue to Chemistry'}).click();
      await expect(page.getByRole('heading', {name: 'Step 3 of 4 · Chemistry'})).toBeVisible();
      await page.waitForTimeout(1200);                                              // the member reads Chemistry; the prefetch finishes
      let sawSkeleton = false;
      page.on('console', () => {});
      const watch = page.evaluate(() => new Promise((resolve) => {
        const seen = () => !!document.querySelector('[data-skeleton]');
        const mo = new MutationObserver(() => { if (seen()) { mo.disconnect(); resolve(true); } });
        mo.observe(document.body, {childList: true, subtree: true});
        setTimeout(() => { mo.disconnect(); resolve(false); }, 1500);
      }));
      await page.getByRole('button', {name: 'Continue to Verification'}).click();
      await expect(page.getByRole('heading', {name: 'Your verification'})).toBeVisible({timeout: 600});
      sawSkeleton = await watch;
      expect(sawSkeleton).toBe(false);
    });
  });
}
