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
      if (body.password === 'locked') return r.fulfill({status: 429, json: {error: 'Too many attempts. Try again in 12 minutes.', code: 'throttled', retry_after_minutes: 12}});
      if (body.password === 'down') return r.abort('internetdisconnected');
      if (body.password === 'broken') return r.fulfill({status: 500, contentType: 'text/html', body: '<h1>Internal Server Error</h1> Traceback psycopg2 owner@example.test'});
      if (body.password !== 'right-password' || body.code === '999999') return r.fulfill({status: 401, json: {error: 'Email, password or code is incorrect.', code: 'invalid_credentials'}});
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
    // dec3 (owner, 3 Dec; wording deliberately changed): the page's own copy for each answer.
    await expect(page.locator('#login-error')).toHaveText('Email, password or code is incorrect.');
    await expect(page.locator('.login-submit .spinner')).toBeHidden();
    const error = await page.locator('#login-error').boundingBox(), button = await page.locator('.login-submit').boundingBox();
    expect(error.y).toBeLessThan(button.y);                                         // the message sits above the button
    await fill(page, 'locked');
    await page.getByRole('button', {name: 'Open dashboard'}).click();
    await expect(page.locator('#login-error')).toHaveText('Too many attempts. Try again in 12 minutes.');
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
    // dec3: the first report load must finish before the next request is made to expire (Refresh is disabled
    // while a load runs), otherwise that in-flight load takes the expiry instead of the Refresh tap.
    await expect(page.getByRole('button', {name: 'Refresh report'})).toBeEnabled();
    state.expireNext = true;
    await page.getByRole('button', {name: 'Refresh report'}).click();
    await expect(page.locator('#login')).toBeVisible();
    // dec3 (owner, deliberately changed): one wording for every ended session.
    await expect(page.locator('#login-notice')).toHaveText('Session ended, please sign in again.');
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

// dec3 (owner, 3 Dec): field hints, each error under its own field, plain sign-in messages, nothing leaked.
test.describe('sign-in messages (1280 px)', () => {
  test.use({viewport: {width: 1280, height: 860}});
  const err = (page, id) => page.locator(`#${id}-error`);

  test('labels stay, placeholders are readable hints', async ({page}) => {
    await open(page);
    await expect(page.getByLabel('Email')).toHaveAttribute('placeholder', 'you@dhashu.com');
    await expect(page.getByLabel('Password', {exact: true})).toHaveAttribute('placeholder', 'Enter your password');
    const colour = await page.locator('#email').evaluate((e) => getComputedStyle(e, '::placeholder').color);
    expect(colour).toBe('rgb(107, 96, 91)');                                         // #6B605B: lighter than text, 6.2:1 on white
    await expect(page.getByRole('button', {name: 'Show password'}).locator('svg')).toBeVisible();   // our own eye icon
  });

  test('empty and badly shaped fields: red under each field, linked and announced; nothing is sent', async ({page}) => {
    const state = await open(page);
    await page.getByRole('button', {name: 'Open dashboard'}).click();
    await expect(err(page, 'email')).toHaveText('Enter your email.');
    await expect(err(page, 'password')).toHaveText('Enter your password.');
    await expect(err(page, 'code')).toHaveText('Enter the 6-digit code from your authenticator app.');
    await expect(page.locator('#email')).toBeFocused();                              // the first problem
    for (const id of ['email', 'password', 'code']) {
      await expect(page.locator('#' + id)).toHaveAttribute('aria-invalid', 'true');
      expect(await page.locator('#' + id).getAttribute('aria-describedby')).toContain(`${id}-error`);
      await expect(err(page, id)).toHaveAttribute('aria-live', 'polite');
      await expect(err(page, id).locator('svg')).toBeVisible();                      // icon
      expect(await err(page, id).evaluate((e) => getComputedStyle(e).color)).toBe('rgb(159, 47, 30)');
      await expect.poll(() => page.locator('#' + id).evaluate((e) => getComputedStyle(e).borderTopColor)).toBe('rgb(159, 47, 30)');   // after the 150 ms fade
    }
    // right under its own field
    const email = await page.locator('#email').boundingBox(), emailErr = await err(page, 'email').boundingBox(), pw = await page.locator('#password').boundingBox();
    expect(emailErr.y).toBeGreaterThan(email.y + email.height - 1); expect(emailErr.y).toBeLessThan(pw.y);
    await page.locator('#email').fill('not-an-email');
    await expect(err(page, 'email')).toBeHidden();                                   // clears as soon as it is edited
    await expect(page.locator('#email')).not.toHaveAttribute('aria-invalid', 'true');
    await expect.poll(() => page.locator('#email').evaluate((e) => getComputedStyle(e).borderTopColor)).not.toBe('rgb(159, 47, 30)');   // after the 150 ms fade
    await page.getByRole('button', {name: 'Open dashboard'}).click();
    await expect(err(page, 'email')).toHaveText('Enter a valid email, like you@dhashu.com.');
    expect(state.logins).toBe(0);
  });

  test('sign-in answers: one message above the button, never a server text or which part was wrong', async ({page}) => {
    await open(page);
    const tryWith = async (password, code = '123456') => {
      await page.locator('#email').fill('owner@example.test'); await page.locator('#password').fill(password); await page.locator('#code').fill(code);
      await page.locator('#code').press('Enter');                                    // Enter submits
    };
    const cases = [['wrong', '123456', 'Email, password or code is incorrect.'],
      ['right-password', '999999', 'Email, password or code is incorrect.'],             // wrong code: the same message
      ['locked', '123456', 'Too many attempts. Try again in 12 minutes.'],
      ['down', '123456', "Can't reach the server. Check your connection and try again."],
      ['broken', '123456', "Can't reach the server. Check your connection and try again."]];
    for (const [password, code, message] of cases) {
      await tryWith(password, code);
      await expect(page.locator('#login-error'), password).toHaveText(message);
      await expect(page.locator('#login-error')).toHaveAttribute('role', 'alert');
      const text = await page.locator('#login-card, .login-card').first().innerText();
      for (const leak of ['Traceback', 'psycopg2', 'Internal Server Error', 'Failed to fetch', 'owner@example.test']) expect(text, password).not.toContain(leak);
      const box = await page.locator('#login-error').boundingBox(), button = await page.locator('.login-submit').boundingBox();
      expect(box.y).toBeLessThan(button.y);
      await page.locator('#password').fill('x');                                     // editing clears it
      await expect(page.locator('#login-error')).toBeEmpty();
    }
  });

  test('busy: one tap only, no double sign-in', async ({page}) => {
    const state = await open(page, {slow: true});
    await fill(page, 'right-password');
    await page.locator('.login-submit').dblclick();
    await page.locator('#code').press('Enter').catch(() => {});
    await expect(page.locator('#workspace')).toBeVisible();
    expect(state.logins).toBe(1);
  });
});

