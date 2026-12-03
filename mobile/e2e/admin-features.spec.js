// admin-fixes Part B (owner approved 2 Dec): health strip (F), sign-up funnel with click-through (A), member
// timeline paging (B), internal notes (C), problem-report status (D), CSV export download (E) and the header
// search with "/" (G), at 1280 / 1024 / 768 px. The real template, CSS and JS; the API answers synthetic data
// (the routes are tested against a real database in test_admin_features.py). Screenshots to the test output.
import {test, expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

const base = new URL('../../admin_dashboard/', import.meta.url);
const now = 1796200000;
const SECTIONS = ['overview', 'users', 'sessions', 'checks', 'marketing', 'audit', 'activities', 'markets', 'waitlist', 'problems', 'guru', 'signzy', 'payments', 'resets', 'providers'];
const steps = [['signed_up', 'Signed up', 40], ['vision', 'Vision', 31], ['stats', 'Stats', 25], ['chemistry', 'Chemistry', 12], ['paid', 'Paid', 9],
  ['digilocker', 'DigiLocker', 6], ['face', 'Face check', 4], ['verified', 'Verified', 3]];

function api(path, search, state, body, method) {
  const g = {generated_at: now};
  const q = new URLSearchParams(search);
  if (path === '/api/session') return {email: 'owner@example.test', role: 'owner', sections: SECTIONS, csrf: 'synthetic'};
  if (path.endsWith('/overview')) return {...g, metrics: [{label: 'Enabled accounts', value: 40, note: 'Synthetic', filter: 'enabled'}], groups: [], funnel: [], open_problems: 2,
    health: [{key: 'server', label: 'Server', tone: 'green', text: 'Ready (database answers)'}, {key: 'webhook', label: 'Razorpay webhook', tone: 'amber', text: 'None received yet'},
      {key: 'billing', label: 'Billing', tone: 'amber', text: 'Test payments (no real money)'}, {key: 'signzy', label: 'Signzy', tone: 'red', text: '1 active pause'}]};
  if (path === '/api/funnel') {
    state.funnel.push(search);
    const scale = q.get('days') === '7' ? 0.5 : 1;
    let prev = null;
    return {...g, cities: ['Bangalore', 'Mysore'], city: q.get('city') || '', days: q.get('days'), include_tests: q.get('tests') === '1', test_accounts_left_out: 3, chemistry_unknown: 5,
      chemistry_note: 'Chemistry is recorded from 2 Dec 2026. Members who reached Stats before then show as unknown, never guessed.',
      steps: steps.map(([key, label, n]) => { const count = Math.round(n * scale); const drop = prev === null ? null : prev - count; const pct = prev ? Math.round(1000 * drop / prev) / 10 : null; prev = count; return {key, label, count, drop, drop_pct: pct, clickable: key !== 'signed_up'}; })};
  }
  if (path === '/api/search/users') return {...g, rows: String(body.q).includes('zz') ? [] : [{user_id: 'su_found77', phone: '•••• 3210', city: 'Bangalore'}, {user_id: 'su_other', phone: '•••• 1111', city: 'Mysore'}], has_more: false, searched: true};
  if (path.endsWith('/users')) { state.users.push(search); return {...g, rows: [{user_id: 'su_stuck1', phone: '•••• 0001', city: 'Bangalore', bgv_status: 'declared'}], has_more: false}; }
  if (/^\/api\/members\/[^/]+$/.test(path) && path !== '/api/members/notes') return {...g, account: {user_id: path.split('/').pop(), phone: '•••• 3210', city: 'Bangalore', signup_flow: 'Current signup', journey_state: 'onboarding', bgv_status: 'declared', auth_enabled: true, last_seen_at: now},
    sessions: [], verification: [], payments: [], problems: []};
  if (path.endsWith('/timeline')) {
    const p = Number(q.get('page') || 1);
    const events = Array.from({length: 50}, (_, i) => ({at: now - (p - 1) * 5000 - i * 60, icon: 'lock', label: `Signed in (app) #${(p - 1) * 50 + i + 1}`, who: 'member'}));
    if (p === 1) events.unshift({at: now + 10, icon: 'payment', label: 'Paid · Verification · Rs 1,999', who: 'member', receipt_id: 'p1', receipt_number: 'DS-P1P1P1P1P1'});
    return {...g, events, page: p, has_more: p < 2, total: 101};
  }
  if (path.endsWith('/notes') && method === 'GET') return {notes: state.notes, can_delete: true, max_length: 1000};
  if (path === '/api/members/notes') {
    if (body.replaces) state.notes = state.notes.filter((n) => n.id !== body.replaces);
    state.notes = [{id: 'n' + (state.notes.length + 1) + (body.replaces ? 'e' : ''), body: body.body, author_email: 'owner@example.test', created_at: now, replaces_id: body.replaces || null}, ...state.notes];
    return {notes: state.notes};
  }
  if (path === '/api/members/notes/delete') { state.notes = state.notes.filter((n) => n.id !== body.note_id); return {notes: state.notes}; }
  if (path.endsWith('/problems')) {
    const rows = state.problems.filter((r) => !q.get('status') || r.triage === q.get('status'));
    return {...g, rows, status: q.get('status') || '', admins: ['office@example.test', 'owner@example.test']};
  }
  if (path === '/api/problems/triage') { const r = state.problems.find((x) => x.id === body.report_id); Object.assign(r, {triage: body.triage, assignee: body.assignee, reply_note: body.reply_note, triaged_by: 'owner@example.test'}); state.triage.push(body); return {ok: true}; }
  if (path.endsWith('/payments')) return {...g, mode: 'test', test_mode: true, payments: [], paid_totals: {}, abuse_24h: {}, webhook_last_received_at: now};
  return {...g, rows: [], has_more: false};
}

async function open(page, state = {}) {
  Object.assign(state, {funnel: [], users: [], triage: [], exports: [], notes: [{id: 'n0', body: 'Earlier note <b>not bold</b>', author_email: 'office@example.test', created_at: now - 999, replaces_id: null}],
    problems: [{id: 'r1', member: 'member-aaa111', category: 'bug', message: 'App froze on step 4', status: 'new', created_at: now, triage: 'open', assignee: null, reply_note: null},
      {id: 'r2', member: 'member-bbb222', category: 'payment', message: 'Charged twice?', status: 'new', created_at: now, triage: 'in_progress', assignee: 'office@example.test', reply_note: null}], ...state});
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.route(/\/admin-preview(\?.*)?$/, (r) => r.fulfill({contentType: 'text/html', body: readFileSync(new URL('templates/dashboard.html', base), 'utf8')}));
  await page.route(/\/static\//, (r) => {
    const name = new URL(r.request().url()).pathname.replace('/static/', '');
    const type = name.endsWith('.js') ? 'text/javascript' : name.endsWith('.css') ? 'text/css' : name.endsWith('.svg') ? 'image/svg+xml' : name.endsWith('.png') ? 'image/png' : 'font/ttf';
    return r.fulfill({contentType: type, body: readFileSync(new URL('static/' + name, base))});
  });
  await page.route(/\/api\//, (r) => {
    const u = new URL(r.request().url());
    if (u.pathname.startsWith('/api/export/')) {
      state.exports.push(u.pathname + u.search);
      return r.fulfill({status: 200, headers: {'Content-Type': 'text/csv; charset=utf-8', 'Content-Disposition': 'attachment; filename="dhashu-payments-2026-12-02.csv"'}, body: '﻿receipt_number,member\r\nDS-P1,su_x\r\n'});
    }
    let body = {};
    try { body = r.request().postDataJSON() || {}; } catch { body = {}; }
    return r.fulfill({json: api(u.pathname, u.search, state, body, r.request().method())});
  });
  // dec3 (deliberately changed): the admin session is tab-scoped; this page is the tab that signed in.
  await page.addInitScript(() => { try { sessionStorage.setItem('dhashu-admin.tab', '1'); } catch { /* storage off */ } });
  await page.goto('/admin-preview');
  await expect(page.locator('#report[aria-busy="false"]')).toBeVisible();
  return {state, errors};
}
const fits = async (page) => expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
const go = async (page, s, width) => { if (width < 1024) await page.getByRole('button', {name: 'Menu'}).click(); await page.locator(`#navigation button[data-section="${s}"]`).click(); };

