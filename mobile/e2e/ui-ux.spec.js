// ui-ux batch, at 320 / 375 / 414 px: splash and no login flash, welcome slides, toast,
// confirm sheet, unsaved-changes warning, offline last-good view, deep links, hardware
// back + exit confirm, password eye, success moment, skeletons, date preferences on a
// phone, tap targets, no overflow, no external requests. Screenshots go to
// dev-reports/ui-ux/screens/after/ (local only).
// quick-fixes item 17 (owner, 2 Dec; markup changed, same intent): the match button now reads "Interested" (was "Like").
import {test, expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';

const WIDTHS = [320, 375, 414];
const SHOTS = '../dev-reports/ui-ux/screens/after/';
const tabbar = (page) => page.locator('.p-tabbar');
const sheet = (page) => page.getByRole('alertdialog');

// The preview transport, wrapped: window.__offline makes every call fail like a dropped
// network, window.__slow delays matching paths, window.__needPrefs answers a match
// action with 409 date_preferences_required, and date preferences get a small mock.
const PATCH = `
export function previewTransport() {
  const base = baseTransport();
  let prefs = {values:{neighbourhoods:[],diet:'',cuisine:[],budget:[]},options:{neighbourhoods:[{id:'indiranagar',name:'Indiranagar'},{id:'koramangala',name:'Koramangala'},{id:'whitefield',name:'Whitefield'},{id:'jayanagar',name:'Jayanagar'},{id:'hsr',name:'HSR Layout'},{id:'malleshwaram',name:'Malleshwaram'}],diet:['Vegetarian','Eggetarian','Non-vegetarian','Vegan'],cuisine:['South Indian','North Indian','Italian','Chinese','Continental','Japanese'],budget:['Under ₹500','₹500–₹1,000','₹1,000–₹2,000','Over ₹2,000']},missing:['neighbourhoods','diet','cuisine','budget'],labels:{neighbourhoods:'Neighbourhood',diet:'Diet',cuisine:'Cuisine',budget:'Budget'}};
  return async (path, method, data, ...rest) => {
    if (window.__offline) throw new Error('offline');
    if (window.__slow && path.includes(window.__slow)) await new Promise(r => setTimeout(r, window.__slowMs || 1200));
    if (path.endsWith('/profile/date-preferences')) {
      if (method === 'PUT') prefs = {...prefs, values: {...prefs.values, ...data}, missing: []};
      return {status: 200, data: {data: prefs, error: null}};
    }
    if (window.__needPrefs && method === 'POST' && path.includes('/matches/') && path.endsWith('/actions'))
      return {status: 409, data: {data: null, error: {code: 'date_preferences_required', message: 'Add your date preferences before you accept a match.'}}};
    return base(path, method, data, ...rest);
  };
}`;
async function patchPreview(page) {
  await page.route('**/src/preview.js', async (route) => {
    const response = await route.fetch();
    const source = (await response.text()).replace('export function previewTransport()', 'function baseTransport()');
    await route.fulfill({response, body: source + PATCH});
  });
}
function watchExternal(page) {
  const external = [];
  page.on('request', (r) => { const u = new URL(r.url()); if (!['127.0.0.1', 'localhost'].includes(u.hostname) && u.protocol.startsWith('http')) external.push(r.url()); });
  return external;
}
async function noOverflow(page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBeTruthy();
}
async function shot(page, name, width) {
  await page.evaluate(() => { document.activeElement?.blur?.(); });
  await page.waitForTimeout(320);   // let a <=300 ms transition finish
  await page.screenshot({path: `${SHOTS}${name}-${width}.png`, fullPage: true});
}
async function home(page) {
  await page.goto('/');
  await signInMember(page);
  await expect(tabbar(page)).toBeVisible();
}

for (const width of WIDTHS) {
  test.describe(`${width}px`, () => {
    test.use({viewport: {width, height: 800}});

    test('splash first, sign-in only after the session check; resume shows the splash, never sign-in', async ({page}) => {
      await patchPreview(page);
      const external = watchExternal(page);
      await page.addInitScript(() => {
        window.__seen = [];
        new MutationObserver(() => {
          const app = document.querySelector('#app'); if (!app || !app.children.length) return;
          const state = app.querySelector('.app-splash') ? 'splash' : app.querySelector('#signin-form') ? 'signin' : app.querySelector('.p-tabbar') ? 'app' : 'other';
          if (window.__seen.at(-1) !== state) window.__seen.push(state);
        }).observe(document, {subtree: true, childList: true});
      });
      await page.goto('/');
      await expect(page.locator('#signin-form')).toBeVisible();
      expect((await page.evaluate(() => window.__seen))[0]).toBe('splash');   // the very first paint is the splash
      await signInMember(page);
      await expect(tabbar(page)).toBeVisible();
      // Back from the background: the session is re-checked behind the splash.
      await page.evaluate(() => { window.__seen = []; window.__slow = '/journey/status'; });
      await page.evaluate(() => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => true}); document.dispatchEvent(new Event('visibilitychange')); });
      await expect(page.locator('.app-splash')).toBeVisible();
      await shot(page, '01-splash', width);
      await page.evaluate(() => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => false}); document.dispatchEvent(new Event('visibilitychange')); });
      await expect(page.locator('.app-splash')).toBeHidden();
      await expect(tabbar(page)).toBeVisible();
      expect(await page.evaluate(() => window.__seen)).not.toContain('signin');   // no login flash
      expect(external).toEqual([]);
    });

    test('welcome slides on first launch only; skippable; remembered as a flag', async ({browser}) => {
      const ctx = await browser.newContext({viewport: {width, height: 800}, storageState: {cookies: [], origins: []}});
      const page = await ctx.newPage();
      await page.goto('/');
      await expect(page.getByRole('heading', {name: 'Start with your Vision'})).toBeVisible();
      await noOverflow(page);
      await shot(page, '02-welcome-1', width);
      await page.getByRole('button', {name: 'Next'}).click();
      await expect(page.getByRole('heading', {name: 'Only verified members'})).toBeVisible();
      await page.getByRole('button', {name: 'Back'}).click();
      await expect(page.getByRole('heading', {name: 'Start with your Vision'})).toBeVisible();
      await page.getByRole('button', {name: 'Next'}).click();
      await page.getByRole('button', {name: 'Next'}).click();
      await expect(page.getByRole('heading', {name: 'A few matches each week'})).toBeVisible();
      await shot(page, '02-welcome-3', width);
      await page.getByRole('button', {name: 'Get started'}).click();
      await expect(page.locator('#signin-form')).toBeVisible();
      expect(await page.evaluate(() => ({...localStorage}))).toEqual({'dhashu.welcomeSeen': '1'});
      await page.reload();
      await expect(page.locator('#signin-form')).toBeVisible();
      await expect(page.locator('.welcome')).toHaveCount(0);
      // Skip works from the first slide too.
      await page.evaluate(() => localStorage.clear()); await page.reload();
      await page.getByRole('button', {name: 'Skip'}).click();
      await expect(page.locator('#signin-form')).toBeVisible();
      await ctx.close();
    });

    test('sign-in: password eye, labelled controls, 44 px targets', async ({page}) => {
      await page.goto('/');
      const pw = page.getByLabel('Password', {exact: true});
      await expect(pw).toHaveAttribute('type', 'password');
      await expect(pw).toHaveAttribute('autocomplete', 'current-password');
      await page.getByRole('button', {name: 'Show password'}).click();
      await expect(pw).toHaveAttribute('type', 'text');
      await expect(pw).toHaveAttribute('autocomplete', 'current-password');
      await page.getByRole('button', {name: 'Hide password'}).click();
      await expect(pw).toHaveAttribute('type', 'password');
      for (const b of await page.locator('#app button:visible').all()) {
        const box = await b.boundingBox();
        expect(box.height, await b.textContent()).toBeGreaterThanOrEqual(44);
      }
      await noOverflow(page);
      await shot(page, '03-signin', width);
    });

    test('tab bar: icons + labels, terracotta active tab, 44 px, fade between tabs, skeleton on first load', async ({page}) => {
      await patchPreview(page);
      await home(page);
      const tabs = tabbar(page).getByRole('button');
      for (const t of await tabs.all()) {
        const box = await t.boundingBox();
        expect(box.height).toBeGreaterThanOrEqual(44);
        expect(box.width).toBeGreaterThanOrEqual(44);
        await expect(t.locator('svg')).toHaveCount(1);
      }
      const active = tabbar(page).locator('[aria-current="page"]');
      await expect(active).toHaveText('Home');
      expect(await active.evaluate((e) => getComputedStyle(e).color)).toBe('rgb(158, 79, 53)');
      await noOverflow(page);
      await shot(page, '04-home', width);
      await page.evaluate(() => { window.__slow = '/api/v1/reach'; });
      await tabbar(page).getByRole('button', {name: 'Reach'}).click();
      await expect(page.locator('[data-skeleton="reach"]')).toBeVisible();
      await shot(page, '05-skeleton-reach', width);
      await expect(page.locator('[data-skeleton]')).toHaveCount(0, {timeout: 8000});
      await expect(page.locator('main.screen-fade, main.screen-push')).toHaveCount(1);
      await page.evaluate(() => { window.__slow = null; });
      await noOverflow(page);
      await shot(page, '06-reach', width);
      for (const name of ['Week', 'Guru']) {
        await tabbar(page).getByRole('button', {name}).click();
        await expect(tabbar(page).locator('[aria-current="page"]')).toHaveText(name);
        await expect(page.locator('[data-skeleton]')).toHaveCount(0, {timeout: 8000});
        await noOverflow(page);
        await shot(page, `07-${name.toLowerCase()}`, width);
      }
    });

    test('toast for a confirmed save, above the tab bar; unsaved edits ask before leaving', async ({page}) => {
      await home(page);
      await page.locator('[data-ring="stats"]').click();
      await page.locator('[data-open-editor]').click();
      await page.locator('#dashboard-stats-form-lifestyle:not([open]) > summary').click();
      const weight = page.locator('input[name=weight_kg]');
      await weight.fill('71');
      // Leaving with typed edits asks first; "Keep editing" keeps the value.
      await tabbar(page).getByRole('button', {name: 'Week'}).click();
      await expect(sheet(page)).toContainText('Leave without saving?');
      await expect(sheet(page).getByRole('button', {name: 'Keep editing'})).toBeFocused();   // safe default
      await shot(page, '08-confirm-unsaved', width);
      await sheet(page).getByRole('button', {name: 'Keep editing'}).click();
      await expect(weight).toHaveValue('71');
      // Save: the button reacts at once, then the server-confirmed toast.
      await page.locator('#dashboard-stats-form [type=submit], #dashboard-stats-form button:not([type=button])').first().click();
      const toast = page.locator('p.toast.is-visible');
      await expect(toast).toContainText(/Saved/);
      const [t, bar] = [await toast.boundingBox(), await tabbar(page).boundingBox()];
      expect(t.y + t.height).toBeLessThanOrEqual(bar.y);                       // never over the tab bar
      await shot(page, '09-toast-saved', width);
      await expect(toast).toHaveCount(0, {timeout: 7000});                      // hides itself
    });

    test('confirm sheet: sign out asks first; Escape cancels; focus is trapped', async ({page}) => {
      await home(page);
      await page.locator('#profile-settings').click();
      await expect(page.getByRole('dialog', {name: 'Profile and settings'})).toBeVisible();
      await noOverflow(page);
      await shot(page, '10-settings-sheet', width);
      await page.getByRole('button', {name: 'Sign out', exact: true}).click();
      await expect(sheet(page)).toBeVisible();
      await expect(sheet(page)).toHaveAttribute('aria-modal', 'true');
      await page.keyboard.press('Tab'); await page.keyboard.press('Tab'); await page.keyboard.press('Tab');
      expect(await page.evaluate(() => !!document.activeElement.closest('.confirm-sheet'))).toBe(true);
      await shot(page, '11-confirm-signout', width);
      await page.keyboard.press('Escape');
      await expect(sheet(page)).toHaveCount(0);
      await expect(tabbar(page)).toBeVisible();                                 // still signed in
      await page.getByRole('button', {name: 'Sign out', exact: true}).click();
      await sheet(page).getByRole('button', {name: 'Sign out'}).click();
      await expect(page.locator('#signin-form')).toBeVisible();
      await expect(page.locator('#notice')).toContainText('You have signed out.');
    });

    test('offline: last saved view, read-only, with Retry; back online refreshes', async ({page}) => {
      await patchPreview(page);
      await home(page);
      await tabbar(page).getByRole('button', {name: 'Reach'}).click();
      await expect(page.locator('[data-skeleton]')).toHaveCount(0, {timeout: 8000});
      await tabbar(page).getByRole('button', {name: 'Home'}).click();
      await page.evaluate(() => { window.__offline = true; });
      await tabbar(page).getByRole('button', {name: 'Reach'}).click();
      const banner = page.locator('.offline-banner');
      await expect(banner).toContainText('Offline – showing your last saved view');
      const controls = page.locator('main.container button:not(.offline-banner button):not(#back), main.container input');
      for (const c of (await controls.all()).slice(0, 8)) await expect(c).toBeDisabled();
      await expect(tabbar(page).getByRole('button', {name: 'Home'})).toBeEnabled();
      await shot(page, '12-offline-reach', width);
      await page.evaluate(() => { window.__offline = false; });
      await banner.getByRole('button', {name: 'Retry'}).click();
      await expect(banner).toHaveCount(0);
      // A screen never opened before has no saved copy: a plain error with Retry.
      await page.evaluate(() => { window.__offline = true; });
      await tabbar(page).getByRole('button', {name: 'Guru'}).click();
      await expect(page.getByRole('alert')).toContainText('No connection');   // e2e-flow 4: catalogue words
      await page.evaluate(() => { window.__offline = false; });
      await page.getByRole('alert').getByRole('button', {name: 'Retry'}).click();
      await expect(page.getByRole('alert')).toHaveCount(0);
    });

    test('deep links: signed out waits for sign-in; signed in opens; invite opens sign-up', async ({page}) => {
      await page.goto('/');
      await expect(page.locator('#signin-form')).toBeVisible();
      await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://week'})));
      await expect(page.locator('#notice')).toContainText('Sign in to continue.');
      await expect(tabbar(page)).toHaveCount(0);                                 // member screens need sign-in
      await signInMember(page);
      await expect(tabbar(page).locator('[aria-current="page"]')).toHaveText('Week');
      await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://reach'})));
      await expect(tabbar(page).locator('[aria-current="page"]')).toHaveText('Reach');
      await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://admin'})));   // ignored
      await expect(tabbar(page).locator('[aria-current="page"]')).toHaveText('Reach');
      await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://invite/abcde-23456'})));
      await expect(page.locator('#notice')).toContainText('already have an account');
      await page.goto('/');
      await page.evaluate(() => window.dispatchEvent(new CustomEvent('dhashu:link', {detail: 'dhashu://invite/abcde-23456'})));
      await expect(page.getByLabel('Invite code (optional)')).toHaveValue('ABCDE-23456');
    });

    test('hardware back: closes the sheet, returns to Home, asks before exiting', async ({page}) => {
      await home(page);
      await page.locator('#profile-settings').click();
      expect(await page.evaluate(() => window.__dhashuBack())).toBe('close-sheet');
      await expect(page.locator('.p-sheet')).toHaveCount(0);
      await tabbar(page).getByRole('button', {name: 'Reach'}).click();
      expect(await page.evaluate(() => window.__dhashuBack())).toBe('home-tab');
      await expect(tabbar(page).locator('[aria-current="page"]')).toHaveText('Home');
      await page.locator('#p-avatar').click();                                   // an inner screen: visible Back
      await expect(page.getByRole('button', {name: 'Back to the previous screen'})).toBeVisible();
      expect(await page.evaluate(() => window.__dhashuBack())).toBe('pop');
      await expect(tabbar(page).locator('[aria-current="page"]')).toHaveText('Home');
      const exit = page.evaluate(() => window.__dhashuBack());
      await expect(sheet(page)).toContainText('Exit DhaShu?');
      await shot(page, '13-exit-confirm', width);
      await sheet(page).getByRole('button', {name: 'Stay'}).click();
      expect(await exit).toBe('exit');
      await expect(tabbar(page)).toBeVisible();
    });

    test('success moment after a lock-in, with one next action', async ({page}) => {
      await home(page);
      await tabbar(page).getByRole('button', {name: 'Week'}).click();
      await page.locator('.p-event-card').filter({hasText: 'Match 1'}).first().click();
      await page.getByRole('button', {name: 'Interested'}).click();
      await expect(page.getByRole('heading', {name: 'It is a match'})).toBeVisible();
      await expect(page.locator('.success-screen button')).toHaveCount(1);
      await noOverflow(page);
      await shot(page, '14-success-match', width);
      await page.getByRole('button', {name: 'Plan your date'}).click();
      await expect(page.locator('.pair-context > summary')).toBeVisible();
    });

    test('date preferences fit a phone: one column, wrapping chips, nothing cut off', async ({page}) => {
      await patchPreview(page);
      await home(page);
      await page.evaluate(() => { window.__needPrefs = true; });
      await tabbar(page).getByRole('button', {name: 'Week'}).click();
      await page.locator('.p-event-card').filter({hasText: 'Match 1'}).first().click();
      await page.getByRole('button', {name: 'Interested'}).click();
      await expect(page.getByRole('heading', {name: 'Your date preferences'})).toBeVisible();
      await noOverflow(page);
      const form = await page.locator('#date-prefs-form').boundingBox();
      for (const chip of await page.locator('#date-prefs-form .checkbox-row').all()) {
        const box = await chip.boundingBox();
        expect(box.x).toBeGreaterThanOrEqual(form.x - 1);
        expect(box.x + box.width).toBeLessThanOrEqual(form.x + form.width + 1);
        expect(box.height).toBeGreaterThanOrEqual(44);
      }
      await shot(page, '15-date-preferences', width);
    });
  });
}

