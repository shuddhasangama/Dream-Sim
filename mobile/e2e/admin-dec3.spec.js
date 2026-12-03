// dec3 batch (admin): the real template, CSS and JS are served; the API answers synthetic data.
// 1. CI #96 flake root cause: opening a member kept the previous Users table on screen until the member
//    answered, so "#report table" could still be the list. A different view now swaps to a skeleton at once.
import {test, expect} from '@playwright/test';
import {readFileSync} from 'node:fs';
import {openAdmin as openMock, go} from './fixtures/adminMock.js';

const RULES = JSON.parse(readFileSync(new URL('./fixtures/rulesPage.json', import.meta.url), 'utf8'));
const ALL = ['overview', 'users', 'sessions', 'checks', 'marketing', 'audit', 'activities', 'markets', 'waitlist', 'problems', 'guru', 'signzy', 'payments', 'providers', 'rules'];
// The shared mock plus the Verification rules answer (its own fixture), registered after the mock so it wins.
async function openAll(page) {
  const state = await openMock(page, {sections: ALL});
  await page.route('**/api/reports/rules**', (r) => r.fulfill({json: {...RULES.page, history: []}}));
  return state;
}

export const adminNav = (page, s) => page.locator(`#navigation button[data-section="${s}"]`);
const base = new URL('../../admin_dashboard/', import.meta.url);
const now = 1796000000;
const SECTIONS = ['overview', 'users', 'sessions', 'checks', 'marketing', 'audit', 'activities', 'markets', 'waitlist', 'problems', 'guru', 'signzy', 'payments', 'resets', 'providers'];
const people = Array.from({length: 20}, (_, i) => ({user_id: `synthetic-member-${String(i).padStart(2, '0')}`, journey_state: 'onboarding', bgv_status: 'declared',
  phone: '•••• ' + String(1000 + i), city: 'Bangalore', created_at: now, last_seen_at: now, auth_enabled: true, verified_phone: true}));

export function adminApi(path, state) {
  const g = {generated_at: now};
  if (path === '/api/session') return state.signedOut ? null : {email: 'admin@example.test', role: 'owner', sections: SECTIONS, csrf: 'synthetic', payment_mode: 'Test payments'};
  if (path.endsWith('/overview')) return {...g, metrics: [{label: 'Enabled accounts', value: 20, note: 'Synthetic', filter: 'enabled'}], groups: [], funnel: []};
  if (path.endsWith('/users')) return {...g, rows: people, has_more: false, notes: []};
  if (path.startsWith('/api/members/') && !path.includes('/timeline') && !path.includes('/notes')) {
    return {...g, account: [{user_id: 'synthetic-member-01', auth_enabled: true, locked_at: null, lock_reason: null, journey_state: 'onboarding', bgv_status: 'declared', locked: false}], checks: [], lock_history: [], can_lock: false};
  }
  if (path === '/api/user-summary') return {...g, account: [{user_id: 'synthetic-member-01', auth_enabled: true, locked_at: null, lock_reason: null, journey_state: 'onboarding', bgv_status: 'declared', locked: false}], checks: [], lock_history: [], can_lock: false};
  if (path.endsWith('/checks')) return {...g, stuck_by_step: [], rows: [], pauses: [], errors: []};
  if (path.endsWith('/sessions')) return {...g, rows: [], has_more: false, total: 0, statuses: [], notes: []};
  if (path.endsWith('/marketing')) return {...g, cities: [], page: 1, has_more: false, payments: [], notes: [], waitlist: {registrations: 0, test_entries: 0, days: 30, by_city: [], by_day: []}};
  if (path.endsWith('/waitlist')) return {...g, invite_days: 30, can_send: false, link_problem: null, missing_settings: [], entries: [], invites: []};
  if (path.endsWith('/payments')) return {...g, mode: 'test', test_mode: true, payments: [], paid_totals: {}, abuse_24h: {}, webhook_last_received_at: now};
  if (path.endsWith('/providers')) return {...g, providers: ['signzy'], owner_member_set: true};
  if (path.endsWith('/resets')) return {...g, rows: [], history: []};
  if (path.endsWith('/signzy')) return {...g, rows: [], backoff_minutes: [5, 15, 60]};
  if (path.endsWith('/guru')) return {...g, rows: [], ai_configured: false};
  if (path.endsWith('/markets')) return {...g, markets: []};
  if (path.endsWith('/activities')) return {...g, suggestions: []};
  return {...g, rows: [], has_more: false};
}

