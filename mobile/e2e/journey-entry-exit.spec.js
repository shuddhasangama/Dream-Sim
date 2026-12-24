// e2e-flow: one member from first open to exit, at 320 / 375 / 414 px, in the preview
// app (mocked API, no backend). Screenshots: dev-reports/e2e-flow/screens/ (local only).
//   first open -> welcome -> sign-up (phone + OTP) -> Vision -> Stats -> Chemistry ->
//   Verification -> "Save and continue later" -> sign out -> sign in -> Home -> REACH ->
//   Week -> match (lock-in moment) -> date planning -> Settings (all groups, notification
//   choices) -> Report a problem -> forgot password -> session expiry returns to the same
//   screen -> locked account screen -> update screen -> delete account (grace) -> sign out.
// quick-fixes item 17 (owner, 2 Dec; markup changed, same intent): the match button now reads "Interested" (was "Like").
import {test, expect} from '@playwright/test';
import {signInMember, signUpWithCode, openCodeSignIn, PREVIEW_CODE} from './fixtures/auth.js';

const WIDTHS = [320, 375, 414];
const SHOTS = '../dev-reports/e2e-flow/screens/';
const tabbar = (page) => page.locator('.p-tabbar');
const sheet = (page) => page.getByRole('alertdialog');

// Wraps the preview transport: window.__expire answers member calls with 401, window.__locked
// with 403 account_locked (both exactly as the real server does).
const PATCH = `
export function previewTransport() {
  const base = baseTransport();
  return async (path, method, data, ...rest) => {
    const member = !path.includes('/auth/') && !path.includes('/catalog/');
    // A really expired session: the call is refused AND the refresh is refused.
    if (window.__expire && path.endsWith('/auth/refresh')) { window.__expire = false; return {status: 401, data: {data: null, error: {code: 'authentication_required', message: 'Sign in again.'}}}; }
    if (window.__expire && member) return {status: 401, data: {data: null, error: {code: 'authentication_required', message: 'Sign in to continue.'}}};
    if (window.__locked && member) return {status: 403, data: {data: null, error: {code: 'account_locked', message: 'Account locked.'}}};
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
const external = (page) => { const list = []; page.on('request', (r) => { const u = new URL(r.url()); if (u.protocol.startsWith('http') && !['127.0.0.1', 'localhost'].includes(u.hostname)) list.push(r.url()); }); return list; };
async function fits(page) { expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBeTruthy(); }
async function shot(page, name, width) {
  await page.evaluate(() => document.activeElement?.blur?.());
  await page.waitForTimeout(320);
  await fits(page);
  await page.screenshot({path: `${SHOTS}${name}-${width}.png`, fullPage: true});
}

for (const width of WIDTHS) {
  test.describe(`${width}px`, () => {
    test.use({viewport: {width, height: 800}});

    test('new member: first open, welcome, sign-up steps, save and continue later', async ({browser}) => {
      const ctx = await browser.newContext({viewport: {width, height: 800}, storageState: {cookies: [], origins: []}});
      const page = await ctx.newPage();
      const calls = external(page);
      await page.goto('/');
      await expect(page.getByRole('heading', {name: 'Start with your Vision'})).toBeVisible();
      await shot(page, '01-welcome', width);
      await page.getByRole('button', {name: 'Skip'}).click();
      await page.getByRole('button', {name: 'Sign up', exact: true}).click();
      await shot(page, '02-signup-phone', width);
      await signUpWithCode(page);
      await expect(page.getByRole('heading', {name: 'Step 1 of 4 · Vision'})).toBeVisible();
      await expect(page.getByRole('progressbar', {name: 'Profile setup progress'})).toHaveAttribute('aria-valuenow', '1');
      await shot(page, '03-signup-vision', width);
      await page.getByRole('button', {name: 'Family', exact: true}).click();
      await page.getByRole('button', {name: 'Continue to Stats'}).click();
      await expect(page.getByRole('heading', {name: 'Step 2 of 4 · Stats'})).toBeVisible();
      // dec3 D (deliberately changed): the Stats step also has an "answered" bar, so the step meter is named, as on line 63
      await expect(page.getByRole('progressbar', {name: 'Profile setup progress'})).toHaveAttribute('aria-valuenow', '2');
      await shot(page, '04-signup-stats', width);
      // Save and continue later: the server remembers the step; the member sees where they will return.
      await page.getByRole('button', {name: 'Save and continue later'}).click();
      await expect(page.getByRole('heading', {name: 'Your progress is saved'})).toBeVisible();
      await expect(page.locator('.signup-paused')).toContainText('Stats');
      await shot(page, '05-signup-paused', width);
      await page.getByRole('button', {name: 'Continue now'}).click();
      await expect(page.getByRole('heading', {name: 'Step 2 of 4 · Stats'})).toBeVisible();
      await page.getByRole('button', {name: 'Save and continue later'}).click();
      await page.getByRole('button', {name: 'Sign out for now'}).click();
      await sheet(page).getByRole('button', {name: 'Sign out'}).click();
      await expect(page.locator('#signin-form')).toBeVisible();
      await expect(page.locator('#notice')).toContainText('Your progress is saved');
      expect(calls).toEqual([]);
      await ctx.close();
    });

    test('member: sign in, Home, REACH, Week, match, date planning', async ({page}) => {
      const calls = external(page);
      await page.goto('/');
      await signInMember(page);
      await expect(tabbar(page)).toBeVisible();
      await shot(page, '10-home', width);
      await tabbar(page).getByRole('button', {name: 'Reach'}).click();
      await expect(page.locator('[data-skeleton]')).toHaveCount(0, {timeout: 8000});
      await shot(page, '11-reach', width);
      await tabbar(page).getByRole('button', {name: 'Week'}).click();
      await page.locator('.p-event-card').filter({hasText: 'Match 1'}).first().click();
      await page.getByRole('button', {name: 'Interested'}).click();
      await expect(page.getByRole('heading', {name: 'It is a match'})).toBeVisible();
      await shot(page, '12-match', width);
      await page.getByRole('button', {name: 'Plan your date'}).click();
      await expect(page.locator('.pair-context > summary')).toBeVisible();
      await expect(tabbar(page).getByRole('button', {name: 'Reach'})).toHaveCount(0);   // REACH pauses at lock-in (rule)
      await page.locator('#to-calendar').click();
      await expect(page.getByRole('heading', {name: /Plan your date|Date preferences|Choose your times/})).toBeVisible();
      await expect(page.getByRole('button', {name: 'Back to the previous screen'})).toBeVisible();   // every inner screen can be left
      await shot(page, '13-date-planning', width);
      await page.getByRole('button', {name: 'Back to the previous screen'}).click();
      await expect(tabbar(page).locator('[aria-current="page"]')).toHaveText('Week');
      expect(calls).toEqual([]);
    });

    test('settings: every group, notification choices saved, report a problem', async ({page}) => {
      await page.goto('/');
      await signInMember(page);
      await page.locator('#profile-settings').click();
      await page.getByRole('button', {name: 'All settings'}).click();
      await expect(page.getByRole('heading', {name: 'Settings', level: 1})).toBeVisible();
      for (const h of ['Account', 'Security', 'Privacy', 'Notifications', 'Help', 'About', 'Delete account']) {
        await expect(page.getByRole('heading', {name: h, level: 2, exact: true})).toBeVisible();
      }
      await expect(page.locator('#settings-version')).toHaveText('1.0.0');
      await shot(page, '20-settings', width);
      const news = page.locator('#settings-notifications input[name=notify_news]');
      await expect(news).toBeChecked();
      await news.uncheck();
      await page.getByRole('button', {name: 'Save notification choices'}).click();
      await expect(page.locator('#settings-notifications [role=status]')).toHaveText('Saved.');
      await expect(page.locator('p.toast.is-visible')).toContainText('Saved');
      await expect(news).not.toBeChecked();
      // Help: FAQ opens, support address shown.
      await page.getByText('How does matching work?').click();
      await expect(page.getByText('a date opens only when you both say yes')).toBeVisible();
      await expect(page.getByRole('link', {name: /Contact support/})).toHaveAttribute('href', 'mailto:hello@dhashu.com');
      // Report a problem: checked before sending; typed text kept; then sent.
      await page.getByRole('button', {name: /Report a problem/}).click();
      await expect(page.getByRole('heading', {name: 'Report a problem'})).toBeVisible();
      await page.getByLabel(/What happened/).fill('short');
      await page.getByRole('button', {name: 'Send report'}).click();
      await expect(page.locator('#report-message')).toHaveAttribute('aria-invalid', 'true');
      await expect(page.locator('#report-message')).toBeFocused();
      await expect(page.locator('#report-message')).toHaveValue('short');
      await shot(page, '21-report-error', width);
      await page.getByLabel(/What happened/).fill('The Week tab did not load after I changed my Stats.');
      await page.getByRole('button', {name: 'Send report'}).click();
      await expect(page.getByRole('heading', {name: 'Thank you'})).toBeVisible();
      await shot(page, '22-report-sent', width);
      await page.getByRole('button', {name: 'Back to Settings'}).click();
      await expect(page.getByRole('heading', {name: 'Settings', level: 1})).toBeVisible();
      // Sign out of all devices asks first.
      await page.getByRole('button', {name: /Sign out of all devices/}).click();
      await expect(sheet(page)).toContainText('Sign out of all devices?');
      await sheet(page).getByRole('button', {name: 'Sign out everywhere'}).click();
      await expect(page.locator('#notice')).toContainText('signed out on all devices');
    });

    test('forgot password from the sign-in screen, through the code to a new password', async ({page}) => {
      await page.goto('/?passwordFlow=1');
      await openCodeSignIn(page);
      await page.getByRole('button', {name: 'Send recovery code'}).click();
      await page.getByLabel('Verification code').fill(PREVIEW_CODE);   // forms A2: submits itself at 6 digits
      await expect(page.getByRole('heading', {name: 'Set your password'})).toBeVisible();
      await expect(page.locator('#password-form input[name=password]')).toHaveAttribute('autocomplete', 'new-password');
      await page.locator('#password-form input[name=password]').fill('a new long passphrase');
      await page.locator('#password-form input[name=confirmation]').fill('a different passphrase');
      await page.getByRole('button', {name: 'Save password and continue'}).click();
      await expect(page.getByRole('alert')).toContainText('Passwords do not match.');
      await expect(page.locator('#password-form input[name=password]')).toBeVisible();
      await shot(page, '30-new-password', width);
    });

    test('expired session returns to the same screen after sign-in; locked account gets a clear screen', async ({page}) => {
      await patchPreview(page);
      await page.goto('/');
      await signInMember(page);
      await tabbar(page).getByRole('button', {name: 'Guru'}).click();
      await expect(tabbar(page).locator('[aria-current="page"]')).toHaveText('Guru');
      await page.evaluate(() => { window.__expire = true; });
      await tabbar(page).getByRole('button', {name: 'Week'}).click();
      await expect(page.locator('#signin-form')).toBeVisible();
      await expect(page.getByRole('alert')).toContainText('Please sign in again');
      await shot(page, '40-session-expired', width);
      await signInMember(page);
      await expect(tabbar(page).locator('[aria-current="page"]')).toHaveText('Week');   // back where they were
      await page.evaluate(() => { window.__locked = true; });
      await tabbar(page).getByRole('button', {name: 'Guru'}).click();
      await expect(page.getByRole('heading', {name: 'Your account is locked'})).toBeVisible();
      await expect(page.getByRole('link', {name: 'Contact support'})).toHaveAttribute('href', 'mailto:hello@dhashu.com');
      await shot(page, '41-account-locked', width);
      await page.evaluate(() => { window.__locked = false; });
      await page.getByRole('button', {name: 'Back to sign in'}).click();
      await expect(page.locator('#signin-form')).toBeVisible();
    });

    test('a build older than the minimum version shows "Update DhaShu"', async ({page}) => {
      await page.addInitScript(() => { globalThis.__previewMinVersion = '9.0.0'; });
      await page.goto('/');
      await expect(page.getByRole('heading', {name: 'Update DhaShu'})).toBeVisible();
      await expect(page.getByRole('button', {name: 'Update now'})).toBeVisible();
      await expect(page.locator('#signin-form')).toHaveCount(0);
      await shot(page, '50-update-required', width);
    });

    test('exit: delete account with a 30-day grace, then cancel; sign out', async ({page}) => {
      await page.goto('/');
      await signInMember(page);
      await page.locator('#profile-settings').click();
      await page.getByRole('button', {name: 'All settings'}).click();
      await page.locator('#settings-delete').click();
      await expect(sheet(page)).toContainText('30 days');
      await sheet(page).getByRole('button', {name: 'Continue'}).click();
      await expect(page.getByRole('heading', {name: 'Delete your account'})).toBeVisible();
      await shot(page, '60-delete-account', width);
      await page.getByRole('button', {name: 'Keep my account'}).click();
      await expect(page.getByRole('heading', {name: 'Settings', level: 1})).toBeVisible();
      await page.locator('#settings-signout').click();                          // back on Settings after keeping the account
      await sheet(page).getByRole('button', {name: 'Sign out'}).click();
      await expect(page.locator('#signin-form')).toBeVisible();
      await shot(page, '61-signed-out', width);
    });
  });
}

// e2e-flow 14: the phone's font size and landscape. Android's WebView scales text by the
// system font size; 130 % text on a 320 px phone lays out like a 246 px viewport, which
// is what is checked here (no sideways scrolling, tab bar and buttons still usable).
for (const [name, viewport] of [['large-text', {width: 246, height: 640}], ['landscape', {width: 844, height: 390}]]) {
  test(`layouts hold with ${name}`, async ({browser}) => {
    const ctx = await browser.newContext({viewport, storageState: {cookies: [], origins: [{origin: 'http://127.0.0.1:5173', localStorage: [{name: 'dhashu.welcomeSeen', value: '1'}]}]}});
    const page = await ctx.newPage();
    await page.goto('/');
    await fits(page);
    await signInMember(page);
    await expect(tabbar(page)).toBeVisible();
    for (const tab of ['Home', 'Reach', 'Week', 'Guru']) {
      await tabbar(page).getByRole('button', {name: tab}).click();
      await expect(page.locator('[data-skeleton]')).toHaveCount(0, {timeout: 8000});
      await fits(page);
      for (const t of await tabbar(page).getByRole('button').all()) expect((await t.boundingBox()).height).toBeGreaterThanOrEqual(44);
    }
    await page.locator('#profile-settings').click();
    await page.getByRole('button', {name: 'All settings'}).click();
    await fits(page);
    await page.screenshot({path: `${SHOTS}70-${name}-settings.png`, fullPage: true});
    await ctx.close();
  });
}

// e2e-flow A.3: the exit steps in the app (interview -> private feedback -> cool-off ->
// re-entry refused until the cool-off ends), mounted on the preview transport.
for (const width of WIDTHS) {
  test(`exit steps for a relationship at ${width}px`, async ({page}) => {
    await page.setViewportSize({width, height: 800});
    await page.goto('/');
    await signInMember(page);
    await expect(tabbar(page)).toBeVisible();
    await page.evaluate(async () => {
      const {Session} = await import('/src/session.js');
      const {previewTransport} = await import('/src/preview.js');
      const screen = await import('/src/screens/exit.js');
      const send = previewTransport();
      await send('/api/v1/auth/password/login', 'POST', {destination: '+919876543210', password: 'x'});
      const session = new Session(send, {read: async () => null, write: async () => {}, clear: async () => {}}, undefined, {cookieAuth: true});
      const root = document.querySelector('main.container');
      let data = await screen.load(session, {coupleId: 'couple-preview', stage: 'relationship'});
      let busy = false;
      const paint = () => { root.innerHTML = screen.render({data, safe: (v) => String(v ?? '').replace(/[&<>"']/g, ''), busy}); screen.bind(root, {session, data, params: data.params, patch: (n) => { data = n; }, refreshJourney: async () => {}, navigateTo: () => {}, run: async (fn) => { busy = true; paint(); try { await fn(); } finally { busy = false; paint(); } }}); };
      paint();
    });
    await expect(page.getByRole('heading', {name: 'End the relationship'})).toBeVisible();
    await shot(page, `80-exit-intro`, width);
    await page.locator('#exit-start').click();
    await sheet(page).getByRole('button', {name: 'End relationship'}).click();
    // feat-exit (behaviour replaced): one-sided. Starting is the starter's acknowledgement; the partner
    // has 72 hours to respond and cannot block it; then the 14-day cool-off starts on its own.
    await expect(page.getByRole('heading', {name: 'Ending your relationship'})).toBeVisible();
    await expect(page.getByRole('button', {name: 'I acknowledge the exit interview'})).toHaveCount(0);
    await expect(page.locator('.exit-steps')).toContainText('3 days to respond');
    await page.evaluate(() => { globalThis.__exitWindowPassed = true; });          // the partner's 72 hours pass
    await page.evaluate(async () => {                                              // re-read the exit, as the app does on open
      const {Session} = await import('/src/session.js');
      const {previewTransport} = await import('/src/preview.js');
      const screen = await import('/src/screens/exit.js');
      const send = previewTransport();
      await send('/api/v1/auth/password/login', 'POST', {destination: '+919876543210', password: 'x'});
      const session = new Session(send, {read: async () => null, write: async () => {}, clear: async () => {}}, undefined, {cookieAuth: true});
      await send('/api/v1/couples/couple-preview/exits', 'POST', {stage: 'relationship'});
      const root = document.querySelector('main.container');
      let data = await screen.load(session, {coupleId: 'couple-preview', exitId: 'couple-preview:exit', stage: 'relationship'});
      const paint = () => { root.innerHTML = screen.render({data, safe: (v) => String(v ?? '').replace(/[&<>"']/g, ''), busy: false}); screen.bind(root, {session, data, params: data.params, patch: (n) => { data = n; paint(); }, refreshJourney: async () => {}, navigateTo: () => {}, run: async (fn) => { await fn(); paint(); }}); };
      paint();
    });
    await expect(page.locator('.exit-steps')).toContainText('Ends');
    await page.getByRole('button', {name: 'Return to matching'}).click();
    await expect(page.getByRole('alert')).toContainText('Cool-off in progress');   // the rule, in catalogue words
    await shot(page, `81-exit-cooloff`, width);
  });
}
