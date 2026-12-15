// provider-levels + Access audit (owner, 2 Dec 12:16-12:17) at 1280 / 1024 / 768 px. The real admin template,
// CSS and JS; the API answers synthetic data shaped like the real routes (tested against a database in
// test_provider_levels.py and test_access_audit.py). No provider is called. Screenshots to the output folder.
import {test, expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

const base = new URL('../../admin_dashboard/', import.meta.url);
const now = Math.floor(Date.now() / 1000);
const SECTIONS = ['overview', 'users', 'sessions', 'checks', 'marketing', 'audit', 'activities', 'markets', 'waitlist', 'problems', 'guru', 'signzy', 'payments', 'providers'];
const PROVIDERS = ['signzy', 'razorpay', 'msg91', 'sentry'];
const LEVELS = {ok: {label: 'OK', tone: 'green'}, waiting_client: {label: 'Waiting for client', tone: 'blue'}, restricted: {label: 'Restricted, expected', tone: 'amber'}, problem: {label: 'Problem', tone: 'red'}};
const CHECKS = {
  msg91: {provider: 'msg91', status: 'restricted', level: 'restricted', level_label: 'Restricted, expected', tone: 'amber',
    summary: 'MSG91 only answers the main server (IP whitelist). SMS sending works from the app; this check from admin cannot read the balance.',
    note: 'Last OTP SMS sent successfully: 2 Dec 2026, 11:35 am IST', latency_ms: 210,
    items: [{label: 'OTP route (106)', ok: false, kind: 'whitelist', detail: 'MSG91 only answers the main server (IP whitelist). This check from admin cannot read it. (Balance unavailable (MSG91 answered 200).)', fix: ''},
      {label: 'OTP template', ok: false, kind: 'whitelist', detail: 'MSG91 only answers the main server (IP whitelist). This check from admin cannot read it. (Template not readable (MSG91 answered 401).)', fix: ''},
      {label: 'Sending from the app', ok: true, detail: 'Last OTP SMS sent successfully: 2 Dec 2026, 11:35 am IST', fix: ''}]},
  razorpay: {provider: 'razorpay', status: 'waiting_client', level: 'waiting_client', level_label: 'Waiting for client', tone: 'blue',
    summary: "Razorpay Subscriptions is off on the client's account; one-time payments work; Guru subscriptions wait.", note: '', latency_ms: 320,
    items: [{label: 'Keys valid', ok: true, detail: 'Razorpay accepted the keys.', fix: ''}, {label: 'Subscriptions enabled', ok: false, kind: 'client', detail: 'Subscriptions is off in the Razorpay account (the plans API answered 401).', fix: 'Razorpay dashboard: ask Razorpay to enable Subscriptions on this account'}]},
  signzy: {provider: 'signzy', status: 'problem', level: 'problem', level_label: 'Problem', tone: 'red', summary: '', note: '', latency_ms: 90,
    items: [{label: 'API key accepted', ok: false, detail: 'Signzy refused the key (401).', fix: 'SIGNZY_TEST_API_KEY'}]},
  sentry: {provider: 'sentry', status: 'ok', level: 'ok', level_label: 'OK', tone: 'green', summary: '', note: '', latency_ms: 2, items: [{label: 'DSN set on this service (admin)', ok: true, detail: 'Set.', fix: ''}]},
};
const AUDIT = [
  {id: 'a'.repeat(32), who: 'owner@example.test', text: 'Locked a member', section: 'Users', type: 'change', count: 1, at: now - 100, when: '2 Dec 2026, 11:40 am IST'},
  {id: 'b'.repeat(32), who: 'owner@example.test', text: 'Exported users as CSV (3 rows)', section: 'Exports', type: 'export', count: 1, at: now - 50, when: '2 Dec 2026, 11:41 am IST'},
  {id: 'c'.repeat(32), who: 'owner@example.test', text: 'Signed in', section: '—', type: 'signin', count: 1, at: now - 30, when: '2 Dec 2026, 11:42 am IST'},
];
const VIEWS = [{id: 'd'.repeat(32), who: 'owner@example.test', text: 'Opened Provider status · 3 times', section: 'Provider status', type: 'view', count: 3, at: now - 200, when: '2 Dec 2026, 11:38 am IST'}];

function api(path, search, state) {
  const g = {generated_at: now};
  const q = new URLSearchParams(search);
  if (path === '/api/session') return {email: 'owner@example.test', role: 'owner', sections: SECTIONS, csrf: 'synthetic', payment_mode: 'Test payments'};
  if (path === '/api/reports/providers') return {...g, providers: PROVIDERS, owner_member_set: true, check_limit: 20, check_window_minutes: 10, avatar_test_limit: 5};
  if (path === '/api/providers/levels') { state.levelsCalls += 1; return {...g, levels: LEVELS, last: {razorpay: {status: 'waiting_client', level: 'waiting_client', level_label: 'Waiting for client', tone: 'blue', checked_at: now - 7200}}}; }
  if (path === '/api/providers/transactions/signzy' && state.malformed) return {rows: []};
  if (path === '/api/providers/transactions/signzy') return state.resultReady
    ? {transactions: [{transaction_id: 'local-result', label: 'FIR result', status: 'pending', initiated_at: now, enabled: true}]}
    : {transactions: [], message: 'Checks paused in this environment.'};
  if (path === '/api/providers/transactions/razorpay') return {transactions: [{
    transaction_id: '12345678901234567890123456789012', label: 'guru', status: state.refresh ? 'captured' : 'unpaid',
    initiated_at: now, last_checked_at: state.refresh ? now : null, enabled: !state.refresh
  }]};
  if (path === '/api/providers/check') {
    state.checks += 1;
    if (state.lastBody.provider === 'razorpay') { state.refresh = state.lastBody; return {status: 'queued'}; }
    return {...CHECKS[state.lastBody.provider], checked_at: now};
  }
  if (path === '/api/reports/audit') return {...g, rows: [], notes: []};
  if (path === '/api/audit') {
    state.auditQueries.push(search);
    const type = q.get('type') || 'changes';
    let rows = type === 'checks' ? [] : type === 'views' ? VIEWS : [...AUDIT];
    if (q.get('views') === '1') rows = [...rows, ...VIEWS].sort((a, b) => b.at - a.at);
    if (q.get('member')) rows = rows.filter((r) => r.text === 'Locked a member');
    return {...g, rows, page: 1, pages: 1, has_more: false, total: rows.length, type, include_views: q.get('views') === '1', can_export: true,
      types: [['changes', 'Changes only'], ['views', 'Views'], ['checks', 'Checks'], ['exports', 'Exports'], ['signins', 'Sign-ins'], ['all', 'All']].map(([key, label]) => ({key, label})),
      people: ['owner@example.test', 'support@example.test'], summary: {changes_today: 4, signins_today: 2, exports_week: 1},
      retention: 'Audit rows are kept with no time limit: no deletion job runs (docs/admin-dashboard-deployment.md). A retention period is still to be agreed.'};
  }
  if (path.startsWith('/api/audit/')) return {id: path.split('/').pop(), who: 'owner@example.test', when: '2 Dec 2026, 11:40 am IST', text: 'Locked a member', type: 'change', section: 'Users',
    target: 'su_907…19', reason: 'Reported for harassment by two members; locked pending review.', before: '—', after: '—', recorded: 'Who, when, what and where are recorded for every action.'};
  if (path.endsWith('/overview')) return {...g, metrics: [], groups: [], funnel: [], health: [
    {key: 'otp_sms', label: 'OTP SMS', tone: 'green', text: 'Last sent 2 h ago', level: 'ok', level_label: 'OK'},
    {key: 'provider_razorpay', label: 'Razorpay', tone: 'blue', text: 'Waiting for client · checked 2 h ago', level: 'waiting_client', level_label: 'Waiting for client'},
    {key: 'provider_msg91', label: 'MSG91', tone: 'amber', text: 'Restricted, expected · checked 2 h ago', level: 'restricted', level_label: 'Restricted, expected'}]};
  return {...g, rows: [], has_more: false};
}

async function open(page, {path = '/admin-preview'} = {}) {
  const errors = [];
  const state = {checks: 0, levelsCalls: 0, auditQueries: [], lastBody: {}, exports: 0};
  page.on('pageerror', (e) => errors.push(e.message));
  await page.route(/\/admin-preview(\?.*)?$/, (r) => r.fulfill({contentType: 'text/html', body: readFileSync(new URL('templates/dashboard.html', base), 'utf8')}));
  await page.route(/\/static\//, (r) => {
    const name = new URL(r.request().url()).pathname.replace('/static/', '');
    const type = name.endsWith('.js') ? 'text/javascript' : name.endsWith('.css') ? 'text/css' : name.endsWith('.svg') ? 'image/svg+xml' : name.endsWith('.png') ? 'image/png' : 'font/ttf';
    return r.fulfill({contentType: type, body: readFileSync(new URL('static/' + name, base))});
  });
  await page.route(/\/api\//, (r) => {
    const u = new URL(r.request().url());
    try { state.lastBody = r.request().postDataJSON() || {}; } catch { state.lastBody = {}; }
    if (u.pathname === '/api/audit-export') { state.exports += 1; return r.fulfill({status: 200, headers: {'Content-Type': 'text/csv', 'Content-Disposition': 'attachment; filename="dhashu-audit-2026-12-02.csv"'}, body: '﻿When (IST),Admin\r\n'}); }
    return r.fulfill({json: api(u.pathname, u.search, state)});
  });
  // dec3 (deliberately changed): the admin session is tab-scoped; this page is the tab that signed in.
  await page.addInitScript(() => { try { sessionStorage.setItem('dhashu-admin.tab', '1'); } catch { /* storage off */ } });
  await page.goto(path);
  await expect(page.locator('#workspace')).toBeVisible();
  return {errors, state};
}

