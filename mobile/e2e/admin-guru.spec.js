// guru-admin (owner, 2 Dec 12:11): Admin › Guru at 1280 / 1024 / 768 px. Subscriptions status strip
// (cached check; Check now), the Paid / Free switch with a reason, usage with the 14-day chart,
// subscribers chips, members with Guru access, and Give / Remove free access. The real template, CSS
// and JS; the API answers like the real routes (tested against a real database in test_guru_admin.py).
import {test, expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

const base = new URL('../../admin_dashboard/', import.meta.url);
const now = 1796200000;
const SECTIONS = ['overview', 'users', 'sessions', 'checks', 'marketing', 'audit', 'activities', 'markets', 'waitlist', 'problems', 'guru', 'signzy', 'payments', 'resets', 'providers'];
const day = (i) => new Date((now - (13 - i) * 86400) * 1000 + 19800000).toISOString().slice(0, 10);

function guruAdmin(state) {
  const rows = [
    {user_id: 'su_sub001', phone: '98••••21', access: 'subscription', access_label: 'Subscription', status: 'active', ends_at: null, gift_active: false, last_used_at: now - 3600, messages: 42},
    {user_id: 'su_env002', phone: null, access: 'tester', access_label: 'Tester (env)', status: 'verification pending', ends_at: null, gift_active: false, last_used_at: null, messages: 0},
    ...state.gifts.map((g) => ({user_id: g.user_id, phone: '90••••07', access: 'free_access', access_label: 'Free access (admin)', status: 'active', ends_at: g.ends_at, gift_active: true, last_used_at: null, messages: 0})),
  ];
  return {generated_at: now, mode: state.mode, active_subscribers: 1, price_label: '₹199/month', max_days: 365, default_days: 30,
    mode_history: state.history,
    status: {subscriptions: state.checked ? false : null, subscriptions_detail: state.checked ? 'Subscriptions is off in the Razorpay account (the plans API answered 401).' : null,
      plan_set: false, billing_mode: 'test', guru_mode: state.mode, can_subscribe: state.checked ? false : null,
      reason: state.mode === 'free_for_all' ? 'Guru is free for every verified member, so nobody needs to subscribe.' : state.checked ? 'Members cannot subscribe: Subscriptions is off in the Razorpay account.' : 'Not checked yet: press Check now to see whether members can subscribe.',
      checked_at: state.checked ? now : null},
    usage: {members_today: 3, members_7d: 9, members_30d: 14, messages_today: 27, messages_7d: 180, ai_replies_7d: 120, guided_replies_7d: 60, together_7d: 4,
      helpful_30d: 31, not_helpful_30d: 2, cost_estimate_30d_inr: 64.5, cost_per_reply_inr: 0.25, ai_replies_30d: 258,
      chart: Array.from({length: 14}, (_, i) => ({day: day(i), messages: [0, 4, 9, 12, 3, 0, 18, 25, 14, 7, 30, 22, 11, 27][i], members: i % 4})), counting_since: day(0)},
    subscribers: {active: 1, grace: 0, cancelled: 2, locked: 1, renewals_next_7_days: 1, new_this_month: 1, cancelled_this_month: 0,
      money_paise: {this_month: {test: 19900, live: 0}, last_month: {test: 39800, live: 0}}, note: 'Gifts and free access are never counted as money.'},
    members: {rows, page: 1, has_more: false, total: rows.length, testers_env: 1}};
}

async function open(page, width, guided = false) {
  const state = {mode: 'paid', history: [], gifts: [], checked: false, posts: []};
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.route(/\/admin-preview(\?.*)?$/, (r) => r.fulfill({contentType: 'text/html', body: readFileSync(new URL('templates/dashboard.html', base), 'utf8')}));
  await page.route(/\/static\//, (r) => {
    const name = new URL(r.request().url()).pathname.replace('/static/', '');
    const type = name.endsWith('.js') ? 'text/javascript' : name.endsWith('.css') ? 'text/css' : name.endsWith('.svg') ? 'image/svg+xml' : name.endsWith('.png') ? 'image/png' : 'font/ttf';
    return r.fulfill({contentType: type, body: readFileSync(new URL('static/' + name, base))});
  });
  await page.route(/\/api\//, (r) => {
    const u = new URL(r.request().url()); const method = r.request().method();
    let body = {}; try { body = r.request().postDataJSON() || {}; } catch { body = {}; }
    if (method === 'POST') state.posts.push([u.pathname, body]);
    const g = {generated_at: now};
    if (u.pathname === '/api/session') return r.fulfill({json: {email: 'owner@example.test', role: 'owner', sections: SECTIONS, csrf: 'synthetic'}});
    if (u.pathname === '/api/reports/guru') return r.fulfill({json: {...g, guided, rows: [], ai_configured: false, model: null, guru_testers: 1, billing_mode: 'test'}});
    if (u.pathname === '/api/guru/admin') return r.fulfill({json: {...guruAdmin(state), guided}});
    if (u.pathname === '/api/guru/status/check') { state.checked = true; return r.fulfill({json: {status: guruAdmin(state).status, checked_at: now}}); }
    if (u.pathname === '/api/guru/mode') {
      if (!body.reason || body.reason.length < 10) return r.fulfill({status: 400, json: {error: 'Give a reason of 10 to 300 characters.'}});
      state.history.unshift({mode: body.mode, previous: state.mode, reason: body.reason, changed_at: now, by: 'owner@example.test'}); state.mode = body.mode;
      return r.fulfill({json: {mode: body.mode, active_subscribers: 1, notified: 0}});
    }
    if (u.pathname === '/api/guru/grants') { state.gifts.push({user_id: body.user_id, ends_at: body.until_removed ? null : now + body.days * 86400}); return r.fulfill({json: {grant_id: 'g1', user_id: body.user_id}}); }
    if (u.pathname === '/api/guru/grants/revoke') { state.gifts = state.gifts.filter((x) => x.user_id !== body.user_id); return r.fulfill({json: {user_id: body.user_id}}); }
    return r.fulfill({json: {...g, rows: [], has_more: false, metrics: [], groups: [], funnel: [], health: []}});
  });
  // dec3 (deliberately changed): the admin session is tab-scoped; this page is the tab that signed in.
  await page.addInitScript(() => { try { sessionStorage.setItem('dhashu-admin.tab', '1'); } catch { /* storage off */ } });
  await page.goto('/admin-preview');
  await expect(page.locator('#report[aria-busy="false"]')).toBeVisible();
  if (width < 1024) await page.getByRole('button', {name: 'Menu'}).click();
  await page.locator('#navigation button[data-section="guru"]').click();
  await expect(page.locator(guided ? '.guru-admin h2' : '.guru-strip').first()).toBeVisible();
  return {state, errors};
}
const fits = async (page) => expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);

