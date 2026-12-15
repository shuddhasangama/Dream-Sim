// bgv-results admin specs: one synthetic admin API for the funnel / Back / Verification / Payments /
// Marketing / every-page checks. The real template, CSS and JS are served; nothing reaches a server.
import {readFileSync} from 'node:fs';

const base = new URL('../../../admin_dashboard/', import.meta.url);
export const now = 1796193600;                     // 2 Dec 2026, 10:50 IST
export const SECTIONS = ['overview', 'users', 'sessions', 'checks', 'marketing', 'audit', 'activities', 'markets', 'waitlist', 'problems', 'guru', 'signzy', 'payments', 'resets', 'providers'];

export const FUNNEL = [['signed_up', 'Signed up', 5, null, null, 100], ['vision', 'Vision', 4, 1, 20, 80], ['stats', 'Stats', 2, 2, 50, 40], ['chemistry', 'Chemistry', 2, 0, 0, 40],
  ['paid', 'Paid', 2, 0, 0, 40], ['digilocker', 'DigiLocker', 2, 0, 0, 40], ['face', 'Face check', 2, 0, 0, 40], ['verified', 'Verified', 0, 2, 100, 0]];

export function board(owner = true) {
  const court = {check: 'court', label: 'Court record', words: 'Result not collected', tone: 'action', actions: owner ? ['recheck'] : [], request_id: 'req-court', next_step: 'Re-check result', required: true, no_reset: 'A reset could repeat a paid search; use Re-check result.'};
  const fir = {...court, check: 'fir', label: 'FIR', request_id: 'req-fir'};
  const emp = {check: 'employment', label: 'Employment', words: 'No employment record found', tone: 'action', actions: owner ? ['satisfied', 'not_satisfied', 'waived'] : [], request_id: 'req-emp', next_step: 'Decide: Satisfied, Not satisfied or Waive', required: true, no_reset: 'Nothing to reset: decide with the buttons.'};
  const docs = {check: 'documents', label: 'DigiLocker details', words: 'Waiting for review', tone: 'action', actions: owner ? ['satisfied', 'not_satisfied'] : [], request_id: 'req-doc', next_step: 'Decide: Satisfied or Not satisfied', required: false, no_reset: 'Nothing to reset.'};
  return {generated_at: now, can_act: owner, truncated: false, rule: 'Distinct members. Each member is counted once, in the first group that applies.',
    counts: {verified_today: 1, waiting_for_team: 2, members_turn: 1, working: 1, failed: 0},
    needs_action: [
      {user_id: 'su_907ff5744d19', phone: '98••••21', city: 'Bangalore', stage: 'Background checks', waiting: '1 day 4 h', waiting_since: now - 100800,
        blockers: ['Court result not collected', 'FIR result not collected', 'Employment needs a decision', 'DigiLocker details need a review'], checks: [court, fir, emp, docs], resets: []},
      {user_id: 'su_stall', phone: null, city: null, stage: 'DigiLocker', waiting: '35 min', waiting_since: now - 2100, blockers: ['DigiLocker stuck: can be reset'], checks: [],
        resets: owner ? [{step: 'digilocker', label: 'DigiLocker (Aadhaar + PAN)', state: 'retrieving', reason: null, next_action: 'Check with Signzy that nothing completed, then Reset this step', age_hours: 0.6}] : []}],
    in_progress: [{user_id: 'su_turn', phone: null, city: 'Bangalore', stage: 'Payment', checks: [], blockers: [], resets: [], turn: 'member'},
      {user_id: 'su_work', phone: null, city: null, stage: 'DigiLocker', checks: [], blockers: [], resets: [], turn: 'working'}]};
}

const wide = Array.from({length: 4}, (_, i) => ({user_id: `su_member${i}`, journey_state: 'onboarding', bgv_status: 'declared', phone: '•••• 000' + i, city: 'Bangalore', signup_flow: 'Current signup', created_at: now, last_seen_at: now, auth_enabled: true}));