export async function openAdmin(page, {state = {}, hold = null, tab = true} = {}) {
  const errors = [];
  Object.assign(state, {requests: [], logouts: [], ...state});
  page.on('pageerror', (e) => errors.push(e.message));
  // dec3 item 3: the admin session is tab-scoped. tab: true = this page is the tab that signed in (the mark a
  // successful sign-in leaves in sessionStorage); tab: false = a new tab that never signed in.
  if (tab) await page.addInitScript(() => { try { sessionStorage.setItem('dhashu-admin.tab', '1'); } catch { /* storage off */ } });
  await page.route(/\/admin-preview(\?.*)?$/, (r) => r.fulfill({contentType: 'text/html', body: readFileSync(new URL('templates/dashboard.html', base), 'utf8')}));
  await page.route(/\/static\//, (r) => {
    const name = new URL(r.request().url()).pathname.replace('/static/', '');
    const type = name.endsWith('.js') ? 'text/javascript' : name.endsWith('.css') ? 'text/css' : name.endsWith('.svg') ? 'image/svg+xml' : name.endsWith('.png') ? 'image/png' : 'font/ttf';
    return r.fulfill({contentType: type, body: readFileSync(new URL('static/' + name, base))});
  });
  await page.route(/\/api\//, async (r) => {
    const u = new URL(r.request().url());
    state.requests.push(u.pathname + u.search);
    if (hold && hold.test(u.pathname)) await state.release;
    if (u.pathname === '/api/login') { state.signedOut = false; state.expired = false; return r.fulfill({json: {ok: true}}); }
    if (state.expired) return r.fulfill({status: 401, json: {error: 'Session ended, please sign in again.', code: 'session_expired'}});
    if (u.pathname === '/api/logout') {
      state.logouts.push({method: r.request().method(), csrf: r.request().headers()['x-csrf-token'] || ''});
      state.signedOut = true;
      return r.fulfill({json: {ok: true}});
    }
    if (state.signedOut && u.pathname !== '/api/session') return r.fulfill({status: 401, json: {error: 'Sign in with your admin account.', code: 'authentication_required'}});
    const json = adminApi(u.pathname, state);
    if (json === null) return r.fulfill({status: 401, json: {error: 'Sign in with your admin account.', code: 'authentication_required'}});
    return r.fulfill({json});
  });
  await page.goto('/admin-preview');
  return errors;
}

test.use({viewport: {width: 1280, height: 900}});

test('opening a member never shows the previous Users table while the member loads', async ({page}) => {
  let release;
  const state = {release: new Promise((r) => { release = r; })};
  await openAdmin(page, {state});
  await adminNav(page, 'users').click();
  await expect(page.locator('#report table td[data-field="auth_enabled"]')).toHaveCount(20);
  // Hold every member answer, then open one member.
  await page.unroute(/\/api\//);
  await page.route(/\/api\//, async (r) => {
    const u = new URL(r.request().url());
    if (/^\/api\/(members|user-summary)/.test(u.pathname)) await state.release;
    return r.fulfill({json: adminApi(u.pathname, state)});
  });
  await page.getByRole('button', {name: 'synthetic-member-01'}).click();
  await expect(page.locator('#report [data-skeleton="report"]')).toBeVisible();
  await expect(page.locator('#report table')).toHaveCount(0);                       // the list is gone at once
  release();
  await expect(page.locator('#report [data-skeleton="report"]')).toHaveCount(0);
  await expect(page.locator('#report table').first().locator('td[data-field="auth_enabled"]')).toHaveText('Yes');
});

// ── dec3 item 3: closing the admin tab signs the admin out (tab-scoped session) ─────────────────────────────
const signIn = async (page) => {
  await page.locator('#email').fill('admin@example.test');
  await page.locator('#password').fill('synthetic-password');
  await page.locator('#code').fill('123456');
  await page.getByRole('button', {name: 'Open dashboard'}).click();
};
const ENDED = 'Session ended, please sign in again.';

