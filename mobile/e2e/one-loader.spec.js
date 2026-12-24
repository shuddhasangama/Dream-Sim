// one-loader (phone test): while busy, exactly ONE visible indicator — the spinner in the
// pressed button for actions, the skeleton for a first screen load, the pull indicator for
// pull-to-refresh, and a thin top bar only when none of those applies. No "Please wait…".
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const tabbar = (page) => page.locator('.p-tabbar');
// Every call matching window.__slow waits window.__slowMs before the preview answers.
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
// Which indicators are visible right now.
const visible = (page) => page.evaluate(() => {
  const shown = (el) => !!el && !el.hidden && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden' && Number(getComputedStyle(el).opacity) > 0;
  return {
    button: [...document.querySelectorAll('button.is-busy')].filter(shown).length,
    skeleton: [...document.querySelectorAll('[data-skeleton]')].filter(shown).length,
    bar: shown(document.querySelector('.busy-bar')) ? 1 : 0,
    pull: shown(document.querySelector('.pull-indicator.is-refreshing')) ? 1 : 0,
    pleaseWait: document.body.innerText.includes('Please wait…'),
    srStatus: document.querySelectorAll('.busy-status[role=status], [data-skeleton] [role=status]').length,
  };
});
const total = (v) => v.button + v.skeleton + v.bar + v.pull;

for (const width of [320, 375, 414]) {
  test.describe(`${width}px`, () => {
    test.use({viewport: {width, height: 800}, hasTouch: true});

    test('an action shows only the spinner in the pressed button', async ({page}) => {
      await patchPreview(page);
      await page.goto('/');
      await signInMember(page);
      await page.locator('[data-ring="stats"]').click();
      await page.locator('[data-open-editor]').click();
      await page.locator('#dashboard-stats-form-lifestyle:not([open]) > summary').click();
      await page.locator('input[name=weight_kg]').fill('72');
      await page.evaluate(() => { window.__slow = '/profile/stats'; });
      await page.locator('#dashboard-stats-form [type=submit], #dashboard-stats-form button:not([type=button])').first().click();
      await expect(page.locator('button.is-busy .spinner')).toBeVisible();
      const v = await visible(page);
      expect(v).toMatchObject({button: 1, skeleton: 0, bar: 0, pull: 0, pleaseWait: false});
      expect(v.srStatus).toBe(1);                                              // one hidden "Loading…" for screen readers
      await expect(page.locator('button.is-busy')).toHaveCount(0, {timeout: 8000});
      expect(total(await visible(page))).toBe(0);                             // nothing left spinning afterwards
    });

    test('a first screen load shows only the skeleton (no tab spinner, no bar)', async ({page}) => {
      await patchPreview(page);
      await page.goto('/');
      await signInMember(page);
      await page.evaluate(() => { window.__slow = '/api/v1/reach'; });
      await tabbar(page).getByRole('button', {name: 'Reach'}).click();
      await expect(page.locator('[data-skeleton="reach"]')).toBeVisible();
      expect(await visible(page)).toMatchObject({button: 0, skeleton: 1, bar: 0, pull: 0, pleaseWait: false});
      await expect(page.locator('[data-skeleton]')).toHaveCount(0, {timeout: 8000});
      expect(total(await visible(page))).toBe(0);
    });

    // Rewritten in speed-verify (behaviour replaced): a link back to Home used to reload it under
    // the top bar; Home now shows its last copy at once and refreshes quietly, so NO indicator
    // shows at all. The top bar itself is still covered by tests/oneLoader.test.js.
    test('a link back to Home shows it at once with no indicator, and refreshes quietly', async ({page}) => {
      await patchPreview(page);
      await page.goto('/');
      await signInMember(page);
      await tabbar(page).getByRole('button', {name: 'Guru'}).click();
      await expect(page.locator('[data-skeleton]')).toHaveCount(0, {timeout: 8000});
      await page.waitForTimeout(600);                                         // the link arrives later, not from a tap
      await page.evaluate(() => {
        window.__slow = '/journey/status';
        window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://home'}));
      });
      await expect(page.locator('[data-ring]').first()).toBeVisible({timeout: 500});   // Home at once
      const v = await visible(page);
      expect(v).toMatchObject({button: 0, skeleton: 0, bar: 0, pull: 0, pleaseWait: false});
      expect(total(v)).toBe(0);
      await page.waitForTimeout(1700);                                        // the quiet refresh (1.5 s slow) finishes
      expect(total(await visible(page))).toBe(0);
      await expect(page.locator('[data-ring]').first()).toBeVisible();
    });

    test('pull-to-refresh shows only the pull indicator until the refresh ends', async ({page}) => {
      await patchPreview(page);
      await page.goto('/');
      await signInMember(page);
      await expect(tabbar(page)).toBeVisible();
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.evaluate(() => { window.__slow = '/journey/status'; });
      await page.evaluate(() => {
        const at = (y) => new Touch({identifier: 1, target: document.body, clientX: 160, clientY: y});
        const fire = (type, y) => document.dispatchEvent(new TouchEvent(type, {touches: type === 'touchend' ? [] : [at(y)], changedTouches: [at(y)], bubbles: true}));
        fire('touchstart', 120); fire('touchmove', 260); fire('touchmove', 330); fire('touchend', 330);
      });
      await expect(page.locator('.pull-indicator.is-refreshing')).toBeVisible();
      expect(await visible(page)).toMatchObject({button: 0, skeleton: 0, bar: 0, pull: 1, pleaseWait: false});
      await expect(page.locator('.pull-indicator.is-refreshing')).toHaveCount(0, {timeout: 8000});
      expect(total(await visible(page))).toBe(0);
    });
  });
}