test('an invalid response disables a previously available check until recovery', async ({page}) => {
  await page.clock.install();
  const {state} = await open(page, {path: '/admin-preview?s=providers'});
  const card = page.locator('.provider-card[data-provider="signzy"]');
  const check = card.getByRole('button', {name: 'Check now'});
  await expect(card).toContainText('Checks paused');
  state.resultReady = true;
  await page.clock.fastForward(16000);
  await expect(check).toBeEnabled();
  state.malformed = true;
  await page.clock.fastForward(16000);
  await expect(card).toContainText('Transaction status unavailable');
  await expect(card).not.toContainText('local-result');
  await expect(check).toBeDisabled();
  state.malformed = false;
  await page.clock.fastForward(16000);
  await expect(check).toBeEnabled();
  expect(state.checks).toBe(0);
});

test('a new result enables Check now without a provider request', async ({page}) => {
  await page.clock.install();
  const {state} = await open(page, {path: '/admin-preview?s=providers'});
  const card = page.locator('.provider-card[data-provider="signzy"]');
  await expect(card).toContainText('Checks paused');
  const check = card.getByRole('button', {name: 'Check now'});
  await expect(check).toBeDisabled();
  state.resultReady = true;
  await page.clock.fastForward(16000);
  await expect(check).toBeEnabled();
  await expect(card).toContainText('local-result');
  expect(state.checks).toBe(0);
});