test.describe('tab-scoped admin session', () => {
  test('a new tab without the sign-in mark signs the server session out (with CSRF) and shows the sign-in page', async ({page}) => {
    const state = {};
    const errors = await openAdmin(page, {state, tab: false});
    await expect(page.locator('#login')).toBeVisible();
    await expect(page.locator('#workspace')).toBeHidden();
    await expect.poll(() => state.logouts.length).toBe(1);
    expect(state.logouts[0]).toEqual({method: 'POST', csrf: 'synthetic'});
    await expect(page.locator('#login-notice')).toBeHidden();                       // nothing "ended": this tab never signed in
    expect(state.requests.filter((r) => r.startsWith('/api/reports/'))).toEqual([]);   // no report was opened
    expect(await page.evaluate(() => sessionStorage.getItem('dhashu-admin.tab'))).toBeNull();
    expect(errors).toEqual([]);
  });

  test('signing in marks the tab; a refresh stays signed in; a second new tab ends the session for both', async ({page, context}) => {
    const state = {signedOut: true};
    const errors = await openAdmin(page, {state, tab: false});
    await expect(page.locator('#login')).toBeVisible();
    await signIn(page);
    await expect(page.locator('#workspace')).toBeVisible();
    expect(await page.evaluate(() => sessionStorage.getItem('dhashu-admin.tab'))).toBe('1');
    await expect(page.locator('#admin-email')).toHaveText('admin@example.test');   // the real /api/session answer
    await page.reload();                                                             // same tab: sessionStorage survives
    await expect(page.locator('#workspace')).toBeVisible();
    await expect(page.locator('#report[aria-busy="false"]')).toBeVisible();
    expect(state.logouts).toEqual([]);
    // The same admin opens the dashboard in a brand-new tab: that tab never signed in, so the session ends.
    const other = await context.newPage();
    await openAdmin(other, {state, tab: false});
    await expect(other.locator('#login')).toBeVisible();
    await expect.poll(() => state.logouts.length).toBe(1);
    // Back in the first tab, the next action lands on the sign-in page with the message.
    await page.getByRole('button', {name: 'Refresh report'}).click();
    await expect(page.locator('#login')).toBeVisible();
    await expect(page.locator('#login-notice')).toHaveText(ENDED);
    await expect(page.locator('#admin-email')).toHaveText('');                     // no cached "signed in" line
    expect(errors).toEqual([]);
  });

  test('a 401 in the middle of work lands on the sign-in page with "Session ended, please sign in again"', async ({page}) => {
    const state = {};
    await openAdmin(page, {state});
    await expect(page.locator('#workspace')).toBeVisible();
    await adminNav(page, 'users').click();
    await expect(page.locator('#report table')).toBeVisible();
    state.expired = true;                                                            // 30 minutes idle on the server
    await adminNav(page, 'payments').click();
    await expect(page.locator('#login')).toBeVisible();
    await expect(page.locator('#login-notice')).toHaveText(ENDED);
    await expect(page.locator('#workspace')).toBeHidden();
    expect(await page.evaluate(() => sessionStorage.getItem('dhashu-admin.tab'))).toBeNull();
    // Signing in again opens the workspace in this tab.
    await signIn(page);
    await expect(page.locator('#workspace')).toBeVisible();
    await expect(page.locator('#login-notice')).toBeHidden();
  });

  test('reopening the page after the idle timeout shows the same message', async ({page}) => {
    const state = {expired: true};
    await openAdmin(page, {state});
    await expect(page.locator('#login')).toBeVisible();
    await expect(page.locator('#login-notice')).toHaveText(ENDED);
    expect(state.logouts).toEqual([]);
  });
});

