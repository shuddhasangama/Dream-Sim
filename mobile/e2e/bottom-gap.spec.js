// signup-pay (owner, real phone, 1 Dec): too much empty space below the last card. Rule: bottom gap
// = safe-area inset + one spacing step; the tab bar's height only when the tab bar shows. On each
// screen, scrolled to the end: with no tab bar the gap below the last content is at most
// inset + 32 px; with the tab bar, nothing is under it and the gap is at most bar + 48 px.
// (A desktop browser has no safe-area inset, so inset = 0 here; the CSS adds env() on a phone.)
// quick-fixes item 17 (owner, 2 Dec; markup changed, same intent): the match button now reads "Interested" (was "Like").
import {test, expect} from '@playwright/test';
import {signUpWithCode, signInMember} from './fixtures/auth.js';
import {bottomGap} from './fixtures/bottomGap.js';
import {PAY_PATCH} from './fixtures/payPreview.js';

const PREFS = `
  let prefs = {values:{neighbourhoods:[],diet:'',cuisine:[],budget:[]},options:{neighbourhoods:[{id:'indiranagar',name:'Indiranagar'},{id:'koramangala',name:'Koramangala'}],diet:['Vegetarian','Non-vegetarian'],cuisine:['South Indian','Pan-Asian'],budget:['Under ₹500','₹500–₹1,000']},missing:['diet']};`;
const PATCH = PAY_PATCH.replace('const base = baseTransport();', `const base = baseTransport();${PREFS}`).replace(
  'return base(path, method, ...rest);',
  `if (path.endsWith('/profile/date-preferences')) return {status: 200, data: {data: prefs, error: null}};
    if (window.__needPrefs && method === 'POST' && path.includes('/matches/') && path.endsWith('/actions'))
      return {status: 409, data: {data: null, error: {code: 'date_preferences_required', message: 'Add your date preferences before you accept a match.'}}};
    return base(path, method, ...rest);`);
async function patch(page) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    await route.fulfill({response, body: (await response.text()).replace('export function previewTransport()', 'function baseTransport()') + PATCH});
  });
  await page.addInitScript(() => { window.open = () => null; window.__verifyPaid = false; });
}
const link = (page, url) => page.evaluate((u) => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: u})), url);
async function settled(page) {
  await expect(page.locator('[data-skeleton]')).toHaveCount(0);
  await expect(page.locator('main.container').first()).not.toContainText(/^\s*Loading/);
  await page.waitForTimeout(250);
}
async function check(page, name, results) {
  await settled(page);
  const g = await bottomGap(page);
  results.push(`${name}: gap ${g.gap}px${g.tabbar ? ' (tab bar)' : ''}, last "${g.last}"`);
  if (g.tabbar) {
    const bar = await page.evaluate(() => Math.round(innerHeight - document.querySelector('.p-tabbar').getBoundingClientRect().top));
    expect(g.covered, `${name}: under the tab bar`).toEqual([]);
    expect(g.gap, `${name}: last content must clear the tab bar`).toBeGreaterThanOrEqual(bar);
    expect(g.gap, `${name}: gap ${g.gap} > bar ${bar} + 48`).toBeLessThanOrEqual(bar + 48);
  } else {
    expect(g.gap, `${name}: gap ${g.gap} > inset ${g.inset} + 32`).toBeLessThanOrEqual(g.inset + 32);
  }
}

for (const width of [320, 375, 414]) {
  test.describe(`bottom gap at ${width} px`, () => {
    test.use({viewport: {width, height: 760}});

    test('sign-up steps 1-4 and the pay screen inside sign-up', async ({page}) => {
      const results = [];
      await patch(page);
      await page.goto('/');
      await page.getByRole('button', {name: 'Sign up', exact: true}).click();
      await signUpWithCode(page);
      await expect(page.getByRole('heading', {name: 'Step 1 of 4 · Vision'})).toBeVisible();
      await check(page, 'sign-up Vision', results);
      await page.getByRole('button', {name: 'Family', exact: true}).click();
      await page.getByRole('button', {name: 'Continue to Stats'}).click();
      await check(page, 'sign-up Stats', results);
      await page.getByRole('button', {name: 'Continue to Chemistry'}).click();
      await check(page, 'sign-up Chemistry', results);
      await page.getByRole('button', {name: 'Continue to Verification'}).click();
      await expect(page.getByRole('heading', {name: 'Step 4 of 4 · Verification'})).toBeVisible();
      await check(page, 'sign-up Verification', results);
      await page.evaluate(() => { window.__verifyPaid = true; });
      await page.locator('[data-signup-go="3"]').click({force: true}).catch(() => {});
      await page.getByRole('button', {name: 'Previous step'}).click();
      await page.getByRole('button', {name: 'Continue to Verification'}).click();
      await page.locator('#verification-pay .pay-open').click();
      await expect(page.locator('.pay-screen')).toBeVisible();
      await check(page, 'sign-up pay screen', results);
      test.info().annotations.push({type: 'gaps', description: results.join(' | ')});
    });

    test('main screens: Home, REACH, Week, Guru, Settings, Payments, Stats, Chemistry, Verification, date preferences', async ({page}) => {
      const results = [];
      await patch(page);
      await page.goto('/');
      await signInMember(page);
      await page.locator('[data-ring]').first().waitFor();
      await check(page, 'Home', results);
      for (const [key, name] of [['reach', 'REACH'], ['week', 'Week'], ['guru', 'Guru'], ['stats', 'Stats'], ['chemistry', 'Chemistry'], ['verify', 'Verification'], ['settings', 'Settings']]) {
        await link(page, 'dhashu://' + key);
        await check(page, name, results);
        if (key === 'reach') {
          await page.locator('.reach-filter-review > summary').click();
          await check(page, 'REACH expanded', results);
        }
      }
      await page.locator('#settings-payments').click();
      await expect(page.locator('#payments-title')).toBeVisible();
      await check(page, 'Payments', results);
      await page.evaluate(() => { window.__needPrefs = true; });
      await link(page, 'dhashu://week');
      await settled(page);
      await page.locator('.p-event-card').filter({hasText: 'Match 1'}).first().click();
      await page.getByRole('button', {name: 'Interested'}).click();
      await expect(page.getByRole('heading', {name: 'Your date preferences'})).toBeVisible();
      await check(page, 'date preferences', results);
      test.info().annotations.push({type: 'gaps', description: results.join(' | ')});
    });
  });
}
