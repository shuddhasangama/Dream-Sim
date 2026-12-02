// admin-fixes item 10: the "Golden thread" administrator sign-in page at 1280 / 1024 / 768 / 390 px.
// The real template, CSS and JS; the sign-in API answers like the real one (generic 401, 429 with the wait,
// a slow success). Checks the layout, the password eye, every state and reduced motion. Screenshots to the
// test output folder.
import {test, expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

const base = new URL('../../admin_dashboard/', import.meta.url);

async function open(page, answers = {}) {
  const state = {logins: 0, signedIn: false, expireNext: false};
  await page.route(/\/admin-preview(\?.*)?$/, (r) => r.fulfill({contentType: 'text/html', body: readFileSync(new URL('templates/dashboard.html', base), 'utf8')}));
  await page.route(/\/static\//, (r) => {
    const name = new URL(r.request().url()).pathname.replace('/static/', '');
    const type = name.endsWith('.js') ? 'text/javascript' : name.endsWith('.css') ? 'text/css' : name.endsWith('.svg') ? 'image/svg+xml' : name.endsWith('.png') ? 'image/png' : 'font/ttf';
    return r.fulfill({contentType: type, body: readFileSync(new URL('static/' + name, base))});
  });
  await page.route(/\/api\//, async (r) => {
    const path = new URL(r.request().url()).pathname;
    if (path === '/api/login') {
      state.logins += 1;
      const body = r.request().postDataJSON();
      if (answers.slow) await new Promise((res) => setTimeout(res, 700));
      if (body.password === 'locked') return r.fulfill({status: 429, json: {error: 'Too many tries. Try again in 12 minutes.', code: 'throttled', retry_after_minutes: 12}});
      if (body.password !== 'right-password') return r.fulfill({status: 401, json: {error: 'Sign-in details or authenticator code were not accepted.'}});
      state.signedIn = true;
      return r.fulfill({json: {ok: true}});
    }
    if (!state.signedIn || (state.expireNext && path !== '/api/session')) { state.signedIn = state.signedIn && !state.expireNext; return r.fulfill({status: 401, json: {error: 'Sign in again.'}}); }
    if (path === '/api/session') return r.fulfill({json: {email: 'owner@example.test', role: 'owner', sections: ['overview', 'users'], csrf: 's'}});
    return r.fulfill({json: {generated_at: 1796200000, metrics: [], groups: [], funnel: [], rows: [], has_more: false, health: []}});
  });
  await page.goto('/admin-preview');
  await expect(page.locator('#login')).toBeVisible();
  return state;
}
const fill = async (page, password) => {
  await page.locator('#email').fill('owner@example.test');
  await page.locator('#password').fill(password);
  await page.locator('#code').fill('123456');
};

for (const width of [1280, 1024, 768, 390]) {
  test.describe(`sign-in at ${width} px`, () => {
    test.use({viewport: {width, height: 860}});
    test('layout, art, card, no sideways scroll', async ({page}, info) => {
      await open(page);
      await expect(page.locator('.thread-title')).toHaveText('Two paths. One thread.');
      await expect(page.locator('.thread-title em')).toHaveText('thread.');
      await expect(page.getByRole('heading', {name: 'Administrator sign in'})).toBeVisible();
      await expect(page.locator('.thread-lines path')).toHaveCount(2);
      const card = await page.locator('.login-card').boundingBox();
      expect(card.x).toBeGreaterThanOrEqual(0); expect(card.x + card.width).toBeLessThanOrEqual(width + 1);
      if (width >= 1024) expect(card.x).toBeGreaterThan(width / 2 - 40);          // the card sits on the right
      else expect(card.width).toBeGreaterThan(width - 60);                          // full width on narrow screens
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
      expect(await page.evaluate(() => getComputedStyle(document.querySelector('.thread-title')).fontFamily)).toContain('Newsreader');
      await page.waitForTimeout(900);
      await page.screenshot({path: info.outputPath(`login-${width}.png`), fullPage: true});
    });
  });
}

test.describe('sign-in states (1280 px)', () => {
  test.use({viewport: {width: 1280, height: 860}});
  test('eye toggle, generic error, lockout wait, one spinner while busy, then the workspace', async ({page}) => {
    const state = await open(page, {slow: true});
    const eye = page.getByRole('button', {name: 'Show password'});
    await page.locator('#password').fill('secret');
    await eye.click();
    await expect(page.locator('#password')).toHaveAttribute('type', 'text');
    await expect(page.getByRole('button', {name: 'Hide password'})).toHaveAttribute('aria-pressed', 'true');
    await page.getByRole('button', {name: 'Hide password'}).click();
    await expect(page.locator('#password')).toHaveAttribute('type', 'password');
    await fill(page, 'wrong');
    await page.getByRole('button', {name: 'Open dashboard'}).click();
    await expect(page.locator('.login-submit')).toHaveAttribute('aria-busy', 'true');
    await expect(page.locator('.login-submit .spinner')).toBeVisible();
    await expect(page.locator('.login-submit')).toBeDisabled();
    await expect(page.locator('#login-error')).toHaveText('Sign-in details or authenticator code were not accepted.');
    await expect(page.locator('.login-submit .spinner')).toBeHidden();
    const error = await page.locator('#login-error').boundingBox(), button = await page.locator('.login-submit').boundingBox();
    expect(error.y).toBeLessThan(button.y);                                         // the message sits above the button
    await fill(page, 'locked');
    await page.getByRole('button', {name: 'Open dashboard'}).click();
    await expect(page.locator('#login-error')).toHaveText('Too many tries. Try again in 12 minutes.');
    await fill(page, 'right-password');
    await page.getByRole('button', {name: 'Open dashboard'}).click();
    await expect(page.locator('#workspace')).toBeVisible();
    expect(state.logins).toBe(3);
  });

  test('a session that ends while working says so on the sign-in page', async ({page}) => {
    const state = await open(page);
    await fill(page, 'right-password');
    await page.getByRole('button', {name: 'Open dashboard'}).click();
    await expect(page.locator('#workspace')).toBeVisible();
    state.expireNext = true;
    await page.getByRole('button', {name: 'Refresh report'}).click();
    await expect(page.locator('#login')).toBeVisible();
    await expect(page.locator('#login-notice')).toHaveText('Your session ended. Sign in again to continue.');
  });
});

test.describe('reduced motion', () => {
  test.use({viewport: {width: 1280, height: 860}, reducedMotion: 'reduce'});
  test('the lines are shown complete and nothing animates', async ({page}) => {
    await open(page);
    const line = await page.evaluate(() => { const p = getComputedStyle(document.querySelector('.thread-coral')); return {offset: p.strokeDashoffset, anim: p.animationName}; });
    expect(['0', '0px']).toContain(line.offset);
    expect(line.anim).toBe('none');
    expect(await page.evaluate(() => getComputedStyle(document.querySelector('.login-card')).animationName)).toBe('none');
  });
});