// ── dec3 item 4: the sidebar ───────────────────────────────────────────────────────────────────────────────
test.describe('sidebar (1280 px)', () => {
  test('every sidebar link opens its page: the title changes, the item is current, no page error', async ({page}) => {
    test.setTimeout(90000);
    const state = await openAll(page);
    await expect(page.locator('#workspace')).toBeVisible();
    const items = page.locator('#navigation button[data-section]');
    const names = await items.evaluateAll((els) => els.map((e) => [e.dataset.section, e.querySelector('.nav-label').textContent]));
    expect(names.length).toBe(15);
    expect(await page.locator('#navigation .nav-group > summary').allTextContents()).toEqual(['Overview', 'Members', 'Verification', 'Money', 'Growth', 'System']);
    for (const [section, label] of names) {
      // every item has its own drawing
      await expect(adminNav(page, section).locator('svg.icon')).toHaveCount(1);
      await adminNav(page, section).click();
      await expect(page.locator('#page-title'), section).toHaveText(label);
      await expect(adminNav(page, section)).toHaveAttribute('aria-current', 'page');
      await expect(page).toHaveTitle(/DhaShu administration/);
    }
    const icons = await items.evaluateAll((els) => els.map((e) => e.querySelector('svg').innerHTML));
    expect(new Set(icons).size).toBe(icons.length);                                  // no two items share a drawing
    expect(state.errors).toEqual([]);
  });

  test('a role sees only its own sections; the footer shows who is signed in from /api/session', async ({page}) => {
    const state = await openMock(page, {role: 'support', sections: ['overview', 'users', 'sessions', 'checks']});
    await expect(page.locator('#workspace')).toBeVisible();
    await expect(page.locator('#navigation button[data-section]')).toHaveCount(4);
    await expect(page.locator('#navigation button[data-section="payments"]')).toHaveCount(0);
    await expect(page.locator('.sidebar-footer #admin-email')).toHaveText('owner@example.test');
    await expect(page.locator('.sidebar-footer #admin-role')).toHaveText('support');
    await expect(page.locator('.sidebar-footer #logout')).toBeInViewport();
    expect(state.errors).toEqual([]);
  });

  test('the header and footer stay put; only the menu scrolls, with a thin scrollbar', async ({page}) => {
    await page.setViewportSize({width: 1280, height: 560});
    await openAll(page);
    await expect(page.locator('#workspace')).toBeVisible();
    const nav = page.locator('#navigation');
    const metrics = await nav.evaluate((n) => ({scroll: n.scrollHeight, client: n.clientHeight, overflow: getComputedStyle(n).overflowY, bar: getComputedStyle(n).scrollbarWidth}));
    expect(metrics.scroll).toBeGreaterThan(metrics.client);
    expect(metrics.overflow).toBe('auto');
    expect(metrics.bar).toBe('thin');
    const headBefore = await page.locator('#sidebar .side-head').boundingBox();
    await nav.evaluate((n) => { n.scrollTop = n.scrollHeight; });
    expect(await page.locator('#sidebar .side-head').boundingBox()).toEqual(headBefore);
    await expect(page.locator('#sidebar .brand')).toBeInViewport();
    await expect(page.locator('#sidebar #logout')).toBeInViewport();
    await adminNav(page, 'rules').click();
    await expect(page.locator('#page-title')).toHaveText('Verification rules');
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    const aside = await page.locator('aside').boundingBox();
    expect(Math.abs(aside.y)).toBeLessThanOrEqual(1);                               // the page scrolls, the sidebar does not
  });

  test('active item is a warm-white pill, hover stays readable, keyboard focus is visible', async ({page}) => {
    await openMock(page);
    await expect(page.locator('#workspace')).toBeVisible();
    // dec3 phone fixes (owner, 3 Dec; deliberately changed): no terracotta button backgrounds anywhere: the active
    // nav pill is warm white with charcoal text (the coral bar on its left stays the accent).
    await expect(adminNav(page, 'overview')).toHaveCSS('background-color', 'rgb(252, 251, 249)');
    await expect(adminNav(page, 'overview')).toHaveCSS('color', 'rgb(37, 33, 31)');
    const users = adminNav(page, 'users');
    await users.hover();
    expect(await contrastOf(users)).toBeGreaterThanOrEqual(4.5);
    await users.focus();
    await page.keyboard.press('Shift+Tab'); await page.keyboard.press('Tab');
    expect(await page.evaluate(() => document.activeElement?.dataset?.section)).toBe('users');
    expect(await users.evaluate((e) => getComputedStyle(e).outlineStyle)).not.toBe('none');
  });

  test('collapse to an icon rail; the choice is remembered after a reload', async ({page}) => {
    await openMock(page);
    await expect(page.locator('#workspace')).toBeVisible();
    const toggle = page.locator('#rail-toggle');
    await expect(toggle).toHaveAttribute('aria-label', 'Collapse sidebar');
    const wide = (await page.locator('aside').boundingBox()).width;
    expect(wide).toBeGreaterThan(200);
    await toggle.click();
    await expect(page.locator('body')).toHaveClass(/nav-rail/);
    await expect(toggle).toHaveAttribute('aria-label', 'Expand sidebar');
    await expect.poll(async () => (await page.locator('aside').boundingBox()).width).toBeLessThan(100);
    expect(await page.evaluate(() => localStorage.getItem('dhashu-admin.rail'))).toBe('1');
    await expect(adminNav(page, 'payments').locator('.nav-label')).not.toBeInViewport();   // icons only
    await adminNav(page, 'payments').click();                                        // still works by icon
    await expect(page.locator('#page-title')).toHaveText('Payments');
    await page.reload();
    await expect(page.locator('#workspace')).toBeVisible();
    await expect(page.locator('body')).toHaveClass(/nav-rail/);
    await expect.poll(async () => (await page.locator('aside').boundingBox()).width).toBeLessThan(100);
    await page.locator('#rail-toggle').click();
    await expect(page.locator('body')).not.toHaveClass(/nav-rail/);
    await expect.poll(async () => (await page.locator('aside').boundingBox()).width).toBeGreaterThan(200);
    expect(await page.evaluate(() => localStorage.getItem('dhashu-admin.rail'))).toBe('0');
  });

  test('counts come only from answers the page already loads', async ({page}) => {
    const state = await openMock(page);
    await expect(page.locator('#workspace')).toBeVisible();
    await expect(page.locator('#report[aria-busy="false"]')).toBeVisible();
    // The synthetic Overview says open_problems: 1 and "Signzy pauses active": 0.
    await expect(adminNav(page, 'problems').locator('.nav-badge')).toHaveAttribute('data-count', '1');
    await expect(adminNav(page, 'signzy').locator('.nav-badge')).toHaveCount(0);
    expect(await adminNav(page, 'problems').textContent()).toBe('Problem reports');   // the label text is unchanged
    const before = state.requests.length;
    await page.waitForTimeout(300);
    expect(state.requests.length).toBe(before);                                       // no extra request for counts
  });
});

