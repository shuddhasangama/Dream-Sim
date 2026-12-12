// full-journey (admin fixes 1-14): every admin page at 1280 and 1024 px. The real template, CSS and
// JS are served; the API answers synthetic data (the routes themselves are tested against a real
// database in Python: test_admin_*.py, test_provider_status.py). Checks: every sidebar page opens
// with no console error, the page never scrolls sideways (wide tables scroll inside their card), the
// tab icon is linked, the header chip says the real payment mode, and the new controls work.
import {test, expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

const base = new URL('../../admin_dashboard/', import.meta.url);
const SHOTS = '../dev-reports/final/screens/';
const now = 1796000000;
const SECTIONS = ['overview', 'users', 'sessions', 'checks', 'marketing', 'audit', 'activities', 'markets', 'waitlist', 'problems', 'guru', 'signzy', 'payments', 'resets', 'providers'];
const wide = Array.from({length: 4}, (_, i) => ({user_id: `synthetic-member-${i}`, journey_state: 'onboarding', bgv_status: 'declared', phone: '•••• 000' + i,
  city: 'Bangalore', signup_flow: 'Current signup', created_at: now, last_seen_at: now, auth_enabled: true, verified_phone: true, extra_column_one: 'a long value to make the table wide', extra_column_two: 'another long value'}));

function data(path, search) {
  const g = {generated_at: now};
  if (path === '/api/session') return {email: 'owner@example.test', role: 'owner', sections: SECTIONS, csrf: 'synthetic', payment_mode: 'Test payments'};
  if (path.endsWith('/overview')) return {...g, metrics: [{label: 'Enabled accounts', value: 4, note: 'Synthetic', filter: 'enabled'}], groups: [], funnel: [],
    launch: [{label: 'Verification paid', value: 2, section: 'payments'}, {label: 'Signzy pauses active', value: 0, section: 'signzy'}, {label: 'Push-enabled members', value: 1, section: 'users'}]};
  if (path.endsWith('/users')) return {...g, rows: wide, has_more: false};
  if (path.endsWith('/sessions')) return {...g, rows: wide.map((w, i) => ({reference: 'abcdef12345' + i, user_id: w.user_id, type: 'mobile', status: i ? 'Revoked' : 'Access valid', signed_in_at: now,
    access_expires_at: now, expires_at: now + 86400, revoked_at: i ? now : null, account_last_active_at: now, _session_id: 'abcdef1234567890' + i})), has_more: false, total: 4,
    statuses: ['Access valid', 'Refresh available', 'Login required', 'Expired', 'Revoked'], notes: ['Synthetic note.']};
  if (path.endsWith('/markets')) return {...g, markets: [{id: 'BLR', name: 'Bangalore', discovery: true, verification: true, payments: true, restaurants: false, support: true, paused: false}]};
  if (path.endsWith('/activities')) return {...g, suggestions: []};
  if (path.endsWith('/marketing')) {   // adithya-merge (perf-limit): the city list is paged, 50 a page
    const page = Number(new URLSearchParams(search).get('page') || 1);
    return {...g, cities: [{city: page === 1 ? 'Bangalore' : 'Mysore', registrations: 3}], page, has_more: page === 1, payments: [], notes: ['Synthetic note.']};
  }
  if (path.endsWith('/signzy')) return {...g, backoff_minutes: [5, 15, 60], rows: [{active: 0, error_code: 'authentication_failed', environment: 'preproduction', operation: '*', paused_at: now, resume: 'automatic', recheck_count: 1, last_recheck_at: now, resume_reason: 'credentials accepted'}]};
  if (path.endsWith('/payments')) return {...g, mode: 'test', test_mode: true, payments: [], paid_totals: {}, abuse_24h: {}, webhook_last_received_at: null, webhook_hint: 'No Razorpay webhook has arrived yet.'};
  if (path === '/api/verification/board') return {...g, can_act: true, rule: 'Distinct members.', truncated: false, counts: {verified_today: 0, waiting_for_team: 1, members_turn: 0, working: 0, failed: 0}, in_progress: [],
    needs_action: [{user_id: 'synthetic-member-1', phone: '98••••01', city: 'Bangalore', stage: 'Background checks', waiting: '3 h', blockers: ['FIR result not collected'], resets: [],
      checks: [{check: 'fir', label: 'FIR', words: 'Result not collected', tone: 'team', actions: [], request_id: 'r1', next_step: 'Ask Signzy for the result of this case', required: true, no_reset: 'A reset could repeat a paid search; use Re-check result.'}]}]};
  if (path.endsWith('/resets')) return {...g, rows: [{user_id: 'synthetic-member-1', step: 'fir_search', state: 'outcome_unknown', label: 'FIR search', provider: 'Signzy', resettable: false,
    why_not: 'The provider may already have run and charged this search.', next_action: 'Ask Signzy for the result', age_hours: 3}], history: []};
  if (path.endsWith('/providers')) return {...g, providers: ['signzy', 'razorpay', 'msg91', 'openai_text', 'openai_images', 'firebase', 'sentry'], owner_member_set: false};
  if (path === '/api/providers/check') return {provider: 'razorpay', status: 'problem', latency_ms: 120, checked_at: now,
    items: [{label: 'Keys valid', ok: true, detail: 'Razorpay accepted the keys.', fix: ''}, {label: 'Subscriptions enabled', ok: false, detail: 'Subscriptions is off in the Razorpay account (the plans API answered 401).', fix: 'Razorpay dashboard: ask Razorpay to enable Subscriptions on this account'}]};
  if (path.startsWith('/api/members/')) return {...g, account: {user_id: 'synthetic-member-1', phone: '•••• 0001', city: 'Bangalore', signup_flow: 'Current signup', journey_state: 'onboarding', bgv_status: 'declared', auth_enabled: true, last_seen_at: now},
    sessions: [{reference: 'abcdef123456', type: 'mobile', signed_in_at: now, status: 'Live'}], verification: [{step: 'digilocker', state: 'complete', detail: 'digilocker-screening-v3', updated_at: now}], payments: [], problems: []};
  if (path.endsWith('/guru')) return {...g, rows: [], ai_configured: true, model: 'gpt-5.4-mini'};
  if (path.endsWith('/waitlist')) return {...g, invites: [], entries: [{entry_id: 'e1', city: 'Bangalore', status: 'waiting', contact: 'Asha R. · as•••@example.invalid', created_at: now}]};
  return {...g, rows: [], has_more: false};
}

async function open(page, consoleErrors) {
  page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('pageerror', (e) => consoleErrors.push(e.message));
  await page.route('**/admin-preview', (r) => r.fulfill({contentType: 'text/html', body: readFileSync(new URL('templates/dashboard.html', base), 'utf8')}));
  await page.route('**/static/**', (r) => {
    const name = new URL(r.request().url()).pathname.replace('/static/', '');
    const type = name.endsWith('.js') ? 'text/javascript' : name.endsWith('.css') ? 'text/css' : name.endsWith('.svg') ? 'image/svg+xml' : name.endsWith('.png') ? 'image/png' : 'font/ttf';
    return r.fulfill({contentType: type, body: readFileSync(new URL('static/' + name, base))});
  });
  await page.route('**/api/**', (r) => { const u = new URL(r.request().url()); return r.fulfill({json: data(u.pathname, u.search)}); });
  // dec3 (deliberately changed): the admin session is tab-scoped; this page is the tab that signed in.
  await page.addInitScript(() => { try { sessionStorage.setItem('dhashu-admin.tab', '1'); } catch { /* storage off */ } });
  await page.goto('/admin-preview');
}

for (const width of [1280, 1024]) {
  test.describe(`admin at ${width} px`, () => {
    test.use({viewport: {width, height: 860}});

    test('every page opens, nothing scrolls sideways, no console errors', async ({page}) => {
      const errors = [];
      await open(page, errors);
      await expect(page.locator('link[rel="icon"][href="/static/favicon.svg?v=20261209"]')).toHaveCount(1);
      // admin-fixes item 8 (owner, 2 Dec; deliberately changed): no billing-mode chip in the header; the mode is on Payments.
      await expect(page.locator('#fees-policy')).toHaveCount(0);
      // Resets merged (owner, 2 Dec; deliberately changed): Verification resets is no longer a menu item; it lives in Verification & errors.
      await expect(page.locator('#navigation button[data-section="resets"]')).toHaveCount(0);
      for (const s of SECTIONS.filter((x) => x !== 'resets')) {
        const label = await page.locator(`#navigation button[data-section="${s}"]`).textContent();
        await page.locator(`#navigation button[data-section="${s}"]`).click();
        await expect(page.locator('#page-title')).toHaveText(label);
        await expect(page.locator('#report[aria-busy="false"]')).toBeVisible();
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), `${s} scrolls sideways`).toBe(true);
        if (width === 1280 || ['overview', 'providers', 'markets', 'sessions'].includes(s)) await page.screenshot({path: `${SHOTS}admin-${s}-${width}.png`, fullPage: true});
      }
      expect(errors).toEqual([]);
    });

    test('new controls: launch cards, provider check, toggles, signzy state, resets reason, sessions filter, member page', async ({page}) => {
      await open(page, []);
      await expect(page.locator('.launch-card')).toHaveCount(3);
      await page.locator(`#navigation button[data-section="providers"]`).click();
      await expect(page.locator('.provider-card')).toHaveCount(7);
      await page.locator('.provider-card').nth(1).getByRole('button', {name: 'Check now'}).click();
      await expect(page.locator('.provider-card').nth(1)).toContainText('Subscriptions is off in the Razorpay account');
      await expect(page.locator('.provider-card').nth(1)).toContainText('Fix: Razorpay dashboard');
      await page.locator(`#navigation button[data-section="markets"]`).click();
      // markets-admin (owner, 2 Dec; markup changed, same intent): the status now sits in the row's Status cell.
      await expect(page.locator('.market-state')).toHaveText('Not ready: needs Restaurants');
      await expect(page.locator('.switch-row input[role="switch"]')).toHaveCount(6);
      for (const box of await page.locator('.switch-row').all()) expect((await box.boundingBox()).height).toBeGreaterThanOrEqual(44);
      await page.locator(`#navigation button[data-section="signzy"]`).click();
      await expect(page.locator('.state-banner')).toContainText('No active pause');
      await expect(page.locator('#report')).toContainText('Resolved · authentication_failed');
      // Resets merged (deliberately changed): a step that cannot be reset says why on the member's card.
      await page.locator(`#navigation button[data-section="checks"]`).click();
      await expect(page.locator('#report .vinfo')).toContainText('No reset: A reset could repeat a paid search');
      await page.locator(`#navigation button[data-section="activities"]`).click();
      // ci-81 (Verification page redesign, markup changed, same intent): that page now has several empty-state lines,
      // so a bare '.empty' matched them while Activity review was still loading. Wait for Activity review's own empty state.
      await expect(page.locator('.empty', {hasText: 'No activity suggestions to review'})).toBeVisible();
      await page.locator(`#navigation button[data-section="marketing"]`).click();          // a capped list never hides rows
      await expect(page.locator('#pagination')).toBeVisible();
      await expect(page.locator('#page-number')).toHaveText('Page 1');
      await page.locator('#next').click();
      await expect(page.locator('#report')).toContainText('Mysore');
      await expect(page.locator('#page-number')).toHaveText('Page 2');
      await expect(page.locator('#next')).toBeDisabled();
      await page.locator(`#navigation button[data-section="payments"]`).click();
      await expect(page.locator('#report')).toContainText('Webhook last received: never');
      await expect(page.locator('.result-count')).toHaveText('0 results');
      await page.locator(`#navigation button[data-section="sessions"]`).click();
      await expect(page.locator('.result-count')).toHaveText('4 sessions');
      await expect(page.getByRole('button', {name: 'Revoke', exact: true})).toHaveCount(1);       // only the live one
      await page.getByRole('button', {name: 'synthetic-member-1'}).first().click();
      await expect(page.locator('#page-title')).toHaveText('Member synthetic-member-1');
      await expect(page.locator('#report')).toContainText('digilocker-screening-v3');
    });
  });
}