for (const width of [1280, 1024, 768]) {
  test.describe(`provider levels + access audit at ${width} px`, () => {
    test.use({viewport: {width, height: 900}});

    test('Provider status: four levels in words + icon; nothing runs until Check now', async ({page}, info) => {
      const {state, errors} = await open(page, {path: '/admin-preview?s=providers'});
      await expect(page.locator('.level-legend .level-chip')).toHaveCount(4);
      for (const words of ['OK', 'Waiting for client', 'Restricted, expected', 'Problem']) await expect(page.locator('.level-legend')).toContainText(words);
      const razor = page.locator('.provider-card[data-provider="razorpay"]');
      const bgv = page.locator('.provider-card[data-provider="signzy"]');
      await expect(bgv).toContainText('Checks paused');
      await expect(bgv.getByRole('button', {name: 'Check now'})).toBeDisabled();
      await expect(razor).toContainText('unpaid');
      expect(state.checks).toBe(0);
      await razor.getByRole('button', {name: 'Check now'}).click();
      await expect(razor).toContainText('captured');
      await expect(razor.getByRole('button', {name: 'Check now'})).toBeDisabled();
      expect(state.refresh).toEqual({provider: 'razorpay', transaction_id: '12345678901234567890123456789012'});
      const sms = page.locator('.provider-card[data-provider="msg91"]');
      await sms.getByRole('button', {name: 'Check now'}).click();
      await expect(sms.locator('.provider-head .level-chip')).toHaveText(CHECKS.msg91.level_label);
      await expect(sms.locator('.provider-head .level-chip svg')).toHaveCount(1);
      await expect(page.locator('.provider-card[data-provider="msg91"]')).toContainText('SMS sending works from the app');
      await expect(page.locator('.provider-card[data-provider="msg91"]')).toContainText('Last OTP SMS sent successfully: 2 Dec 2026, 11:35 am IST');
      const tones = await page.locator('.level-legend .level-chip').evaluateAll((els) => els.map((e) => getComputedStyle(e).backgroundColor));
      expect(new Set(tones).size).toBe(4);
      expect(state.checks).toBe(2);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
      expect(errors).toEqual([]);
      await page.screenshot({path: info.outputPath(`providers-${width}.png`), fullPage: true});
    });

    test('Overview health strip shows the same levels', async ({page}) => {
      await open(page);
      const razor = page.locator('.health-chip[data-chip="provider_razorpay"]');
      await expect(razor).toContainText('Waiting for client');
      await expect(razor).toHaveAttribute('title', 'Waiting for client');
      await expect(razor.locator('svg.icon-clock')).toHaveCount(1);
      await expect(page.locator('.health-chip[data-chip="provider_msg91"]')).toHaveAttribute('title', 'Restricted, expected');
    });

    test('Access audit: Changes only by default, grouped views, filters in the address, detail panel, export', async ({page}, info) => {
      const {state, errors} = await open(page, {path: '/admin-preview?s=audit'});
      await expect(page.locator('.audit-table')).toBeVisible();
      await expect(page.locator('.audit-filters select[name="type"]')).toHaveValue('changes');
      await expect(page.locator('.audit-table tbody tr')).toHaveCount(3);
      await expect(page.locator('.audit-table')).not.toContainText('Opened');
      await expect(page.locator('.audit-table')).not.toContainText(/report_view|provider_check|_/);   // no raw codes
      await expect(page.locator('.audit-chips')).toContainText('Changes today');
      await expect(page.locator('.audit-pager')).toHaveCount(0);                                    // one page: no pager
      await expect(page.locator('#pagination')).toBeHidden();
      await page.getByLabel('Include page views').check();
      await expect(page.locator('.audit-table')).toContainText('Opened Provider status · 3 times');
      await expect(page).toHaveURL(/aviews=1/);
      await page.reload();
      await expect(page.locator('.audit-table')).toContainText('Opened Provider status · 3 times');   // kept after Refresh
      await expect(page.getByLabel('Include page views')).toBeChecked();
      await page.locator('.audit-filters input[name="member"]').fill('su_907ff5744d19');
      await page.locator('.audit-filters input[name="member"]').press('Enter');
      await expect(page).toHaveURL(/amember=su_907ff5744d19/);
      await expect(page.locator('.audit-table tbody tr')).toHaveCount(1);
      await page.getByRole('button', {name: /Locked a member, .*: show details/}).click();
      const panel = page.locator('.audit-detail');
      await expect(panel).toContainText('su_907…19');
      await expect(panel).toContainText('Reported for harassment');
      await expect(panel).not.toContainText('su_907ff5744d19');
      await page.screenshot({path: info.outputPath(`audit-${width}.png`), fullPage: true});
      await page.keyboard.press('Escape');
      await expect(panel).toHaveCount(0);
      await page.getByRole('button', {name: 'Export CSV'}).click();
      await expect.poll(() => state.exports).toBe(1);
      expect(state.auditQueries.some((s) => s.includes('member=su_907ff5744d19'))).toBe(true);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
      expect(errors).toEqual([]);
    });
  });
}