test('launch shows a free guide without paid controls or an AI test', async ({page}) => {
  await page.setViewportSize({width:1280, height:900});
  await open(page,1280,true);
  await expect(page.locator('.guru-admin')).toContainText('Guru is free');
  await expect(page.locator('.guru-mode, .guru-member')).toHaveCount(0);
  await expect(page.getByRole('button',{name:'Test Guru AI'})).toHaveCount(0);
});

for (const width of [1280, 1024, 768]) {
  test.describe(`admin Guru at ${width} px`, () => {
    test.use({viewport: {width, height: 900}});

    test('status strip, usage, chart, subscribers and members; no general payment probe', async ({page}, info) => {
      const {state, errors} = await open(page, width);
      await expect(page.locator('.guru-strip')).toContainText('Razorpay Subscriptions: not checked');
      await expect(page.locator('.guru-strip')).toContainText('Guru plan: not set (RAZORPAY_GURU_PLAN_ID)');
      await expect(page.locator('.guru-strip')).toContainText('Billing mode: test');
      await expect(page.getByRole('button', {name: 'Check now'})).toHaveCount(0);
      await expect(page.locator('.guru-strip')).toContainText('Provider status');
      expect(state.posts.filter(([p]) => p === '/api/guru/status/check')).toHaveLength(0);
      await expect(page.locator('.guru-metric').filter({hasText: 'Messages, 7 days'}).locator('.metric')).toHaveText('180');
      await expect(page.locator('.guru-metric').filter({hasText: 'estimate'})).toContainText('₹64.5');
      await expect(page.locator('.guru-bar')).toHaveCount(14);
      const tallest = await page.locator('.guru-bar-fill').nth(10).evaluate((e) => e.getBoundingClientRect().height);
      const empty = await page.locator('.guru-bar-fill').nth(0).evaluate((e) => e.getBoundingClientRect().height);
      expect(tallest).toBeGreaterThan(empty);
      await expect(page.locator('.guru-subs')).toContainText('Active 1');
      await expect(page.locator('.guru-subs')).toContainText('₹199 test');
      await expect(page.locator('.guru-table tbody tr')).toHaveCount(2);
      await expect(page.locator('.guru-table')).toContainText('Tester (env)');
      await expect(page.locator('.guru-table')).toContainText('verification pending');
      await expect(page.locator('.guru-admin')).not.toContainText(/NaN|undefined|null|--\d/);
      await fits(page);
      await page.screenshot({path: info.outputPath(`admin-guru-${width}.png`), fullPage: true});
      expect(errors).toEqual([]);
    });

    test('Paid / Free switch needs a confirm with a reason and lists the change', async ({page}) => {
      const {state} = await open(page, width);
      await page.getByRole('radio', {name: 'Free for everyone'}).check();
      const confirm = page.locator('.guru-confirm');
      await expect(confirm).toContainText('1 active subscriber will NOT be cancelled or refunded');
      // quick-fixes bug 3 (owner, 2 Dec; deliberately changed, same intent): the reason is optional and prefilled with a
      // default, so an empty reason is no longer refused; the owner's own reason is still sent as typed.
      await expect(confirm.getByRole('textbox')).toHaveValue('Guru access changed by the owner');
      expect(state.posts.filter(([p]) => p === '/api/guru/mode')).toHaveLength(0);
      await confirm.getByRole('textbox').fill('Launch week: Guru free for all.');
      await confirm.getByRole('button', {name: 'Confirm: free for everyone'}).click();
      await expect(page.locator('.guru-strip')).toContainText('Guru: free for everyone');
      await expect(page.getByRole('radio', {name: 'Free for everyone'})).toBeChecked();
      await expect(page.locator('.guru-history summary')).toHaveText('Changes (1)');
      expect(state.posts.find(([p]) => p === '/api/guru/mode')[1]).toEqual({mode: 'free_for_all', reason: 'Launch week: Guru free for all.'});
    });

    test('give and remove free access, with confirm, reason and the list updating', async ({page}) => {
      const {state} = await open(page, width);
      await page.locator('.guru-give-fold summary').click();
      const form = page.locator('.guru-give');
      await form.getByRole('textbox', {name: 'Member id'}).fill('su_gift003');
      await form.getByRole('spinbutton', {name: 'Days of free access'}).fill('400');
      await form.getByRole('button', {name: 'Give free Guru access'}).click();
      await expect(page.locator('#report-error')).toHaveText('Choose 1 to 365 days.');
      await form.getByRole('spinbutton', {name: 'Days of free access'}).fill('30');
      await form.getByRole('button', {name: 'Give free Guru access'}).click();
      await page.locator('.guru-confirm').getByRole('textbox').fill('Gift for the pilot member.');
      await page.locator('.guru-confirm').getByRole('button', {name: 'Confirm free access'}).click();
      const row = page.locator('.guru-table tbody tr').filter({hasText: 'su_gift003'});
      await expect(row).toContainText('Free access (admin) until');
      expect(state.posts.find(([p]) => p === '/api/guru/grants')[1]).toEqual({user_id: 'su_gift003', reason: 'Gift for the pilot member.', days: 30});
      await row.getByRole('button', {name: 'Remove free access'}).click();
      await page.locator('.guru-confirm').getByRole('textbox').fill('Pilot finished, gift removed.');
      await page.keyboard.press('Escape');                                          // Escape cancels the confirm
      await expect(page.locator('.guru-confirm')).toHaveCount(0);
      await row.getByRole('button', {name: 'Remove free access'}).click();
      await page.locator('.guru-confirm').getByRole('textbox').fill('Pilot finished, gift removed.');
      await page.locator('.guru-confirm').getByRole('button', {name: 'Confirm removal'}).click();
      await expect(page.locator('.guru-table tbody tr').filter({hasText: 'su_gift003'})).toHaveCount(0);
    });
  });
}

test.describe('reduced motion', () => {
  test.use({viewport: {width: 1280, height: 900}, reducedMotion: 'reduce'});
  test('the chart bars do not animate', async ({page}) => {
    await open(page, 1280);
    expect(await page.locator('.guru-bar-fill').first().evaluate((e) => getComputedStyle(e).animationName)).toBe('none');
  });
});