test('release CSP: inline style attributes are re-applied through the CSSOM', async ({page}) => {
  await page.goto('/');
  const result = await page.evaluate(async () => {
    const {applyInlineStyles} = await import('/src/ui/cspStyles.js');
    // A document with the release policy (style-src 'self', no 'unsafe-inline').
    const frame = document.createElement('iframe');
    frame.srcdoc = `<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src 'self'; style-src 'self'"><div id="h"></div>`;
    await new Promise((r) => { frame.onload = r; document.body.appendChild(frame); });
    const doc = frame.contentDocument;
    doc.getElementById('h').innerHTML = '<p style="margin-top:17px;margin-bottom:0">x</p>';
    const p = doc.querySelector('p');
    const attr = p.getAttribute('style');
    const blocked = getComputedStyle(p).marginTop;   // the attribute is there, but the policy dropped it
    const n = applyInlineStyles(doc.body);
    return {attr, blocked, n, applied: frame.contentWindow.getComputedStyle(p).marginTop};
  });
  expect(result.attr).toContain('margin-top:17px');
  expect(result.blocked).not.toBe('17px');
  expect(result).toMatchObject({n: 1, applied: '17px'});
});

test('reduced motion: no animation on screen changes', async ({browser}) => {
  const ctx = await browser.newContext({reducedMotion: 'reduce', storageState: {cookies: [], origins: [{origin: 'http://127.0.0.1:5173', localStorage: [{name: 'dhashu.welcomeSeen', value: '1'}]}]}});
  const page = await ctx.newPage();
  await home(page);
  await tabbar(page).getByRole('button', {name: 'Guru'}).click();
  await expect(page.locator('main.screen-fade, main.screen-push, main.screen-pop')).toHaveCount(0);
  const duration = await page.locator('.p-tab').first().evaluate((e) => getComputedStyle(e).transitionDuration);
  expect(duration.split(',').every((d) => parseFloat(d) <= 0.001)).toBe(true);
  await ctx.close();
});