for (const width of [1280, 1024, 768]) {
  test.describe(`admin features at ${width} px`, () => {
    test.use({viewport: {width, height: 900}});

    test('health strip and funnel: chips with words, filters, a step opens the members stuck there', async ({page}, info) => {
      const {state, errors} = await open(page);
      const chips = page.locator('.health-chip');
      await expect(chips).toHaveCount(4);
      await expect(page.locator('.health-chip[data-chip="signzy"]')).toHaveText(/Signzy:\s*1 active pause/);
      await expect(page.locator('.health-chip.is-red')).toHaveCount(1);
      await expect(page.locator('.funnel li')).toHaveCount(8);
      await expect(page.locator('.funnel li').nth(3)).toContainText('12 · 13 left (52%) · 5 unknown')   // bgv-results Funnel fix (owner, 2 Dec; deliberately changed): "13 left", never a sign built twice;
      await expect(page.locator('.funnel-card')).toContainText('3 test accounts left out');
      await page.locator('select[name="funnel_days"]').selectOption('7');
      await expect(page.locator('.funnel li').first()).toContainText('20');
      await page.getByText('Include test accounts').click();
      await expect.poll(() => state.funnel.at(-1)).toContain('tests=1');
      await fits(page);
      await page.screenshot({path: info.outputPath(`overview-funnel-${width}.png`), fullPage: true});
      await page.getByRole('button', {name: 'Chemistry: open members stuck before this step'}).click();
      await expect(page.locator('#page-title')).toHaveText('Stuck before Chemistry');
      expect(state.users.at(-1)).toContain('filter=stuck%3Achemistry');
      await expect(page.locator('#report')).toContainText('su_stuck1');
      expect(errors).toEqual([]);
    });

    test('member page: timeline pages, notes add / edit / delete (escaped), receipt link', async ({page}, info) => {
      const {state} = await open(page);
      await page.locator('#member-jump').pressSequentially('su_found', {delay: 15});
      await expect(page.locator('#member-jump-list li')).toHaveCount(2);
      await page.keyboard.press('Enter');
      await expect(page.locator('#page-title')).toHaveText('Member su_found77');
      const timeline = page.locator('.timeline li');
      await expect(timeline).toHaveCount(51);
      await expect(timeline.first()).toContainText('Paid · Verification · Rs 1,999');
      await expect(timeline.first().getByRole('button', {name: 'Receipt DS-P1P1P1P1P1'})).toBeVisible();
      await page.getByRole('button', {name: 'Older'}).click();
      await expect(timeline.first()).toContainText('#51');
      await expect(page.getByRole('button', {name: 'Older'})).toBeDisabled();
      await page.getByRole('button', {name: 'Newer'}).click();
      await expect(timeline.first()).toContainText('Paid');
      const notes = page.locator('.notes-panel');
      await expect(notes.locator('.note').first()).toContainText('Earlier note <b>not bold</b>');      // shown as text, never HTML
      await expect(notes.locator('.note b')).toHaveCount(0);
      await notes.locator('textarea[name="admin_note"]').fill('Called the member about DigiLocker.');
      await notes.getByRole('button', {name: 'Add note'}).click();
      await expect(notes.locator('.note').first()).toContainText('Called the member about DigiLocker.');
      await notes.locator('.note').first().getByRole('button', {name: 'Edit'}).click();
      await notes.locator('textarea[aria-label="Edit note"]').fill('Called the member; retry tomorrow.');
      await notes.getByRole('button', {name: 'Save as new version'}).click();
      await expect(notes.locator('.note').first()).toContainText('edited');
      page.once('dialog', (d) => d.accept());
      await notes.locator('.note').last().getByRole('button', {name: 'Delete'}).click();
      await expect(notes.locator('.note')).toHaveCount(1);
      expect(state.notes.map((n) => n.body)).toEqual(['Called the member; retry tomorrow.']);
      await fits(page);
      await page.screenshot({path: info.outputPath(`member-timeline-notes-${width}.png`), fullPage: true});
    });

    test('problem reports: change status, assignee and reply note; filter by status', async ({page}, info) => {
      const {state} = await open(page);
      await go(page, 'problems', width);
      const card = page.locator('.triage-row[data-report="r1"]');
      await card.locator('select[name="triage"]').selectOption('in_progress');
      await card.locator('select[name="assignee"]').selectOption('owner@example.test');
      await card.locator('input[name="reply_note"]').fill('Looking into it');
      await card.getByRole('button', {name: 'Save'}).click();
      await expect.poll(() => state.triage.length).toBe(1);
      expect(state.triage[0]).toEqual({report_id: 'r1', triage: 'in_progress', assignee: 'owner@example.test', reply_note: 'Looking into it'});
      await page.locator('select[name="problem_status"]').selectOption('in_progress');
      await expect(page.locator('.triage-row')).toHaveCount(2);
      await page.locator('select[name="problem_status"]').selectOption('open');
      await expect(page.locator('.triage-row')).toHaveCount(0);
      await expect(page.locator('#report .empty')).toHaveText('No problem reports match.');
      await page.reload();                                                                      // the filter is in the address
      await expect(page.locator('select[name="problem_status"]')).toHaveValue('open');
      await fits(page);
      await page.screenshot({path: info.outputPath(`problems-${width}.png`), fullPage: true});
    });

    test('CSV export downloads the current list; "/" focuses the header search', async ({page}) => {
      const {state} = await open(page);
      await go(page, 'payments', width);
      const download = page.waitForEvent('download');
      await page.getByRole('button', {name: 'Export CSV'}).click();
      expect((await download).suggestedFilename()).toBe('dhashu-payments-2026-12-02.csv');
      expect(state.exports).toEqual(['/api/export/payments']);
      await page.locator('body').click({position: {x: 5, y: 5}});
      await page.keyboard.press('/');
      await expect(page.locator('#member-jump')).toBeFocused();
      for (const [k, v] of Object.entries({type: 'search', autocomplete: 'off', name: 'member_jump', 'data-1p-ignore': 'true'})) await expect(page.locator('#member-jump')).toHaveAttribute(k, v);
      await page.keyboard.type('zzz');
      await expect(page.locator('#member-jump-list')).toContainText('No members match');
      await page.keyboard.press('Escape');
      await expect(page.locator('#member-jump')).toHaveValue('');
      await fits(page);
    });
  });
}