export function data(path, search, state) {
  const g = {generated_at: now};
  const q = new URLSearchParams(search);
  if (path === '/api/session') return {email: 'owner@example.test', role: state.role || 'owner', sections: state.sections || SECTIONS, csrf: 'synthetic', payment_mode: 'Test payments'};
  if (path.endsWith('/overview')) return {...g, metrics: [{label: 'Enabled accounts', value: 123456, note: 'Synthetic', filter: 'enabled'}, {label: 'Not recorded yet', value: null, note: 'Synthetic'}], groups: [], funnel: [],
    launch: [{label: 'Verification paid', value: 2, section: 'payments'}, {label: 'Signzy pauses active', value: 0, section: 'signzy'}],
    health: [{key: 'server', label: 'Server', tone: 'green', text: 'Ready (database answers)'}], open_problems: 1};
  if (path === '/api/funnel') {
    state.funnel = (state.funnel || 0) + 1;
    return {...g, cities: ['Bangalore', 'Mysore'], city: q.get('city') || '', days: q.get('days'), include_tests: false, test_accounts_left_out: 1, chemistry_unknown: 2,
      rule: 'Cumulative: a member counts at every step up to the furthest step they reached, so each step is at most the one before.',
      chemistry_note: 'Chemistry is recorded from 2 Dec 2026.',
      steps: FUNNEL.map(([key, label, count, drop, pct, conv]) => ({key, label, count, drop, drop_pct: pct, conversion_pct: conv, clickable: key !== 'signed_up', biggest_drop: key === 'verified', ...(key === 'chemistry' ? {unknown: 2} : {})}))};
  }
  if (path === '/api/search/users') return {...g, rows: Array.from({length: 50}, (_, i) => ({...wide[0], user_id: `su_found${String(i).padStart(2, '0')}`})), has_more: Number(state.body?.page || 1) < 2, searched: true};
  if (path.endsWith('/users')) { state.users = (state.users || []).concat(search); return {...g, rows: Array.from({length: 50}, (_, i) => ({...wide[0], user_id: `su_row${String(i).padStart(2, '0')}`})), has_more: Number(q.get('page') || 1) < 2}; }
  if (/^\/api\/members\/[^/]+$/.test(path) && path !== '/api/members/notes') return {...g, account: {user_id: decodeURIComponent(path.split('/').pop()), phone: '•••• 3210', city: 'Bangalore', signup_flow: 'Current signup', journey_state: 'onboarding', bgv_status: 'declared', auth_enabled: true, last_seen_at: now},
    sessions: [], verification: [], payments: [], problems: []};
  if (path.endsWith('/timeline')) return {events: [], has_more: false, total: 0};
  if (path.endsWith('/notes')) return {notes: [], can_delete: true, max_length: 1000};
  if (path.startsWith('/api/verification/member/')) return {...g, user_id: 'x', overall: 'in_progress', overall_label: 'Waiting for: FIR check', can_act: true, environment_note: 'Sandbox results stay labelled sandbox.', checks: [{check: 'fir', label: 'FIR check', operation: 'fir_result', request_id: 'req-fir', state: 'outcome_unknown', plain: 'Result not received', required: true, actions: ['recheck'], next_step: 'Re-check result'}]};
  if (path === '/api/verification/board') return board(state.role !== 'support');
  if (path === '/api/verification/recheck') { state.actions = (state.actions || []).concat('recheck'); return {mode: 'first_lookup', state: 'queued', overall: 'in_progress', overall_label: 'Waiting for: Employment'}; }
  if (path === '/api/verification/review') { state.actions = (state.actions || []).concat('review:' + state.body?.decision); return {decision: state.body?.decision, overall: 'verified', overall_label: 'Verified'}; }
  if (path === '/api/verification/reset') { state.actions = (state.actions || []).concat('reset'); return {state: 'reset'}; }
  if (path.endsWith('/checks')) return {...g, rows: [{operation: 'fir_result', label: 'FIR result', environment: 'preproduction', state: 'outcome_unknown', checks: 2}, {operation: 'DigiLocker', label: 'DigiLocker session', environment: 'preproduction', state: 'complete', checks: 3}],
    pauses: [], errors: q.get('errors') === 'all' ? [{reference: 'ERR-OLD1', occurred_at: '2026-11-01T10:00:00+00:00', user_id: null, where: 'Verification summary', error_type: 'server'}] : [], errors_window: q.get('errors') === 'all' ? 'all' : 'last 7 days', older_errors: q.get('errors') === 'all' ? 0 : 1,
    notes: ['Check counts are request/session records, not distinct verified people.']};
  if (path === '/api/check-records') return {...g, rows: [{user_id: 'su_member0', state: 'complete', created_at: now, updated_at: now}], has_more: false};
  if (path.endsWith('/resets')) return {...g, rows: [], history: [{user_id: 'su_old', step: 'digilocker', previous_state: 'outcome_unknown', reason: 'Signzy confirmed nothing completed', actor: 'owner', created_at: now - 9000}]};
  if (path.endsWith('/marketing')) return {...g, cities: [{city: 'Bangalore', registrations: 3}, {city: 'Not set', registrations: 1}], page: 1, has_more: false, payments: [{mode: 'test', users: 1}],
    by_day: [{day: '2026-12-02', registrations: 1}, {day: '2026-12-01', registrations: 2}, {day: '2026-11-30', registrations: 0}], summary: {app_signups: 4, paid_verifications: 1, paid_test: 1, paid_live: 0},
    days: q.get('days') || 'all', city: q.get('city') || '', city_options: ['Bangalore', 'Not set'], timezone: 'IST', rule: 'App sign-ups count distinct enabled accounts. Days are India time (IST).',
    waitlist: {registrations: 5, people: 4, duplicates: 1, test_entries: 1, days: 'all', timezone: 'IST', by_city: [{city: 'Bangalore', registrations: 5, people: 4}], by_day: [{day: '2026-11-18', registrations: 5}]},
    notes: ['Synthetic note.'], unavailable: ['App downloads', 'Campaign attribution']};
  if (path.endsWith('/payments')) return {...g, mode: 'test', test_mode: true, webhook_last_received_at: now - 3600, webhook_hint: null, abuse_24h: {}, paid_totals: {verification: 199900},
    summary: {paid: {test: {count: 1, amount: 199900}, live: {count: 0, amount: 0}}, refunded: {test: {count: 0, amount: 0}, live: {count: 0, amount: 0}}, open: {test: {count: 1, amount: 49900}, live: {count: 0, amount: 0}}},
    payments: [{id: 'p1', member: 'su_907ff5744d19', phone: '98••••21', product: 'verification', amount: 199900, currency: 'INR', mode: 'test', test_payment: true, status: 'paid', created_at: now - 7200, started_at: now - 7200, paid_at: now - 7000, updated_at: now - 7000,
      can_refund: true, receipt: true, receipt_number: 'DS-P1P1P1P1P1', payment_reference: 'pay_…8F2k', refund_note: null},
    {id: 'p2', member: 'su_member1', phone: null, product: 'guru', amount: 49900, currency: 'INR', mode: 'test', test_payment: true, status: 'pending', created_at: now - 600, started_at: now - 600, paid_at: null, can_refund: false, receipt: false, receipt_number: 'DS-P2', payment_reference: null, refund_note: 'Only a completed payment can be refunded.'}]};
  if (path === '/api/payments/receipt/p1') return {receipt_number: 'DS-P1P1P1P1P1', label: 'Verification', amount: 199900, currency: 'INR', paid_at: now - 7000, started_at: now - 7200, status: 'paid', status_label: 'Paid', payment_reference: 'pay_…8F2k', member: 'su_907ff5744d19', test_payment: true, note: 'Payment receipt. Not a tax invoice.'};
  if (path === '/api/payments/receipt/p1/printed') { state.actions = (state.actions || []).concat('printed'); return {ok: true}; }
  if (path.endsWith('/problems')) return {...g, admins: ['owner@example.test'], rows: [{id: 'r1', category: 'payment', triage: 'open', member: 'su_member1', created_at: now - 500, message: 'The receipt did not open.', assignee: null, reply_note: ''},
    {id: 'r2', category: 'other', triage: 'resolved', member: 'su_member2', created_at: now - 900, message: 'Fixed itself.', assignee: null, reply_note: ''}]};
  if (path.endsWith('/sessions')) return {...g, rows: [{reference: 'abcdef123450', user_id: 'su_member0', type: 'mobile', status: 'Access valid', signed_in_at: now, access_expires_at: now, expires_at: now + 86400, revoked_at: null, account_last_active_at: now}], has_more: false, total: 1, statuses: ['Access valid'], notes: []};
  if (path.endsWith('/markets')) return {...g, markets: [{id: 'BLR', name: 'Bangalore', discovery: true, verification: true, payments: true, restaurants: false, support: true, paused: false}]};
  if (path.endsWith('/activities')) return {...g, suggestions: []};
  if (path === '/api/providers/transactions/signzy') return {transactions: [], message: 'Checks paused in this environment.'};
  if (path === '/api/providers/transactions/razorpay') return {transactions: [{
    transaction_id: 'purchase123', label: 'guru', status: 'checkout_ready / unpaid',
    initiated_at: now - 300, last_checked_at: null, enabled: true, reason: ''
  }], message: ''};
  if (path.endsWith('/signzy')) return {...g, backoff_minutes: [5, 15, 60], rows: []};
  if (path.endsWith('/providers')) return {...g, providers: ['signzy', 'razorpay'], owner_member_set: false};
  if (path.endsWith('/guru')) return {...g, rows: [], ai_configured: true, model: 'gpt-5.4-mini'};
  // Guru admin page (built in parallel; the same answer shape as its own spec, admin-guru.spec.js).
  if (path === '/api/guru/admin') {
    const day = (i) => new Date((now - (13 - i) * 86400) * 1000 + 19800000).toISOString().slice(0, 10);
    return {generated_at: now, mode: 'paid', active_subscribers: 1, price_label: '₹199/month', max_days: 365, default_days: 30, mode_history: [],
      status: {subscriptions: null, subscriptions_detail: null, plan_set: false, billing_mode: 'test', guru_mode: 'paid', can_subscribe: null, reason: 'Not checked yet: press Check now to see whether members can subscribe.', checked_at: null},
      usage: {members_today: 3, members_7d: 9, members_30d: 14, messages_today: 27, messages_7d: 180, ai_replies_7d: 120, guided_replies_7d: 60, together_7d: 4, helpful_30d: 31, not_helpful_30d: 2,
        cost_estimate_30d_inr: 64.5, cost_per_reply_inr: 0.25, ai_replies_30d: 258, chart: Array.from({length: 14}, (_, i) => ({day: day(i), messages: i * 2, members: i % 4})), counting_since: day(0)},
      subscribers: {active: 1, grace: 0, cancelled: 2, locked: 1, renewals_next_7_days: 1, new_this_month: 1, cancelled_this_month: 0, money_paise: {this_month: {test: 19900, live: 0}, last_month: {test: 39800, live: 0}}, note: 'Gifts and free access are never counted as money.'},
      members: {rows: [{user_id: 'su_sub001', phone: '98••••21', access: 'subscription', access_label: 'Subscription', status: 'active', ends_at: null, gift_active: false, last_used_at: now - 3600, messages: 42}], page: 1, has_more: false, total: 1, testers_env: 1}};
  }
  if (path.endsWith('/waitlist')) return {...g, invites: [], entries: [], invite_days: 7, can_send: false};
  if (path.endsWith('/audit')) return {...g, rows: [{email: 'owner@example.test', action: 'report_view', section: 'overview', created_at: now}], notes: []};
  if (path.startsWith('/api/export/')) return '__csv__';
  return {...g, rows: [], has_more: false};
}