for (const width of [768]) {
  test.describe(`menu drawer at ${width} px`, () => {
    test.use({viewport: {width, height: 900}});
    test('opens over a backdrop; Esc and a tap outside close it; focus moves in and back', async ({page}) => {
      const state = await openMock(page);
      await expect(page.locator('#workspace')).toBeVisible();
      const toggle = page.getByRole('button', {name: 'Menu'});
      await expect(page.locator('#navigation')).toBeHidden();
      await toggle.click();
      await expect(toggle).toHaveAttribute('aria-expanded', 'true');
      await expect(page.locator('#navigation')).toBeVisible();
      await expect(page.locator('#nav-backdrop')).toBeVisible();
      await expect.poll(() => page.evaluate(() => !!document.activeElement?.closest('#side-panel'))).toBe(true);
      await expect(page.locator('.sidebar-footer #admin-email')).toHaveText('owner@example.test');
      await page.keyboard.press('Escape');
      await expect(toggle).toHaveAttribute('aria-expanded', 'false');
      await expect(page.locator('#navigation')).toBeHidden();
      await expect(toggle).toBeFocused();
      await toggle.click();
      await expect(page.locator('#navigation')).toBeVisible();
      await page.mouse.click(width - 40, 600);                                          // the backdrop, outside the drawer
      await expect(toggle).toHaveAttribute('aria-expanded', 'false');
      await expect(page.locator('#navigation')).toBeHidden();
      await expect(page.locator('#nav-backdrop')).toBeHidden();
      await go(page, 'payments');
      await expect(page.locator('#page-title')).toHaveText('Payments');
      await expect(toggle).toHaveAttribute('aria-expanded', 'false');
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
      expect(state.errors).toEqual([]);
    });
  });
}

