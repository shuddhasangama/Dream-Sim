// bug-safearea: the soft keyboard never covers the focused field or its form's main button,
// and the header keeps clear of the notch. The keyboard is SIMULATED: after a field is
// focused the viewport shrinks by 320 px (what a keyboard does to the visual viewport),
// then the field (and its form's main button when both fit) must sit between the sticky
// header and the keyboard, and the floating tab bar must step aside. 320/375/414 px.
// A real phone is still needed for: the true keyboard height per device, iOS's own
// "accessory bar", and Android OEM keyboards (listed in the report).
import {test, expect} from '@playwright/test';
import {signInMember, signUpWithCode} from './fixtures/auth.js';

const HEIGHT = 760, KEYBOARD = 320;
const link = (page, url) => page.evaluate((u) => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: u})), url);

async function checkField(page, locator, width) {
  await page.setViewportSize({width, height: HEIGHT});
  await locator.scrollIntoViewIfNeeded();
  await locator.focus();
  await page.setViewportSize({width, height: HEIGHT - KEYBOARD});            // the keyboard opens
  await page.waitForTimeout(700);                                             // the app reveals after the keyboard animation
  const r = await locator.evaluate((field) => {
    const vh = window.visualViewport ? window.visualViewport.height : innerHeight;
    const header = document.querySelector('.brandbar')?.getBoundingClientRect().bottom || 0;
    const f = field.getBoundingClientRect();
    const form = field.closest('form');
    const button = form ? [...form.querySelectorAll('button[type="submit"], button.primary')].pop() : null;
    const b = button?.getBoundingClientRect();
    const tabbar = document.querySelector('.p-tabbar');
    return {vh, header, top: f.top, bottom: f.bottom, fits: b ? b.bottom - f.top + 32 <= vh - header : false,
      buttonTop: b?.top, buttonBottom: b?.bottom, tabbarVisible: !!tabbar && getComputedStyle(tabbar).display !== 'none' && tabbar.getBoundingClientRect().height > 0,
      keyboardClass: document.body.classList.contains('keyboard-open')};
  });
  expect(r.top, 'field below the header').toBeGreaterThanOrEqual(r.header - 1);
  expect(r.bottom, 'field above the keyboard').toBeLessThanOrEqual(r.vh + 1);
  if (r.fits) { expect(r.buttonBottom, 'main button above the keyboard').toBeLessThanOrEqual(r.vh + 1); expect(r.buttonTop).toBeGreaterThanOrEqual(r.header - 1); }
  expect(r.tabbarVisible, 'tab bar steps aside').toBe(false);
  await locator.blur();
  await page.setViewportSize({width, height: HEIGHT});
}

for (const width of [320, 375, 414]) {
  test.describe(`keyboard and safe area at ${width} px`, () => {
    test.use({viewport: {width, height: HEIGHT}});

    test('sign-in fields', async ({page}) => {
      await page.goto('/');
      await checkField(page, page.getByLabel('Phone number', {exact: true}), width);
      await checkField(page, page.getByLabel('Password', {exact: true}), width);
    });

    test('signup: your own pillar field', async ({page}) => {
      await page.goto('/');
      await page.getByRole('button', {name: 'Sign up', exact: true}).click();
      await signUpWithCode(page);
      await page.getByRole('button', {name: 'Customise your plan', exact: true}).click();
      await checkField(page, page.getByLabel('Name a pillar of your own'), width);
    });

    test('report a problem, settings and Stats', async ({page}) => {
      await page.goto('/');
      await signInMember(page);
      await expect(page.locator('[data-ring]').first()).toBeVisible();
      await link(page, 'dhashu://settings');
      await page.locator('#settings-report').click();
      await expect(page.locator('#report-title')).toBeVisible();
      await checkField(page, page.locator('#report-form textarea').first(), width);
      await link(page, 'dhashu://stats');
      const stat = page.locator('main input[type="number"]:visible, main input[type="text"]:visible').first();
      await expect(stat).toBeVisible();
      await checkField(page, stat, width);
    });

    test('the header clears the notch (safe-area padding is applied)', async ({page}) => {
      await page.goto('/');
      await signInMember(page);
      await expect(page.locator('[data-ring]').first()).toBeVisible();
      const padding = await page.locator('.brandbar').evaluate((el) => getComputedStyle(el).paddingTop);
      expect(parseFloat(padding)).toBeGreaterThanOrEqual(10);                    // 10px + env(safe-area-inset-top)
      const rule = await page.evaluate(() => [...document.styleSheets].flatMap((s) => { try { return [...s.cssRules].map((r) => r.cssText); } catch { return []; } })
        .filter((t) => t.includes('safe-area-inset-top')).length);
      expect(rule).toBeGreaterThan(2);
    });
  });
}