export async function openAdmin(page, {role = 'owner', sections, path = '/admin-preview'} = {}) {
  const state = {role, sections, requests: [], errors: []};
  page.on('pageerror', (e) => state.errors.push(e.message));
  page.on('console', (m) => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) state.errors.push(m.text()); });
  await page.route(/\/admin-preview(\?.*)?$/, (r) => r.fulfill({contentType: 'text/html', body: readFileSync(new URL('templates/dashboard.html', base), 'utf8')}));
  await page.route('**/static/**', (r) => {
    const name = new URL(r.request().url()).pathname.replace('/static/', '');
    const type = name.endsWith('.js') ? 'text/javascript' : name.endsWith('.css') ? 'text/css' : name.endsWith('.svg') ? 'image/svg+xml' : name.endsWith('.png') ? 'image/png' : 'font/ttf';
    try { return r.fulfill({contentType: type, body: readFileSync(new URL('static/' + name, base))}); } catch { return r.fulfill({status: 404, body: ''}); }
  });
  await page.route('**/api/**', (r) => {
    const u = new URL(r.request().url());
    state.requests.push(r.request().method() + ' ' + u.pathname + u.search);
    try { state.body = r.request().postDataJSON() || null; } catch { state.body = null; }
    const value = data(u.pathname, u.search, state);
    if (value === '__csv__') return r.fulfill({contentType: 'text/csv', headers: {'Content-Disposition': 'attachment; filename="x.csv"'}, body: 'a,b\n'});
    return r.fulfill({json: value});
  });
  // dec3 (deliberately changed): the admin session is tab-scoped; this page is the tab that signed in.
  await page.addInitScript(() => { try { sessionStorage.setItem('dhashu-admin.tab', '1'); } catch { /* storage off */ } });
  await page.goto(path);
  return state;
}

export const go = async (page, s) => {
  if ((page.viewportSize()?.width || 1280) < 1024 && !(await page.locator('#navigation').isVisible())) await page.getByRole('button', {name: 'Menu'}).click();
  await page.locator(`#navigation button[data-section="${s}"]`).click();
};

// Visible text that must never be on an admin page.
export const BAD_TEXT = /--\d|(^|[^\w.])-0(?![\d.])|\bNaN\b|\bundefined\b|\bnull\b|-\d+(\.\d+)?%|\b\d{4}-\d{2}-\d{2}\b/;
export const RAW_CODES = /\b(outcome_unknown|needs_review|not_confirmed|individual_search|individual_result|fir_search|fir_result|current_employer|digilocker_details|result_available|history_available)\b/;