// ── dec3 items 1, 2, 5, 6: Back hover, button colours, skeletons, empty states, explainer ─────────────────────
const contrastOf = (locator) => locator.evaluate((node) => {
  const rgb = (s) => (s.match(/[\d.]+/g) || []).map(Number);
  const lum = ([r, g, b]) => { const c = [r, g, b].map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }); return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; };
  let bg = null;
  for (let e = node; e && !bg; e = e.parentElement) { const c = rgb(getComputedStyle(e).backgroundColor); if (c.length >= 3 && (c.length < 4 || c[3] > 0.9)) bg = c; }
  const fg = rgb(getComputedStyle(node).color), a = lum(fg), b = lum(bg || [255, 255, 255]);
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
});

for (const width of [1280, 768]) {
  test.describe(`Back control at ${width} px`, () => {
    test.use({viewport: {width, height: 900}});
    test('Back stays readable on hover, focus and press (secondary outline style)', async ({page}) => {
      await openMock(page);
      await expect(page.locator('#workspace')).toBeVisible();
      await go(page, 'users');
      await page.getByRole('button', {name: 'su_row01'}).click();
      const back = page.locator('#back-control');
      await expect(back).toHaveText('Back to Users');
      expect(await contrastOf(back)).toBeGreaterThanOrEqual(4.5);
      await back.hover();
      await page.waitForTimeout(250);
      expect(await contrastOf(back), 'hover').toBeGreaterThanOrEqual(4.5);
      // The original bug was white text on a light page. Below 1024 px Back sits on the dark compact bar, where
      // light text is the readable choice (contrast is asserted above either way).
      if (!(await back.evaluate((e) => !!e.closest('.on-dark')))) expect(await back.evaluate((e) => getComputedStyle(e).color)).not.toBe('rgb(255, 255, 255)');
      if (width >= 1024) {
        await expect(back).toHaveCSS('color', 'rgb(37, 33, 31)');
        await expect(back).toHaveCSS('background-color', 'rgb(243, 223, 213)');      // the soft clay tint
        await expect(back).toHaveCSS('border-top-color', 'rgb(37, 33, 31)');
      }
      await back.focus();
      expect(await contrastOf(back), 'focus').toBeGreaterThanOrEqual(4.5);
      expect(await back.evaluate((e) => getComputedStyle(e).outlineStyle)).not.toBe('none');
      await back.click();
      await expect(page.locator('#page-title')).toHaveText('Users');
    });
  });
}

test.describe('buttons, skeletons, empty states, explainer (1280 px)', () => {
  test('primary is a charcoal pill, secondary is a light outline pill, Save is the success green', async ({page}) => {
    await openMock(page);
    await expect(page.locator('#workspace')).toBeVisible();
    await adminNav(page, 'users').click();
    const search = page.locator('#search-form button[type="submit"]');
    // dec3 phone fixes (owner, 3 Dec; deliberately changed): primary = charcoal #25211F pill, white text.
    await expect(search).toHaveCSS('background-color', 'rgb(37, 33, 31)');
    await expect(search).toHaveCSS('color', 'rgb(255, 255, 255)');
    expect(parseFloat(await search.evaluate((e) => getComputedStyle(e).borderTopLeftRadius))).toBeGreaterThanOrEqual(22);
    await search.hover();
    expect(await contrastOf(search)).toBeGreaterThanOrEqual(4.5);
    const clear = page.locator('#clear-search');
    // dec3 phone fixes (owner, 3 Dec; deliberately changed): secondary = white pill, #E8DED6 border, charcoal text; hover #F7F3EC.
    await expect(clear).toHaveCSS('background-color', 'rgb(255, 255, 255)');
    await expect(clear).toHaveCSS('border-top-color', 'rgb(232, 222, 214)');
    await expect(clear).toHaveCSS('color', 'rgb(37, 33, 31)');
    await clear.hover();
    await expect(clear).toHaveCSS('background-color', 'rgb(247, 243, 236)');
    await adminNav(page, 'problems').click();
    const save = page.locator('.triage-row[data-report="r1"]').getByRole('button', {name: 'Save'});
    // Owner (3 Dec, deliberately changed): success green #2E8B57 → #287A4C so white text passes AA (5.28:1).
    await expect(save).toHaveCSS('background-color', 'rgb(40, 122, 76)');
    expect(await contrastOf(save)).toBeGreaterThanOrEqual(4.5);
    // One chip shape for every status (24 px pill, 12 px bold) and the shared tones (the mock Problems page has none,
    // so a chip of each tone is placed in the report and measured).
    const chips = await page.evaluate(() => {
      const r = document.getElementById('report');
      return ['ok', 'warn', 'bad'].map((tone) => { const c = document.createElement('span'); c.className = 'chip ' + tone; c.textContent = tone; r.append(c);
        const cs = getComputedStyle(c); const out = {h: Math.round(c.getBoundingClientRect().height), size: cs.fontSize, weight: cs.fontWeight, radius: parseFloat(cs.borderTopLeftRadius), bg: cs.backgroundColor}; c.remove(); return out; });
    });
    // dec3 phone fixes (owner, 3 Dec; deliberately changed): chips are 14 px (bold value) in the same 24 px pill.
    for (const c of chips) { expect(c.h).toBe(24); expect(c.size).toBe('14px'); expect(Number(c.weight)).toBeGreaterThanOrEqual(700); expect(c.radius).toBeGreaterThanOrEqual(12); }
    expect(new Set(chips.map((c) => c.bg)).size).toBe(3);                         // three distinct tones
  });

  test('a page that loads shows a skeleton, never "Loading…" text, and keeps its place', async ({page}) => {
    let release;
    const state = {release: new Promise((r) => { release = r; })};
    await openAdmin(page, {state, hold: /\/api\/reports\/overview/});
    await expect(page.locator('#workspace')).toBeVisible();
    await expect(page.locator('#report [data-skeleton="report"]')).toBeVisible();
    await expect(page.locator('#report [data-skeleton="report"] .sk-card')).toHaveCount(3);
    expect(await page.locator('main').innerText()).not.toContain('Loading');
    const top = (await page.locator('#report').boundingBox()).y;
    release();
    await expect(page.locator('#report [data-skeleton="report"]')).toHaveCount(0);
    await expect(page.locator('#report .stat-card').first()).toBeVisible();
    expect(Math.abs((await page.locator('#report').boundingBox()).y - top)).toBeLessThanOrEqual(1);
  });

  test('empty states carry their own drawing, one line and at most one action', async ({page}) => {
    const errors = await openAdmin(page);
    await expect(page.locator('#workspace')).toBeVisible();
    await adminNav(page, 'payments').click();
    const empty = page.locator('#report .empty').first();
    await expect(empty).toHaveText('No payments yet. Test payments appear here as soon as a member pays.');
    expect(await empty.evaluate((e) => getComputedStyle(e, '::before').maskImage || getComputedStyle(e, '::before').webkitMaskImage)).toContain('data:image/svg+xml');
    await adminNav(page, 'sessions').click();
    await expect(page.locator('#report .empty').first()).toHaveText('No sessions yet.');
    expect(errors).toEqual([]);
  });

  test('"How it works" explainer: full-row header, info icon, chip, chevron, aria-expanded / aria-controls', async ({page}) => {
    await openAdmin(page);
    await expect(page.locator('#workspace')).toBeVisible();
    await adminNav(page, 'signzy').click();
    const head = page.locator('.explainer-head');
    await expect(head).toHaveAttribute('aria-expanded', 'false');
    const panelId = await head.getAttribute('aria-controls');
    const panel = page.locator('#' + panelId);
    await expect(panel).toHaveAttribute('role', 'region');
    await expect(panel.locator('p')).toBeHidden();
    expect((await head.boundingBox()).height).toBeGreaterThanOrEqual(44);
    expect((await head.boundingBox()).width).toBeGreaterThan((await page.locator('#report').boundingBox()).width - 4);
    await expect(head.locator('svg.icon-info')).toHaveCount(1);
    await expect(head.locator('.explainer-chip')).toHaveText('Automatic');
    await expect(head.locator('.explainer-title')).toHaveCSS('font-weight', '600');
    await head.click();
    await expect(head).toHaveAttribute('aria-expanded', 'true');
    await expect(panel.locator('p')).toBeVisible();
    // dec3 phone fixes (owner, 3 Dec; deliberately changed): every pause re-checks itself now, not only authentication.
    await expect(panel).toContainText('Every pause re-checks itself after 5, 15, 60 minutes');
    await expect.poll(() => head.locator('.explainer-chev').evaluate((e) => getComputedStyle(e).transform)).not.toBe('none');
    await head.press('Enter');
    await expect(head).toHaveAttribute('aria-expanded', 'false');
  });
});
