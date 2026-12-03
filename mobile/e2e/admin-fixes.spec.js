// admin-fixes (owner walk-through, 2 Dec): Users search + autofill guard, refund layout at 1280/1024/768,
// sticky sidebar with no large gaps at 1440/1280/1024/768, compact menu, every page has its own address
// (refresh, Back/Forward), no billing chip in the header, waitlist states, receipts, plain member values,
// Overview numbers and Marketing registrations. The real template, CSS and JS are served; the API answers
// synthetic data (the routes are tested against a real database in test_admin_fixes.py). Screenshots go to
// the test output folder.
import {test, expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

const base = new URL('../../admin_dashboard/', import.meta.url);
const now = 1796000000;
const SECTIONS = ['overview', 'users', 'sessions', 'checks', 'marketing', 'audit', 'activities', 'markets', 'waitlist', 'problems', 'guru', 'signzy', 'payments', 'resets', 'providers'];
const ADMIN_EMAIL = 'saravana.kumar@example.test';
const people = Array.from({length: 60}, (_, i) => ({user_id: `synthetic-member-${String(i).padStart(2, '0')}`, journey_state: 'onboarding', bgv_status: i % 3 ? 'declared' : 'verified',
  phone: '•••• ' + String(1000 + i), city: 'Bangalore', signup_flow: 'Current signup', created_at: now, last_seen_at: now, auth_enabled: true, verified_phone: true}));
const payments = [
  {id: 'p1', member: 'su_907ff5744d19', product: 'verification', amount: 199900, test_payment: true, status: 'paid', created_at: now, receipt: true, receipt_number: 'DS-P1P1P1P1P1',
    payment_reference: 'pay_…8F2k', paid_at: now, can_refund: true, refund_note: null},
  {id: 'p2', member: 'synthetic-member-01', product: 'guru', amount: 19900, test_payment: true, status: 'paid', created_at: now, receipt: true, receipt_number: 'DS-P2P2P2P2P2',
    payment_reference: 'pay_…a1b2', paid_at: now, can_refund: false, refund_note: "Guru subscriptions are cancelled from the member's app, not refunded here.", paid_until: now + 86400, subscription_status: 'active'},
  ...Array.from({length: 14}, (_, i) => ({id: 'f' + i, member: 'synthetic-member-0' + (i % 9), product: 'verification', amount: 199900, test_payment: true, status: 'failed', created_at: now, receipt: false, can_refund: false, refund_note: 'Only a completed payment can be refunded.'})),
];

function api(path, search, state, body) {
  const g = {generated_at: now};
  const q = new URLSearchParams(search);
  if (path === '/api/session') return {email: ADMIN_EMAIL, role: 'owner', sections: SECTIONS, csrf: 'synthetic', payment_mode: 'Test payments'};
  if (path === '/api/search/users') {
    state.searches.push(body.q);
    const text = String(body.q).toLowerCase();
    return {...g, rows: people.filter((p) => p.user_id.includes(text)).slice(0, 50), has_more: false, searched: true, notes: ['Synthetic note.']};
  }
  if (path.endsWith('/overview')) return {...g, metrics: [{label: 'Enabled accounts', value: 60, note: 'Synthetic', filter: 'enabled'}, {label: 'Disabled accounts', value: 0, note: 'Synthetic', filter: 'disabled'}], groups: [], funnel: []};
  if (path.endsWith('/users')) return {...g, rows: people.slice(0, 50), has_more: true, notes: ['Synthetic note.']};
  if (path.endsWith('/payments')) {
    const status = q.get('status');
    return {...g, mode: 'test', test_mode: true, payments: status ? payments.filter((p) => p.status === status) : payments, paid_totals: {verification: 199900}, abuse_24h: {}, webhook_last_received_at: now};
  }
  if (path === '/api/payments/receipt/p1') return {receipt_number: 'DS-P1P1P1P1P1', label: 'Verification', amount: 199900, currency: 'INR', paid_at: now, status: 'paid', status_label: 'Paid', payment_reference: 'pay_…8F2k', member: 'su_907ff5744d19', test_payment: true, note: 'Payment receipt. Not a tax invoice.'};
  if (path === '/api/payments/refund') { state.refunds.push(body); return {id: body.purchase_id, refund_status: 'processed', status: 'refunded'}; }
  if (path.endsWith('/checks')) return {...g, stuck_by_step: Array.from({length: 30}, (_, i) => ({step: 'step ' + i, members: i})), rows: [], pauses: [], errors: []};
  if (path.endsWith('/sessions')) return {...g, rows: [], has_more: false, total: 0, statuses: ['Access valid', 'Revoked'], notes: []};
  if (path.endsWith('/marketing')) return {...g, cities: [{city: 'Bangalore', registrations: 3}], page: 1, has_more: false, payments: [], notes: [],
    waitlist: {registrations: 2, test_entries: 1, days: 30, by_city: [{city: 'Bangalore', registrations: 2}], by_day: [{day: '2026-12-02', registrations: 2}]}};
  if (path.endsWith('/waitlist')) return {...g, invite_days: 30, can_send: false, link_problem: null, missing_settings: state.missingKey ? [{setting: 'WAITLIST_HASH_KEY', message: 'Set WAITLIST_HASH_KEY on dhashu-admin (the invite-code hash key (32 characters or more)) to create invites.'}] : [],
    entries: [{entry_id: 'e1', city: 'Bangalore', status: state.invited ? 'invited' : 'waiting', contact: 'Asha R. · as•••@example.com', created_at: now, registrations: 2, entry_ids: ['e1', 'e1b'], test_entry: false},
      {entry_id: 'e2', city: 'Bangalore', status: 'waiting', contact: 'Deploy S. · sm•••@example.invalid', created_at: now, registrations: 1, entry_ids: ['e2'], test_entry: true}],
    invites: state.invited ? [{invite_id: 'i1', entry_id: 'e1', contact: 'Asha R. · as•••@example.com', city: 'Bangalore', status: 'pending', created_at: now, expires_at: now + 30 * 86400}] : []};
  if (path === '/api/waitlist/invites') { state.invited = true; return {invite_id: 'i1', entry_id: 'e1', code: 'ABCDE-FGHJK', link: 'https://app.example.org/invite/ABCDE-FGHJK', link_problem: null, expires_at: now + 30 * 86400, status: 'pending'}; }
  if (path === '/api/user-summary') return {...g, account: [{user_id: 'synthetic-member-01', auth_enabled: true, locked_at: null, lock_reason: null, journey_state: 'onboarding', bgv_status: 'declared', locked: false}], checks: [], lock_history: [], can_lock: true};
  if (path.endsWith('/providers')) return {...g, providers: ['signzy'], owner_member_set: true};
  if (path.endsWith('/resets')) return {...g, rows: [], history: []};
  if (path.endsWith('/signzy')) return {...g, rows: [], backoff_minutes: [5, 15, 60]};
  if (path.endsWith('/guru')) return {...g, rows: [], ai_configured: false};
  if (path.endsWith('/markets')) return {...g, markets: []};
  if (path.endsWith('/activities')) return {...g, suggestions: []};
  return {...g, rows: [], has_more: false};
}

async function open(page, {path = '/admin-preview', state = {}} = {}) {
  const errors = [];
  Object.assign(state, {searches: [], refunds: [], requests: [], ...state});
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  await page.route(/\/admin-preview(\?.*)?$/, (r) => r.fulfill({contentType: 'text/html', body: readFileSync(new URL('templates/dashboard.html', base), 'utf8')}));
  await page.route(/\/static\//, (r) => {
    const name = new URL(r.request().url()).pathname.replace('/static/', '');
    const type = name.endsWith('.js') ? 'text/javascript' : name.endsWith('.css') ? 'text/css' : name.endsWith('.svg') ? 'image/svg+xml' : name.endsWith('.png') ? 'image/png' : 'font/ttf';
    return r.fulfill({contentType: type, body: readFileSync(new URL('static/' + name, base))});
  });
  await page.route(/\/api\//, (r) => {
    const u = new URL(r.request().url());
    state.requests.push(u.pathname + u.search);
    let body = {};
    try { body = r.request().postDataJSON() || {}; } catch { body = {}; }
    return r.fulfill({json: api(u.pathname, u.search, state, body)});
  });
  // dec3 (deliberately changed): the admin session is tab-scoped; this page is the tab that signed in.
  await page.addInitScript(() => { try { sessionStorage.setItem('dhashu-admin.tab', '1'); } catch { /* storage off */ } });
  await page.goto(path);
  await expect(page.locator('#workspace')).toBeVisible();
  await expect(page.locator('#report[aria-busy="false"]')).toBeVisible();
  return {errors, state};
}
const nav = (page, s) => page.locator(`#navigation button[data-section="${s}"]`);
async function noSideScroll(page) { expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true); }

test.describe('Users search and autofill (1280 px)', () => {
  test.use({viewport: {width: 1280, height: 860}});

  test('the search box is a search, starts empty, filters as you type and says when nothing matches', async ({page}, info) => {
    const {state, errors} = await open(page);
    await nav(page, 'users').click();
    const box = page.locator('#user-search');
    await expect(box).toHaveValue('');
    for (const [k, v] of Object.entries({type: 'search', role: 'searchbox', name: 'member_search', autocomplete: 'off', 'data-1p-ignore': 'true', 'data-lpignore': 'true'})) await expect(box).toHaveAttribute(k, v);
    expect(await box.evaluate((i) => !!i.closest('#login-form'))).toBe(false);
    await expect(page.locator('#login-form input#email')).not.toHaveAttribute('value', /.+/);   // no built-in email in the login form
    await box.pressSequentially('member-07', {delay: 20});
    await expect(page.locator('#report tbody tr')).toHaveCount(1);
    await expect(page.locator('#report')).toContainText('synthetic-member-07');
    expect(state.searches.at(-1)).toBe('member-07');
    await page.screenshot({path: info.outputPath('users-search-after.png'), fullPage: false});
    await box.fill('');
    await box.pressSequentially('zzz', {delay: 20});
    await expect(page.locator('.search-empty')).toContainText("No members match 'zzz'");
    await page.locator('.search-empty').getByRole('button', {name: 'Clear'}).click();
    await expect(box).toHaveValue('');
    await expect(page.locator('#report tbody tr')).toHaveCount(50);
    expect(errors).toEqual([]);
  });

  test("a value the browser puts in by itself (the admin's own email) is removed and never searched", async ({page}) => {
    const {state} = await open(page);
    await nav(page, 'users').click();
    // fill() sets the value and fires input with no key press: what a password manager's autofill does.
    await page.locator('#user-search').fill(ADMIN_EMAIL);
    await expect(page.locator('#user-search')).toHaveValue('');
    await page.waitForTimeout(500);
    expect(state.searches).toEqual([]);
    await expect(page.locator('#report tbody tr')).toHaveCount(50);
  });
});

for (const width of [1280, 1024, 768]) {
  test.describe(`payments at ${width} px`, () => {
    test.use({viewport: {width, height: 900}});
    test('receipt and refund fit their card; the refund is an inline confirm with amount and reason', async ({page}, info) => {
      const {state} = await open(page);
      if (width < 1024) { await page.getByRole('button', {name: 'Menu'}).click(); }
      await nav(page, 'payments').click();
      const card = page.locator('.pay-card[data-payment="p1"]');
      await expect(card).toContainText('Receipt DS-P1P1P1P1P1');
      await expect(card).toContainText('Payment pay_…8F2k');
      const inside = async (locator) => {
        const c = await card.boundingBox(); const b = await locator.boundingBox();
        expect(b.x).toBeGreaterThanOrEqual(c.x - 1); expect(b.x + b.width).toBeLessThanOrEqual(c.x + c.width + 1);
      };
      const refund = card.getByRole('button', {name: 'Refund in full'});
      await inside(refund); await noSideScroll(page);
      await page.screenshot({path: info.outputPath(`refund-row-${width}.png`), clip: await card.boundingBox()});
      await refund.click();
      const confirm = card.locator('.refund-confirm');
      await expect(confirm).toContainText('Refund ₹1,999 in full to member su_907ff5744d19?');
      await expect(refund).toBeDisabled();
      for (const part of [confirm, confirm.getByRole('textbox'), confirm.getByRole('button', {name: 'Confirm refund'}), confirm.getByRole('button', {name: 'Cancel'})]) await inside(part);
      await noSideScroll(page);
      await page.screenshot({path: info.outputPath(`refund-confirm-${width}.png`), clip: await card.boundingBox()});
      // quick-fixes bug 3 (owner, 2 Dec; deliberately changed, same intent): the reason is optional and prefilled with a
      // default, so an empty reason is no longer refused; the owner's own reason is still sent as typed.
      await expect(confirm.getByRole('textbox')).toHaveValue('Refund requested');
      expect(state.refunds).toEqual([]);
      await confirm.getByRole('textbox').fill('Charged twice by mistake');
      await confirm.getByRole('button', {name: 'Confirm refund'}).click();
      await expect.poll(() => state.refunds).toEqual([{purchase_id: 'p1', reason: 'Charged twice by mistake'}]);
      // A paid payment that cannot be refunded here says why, with the button off.
      const guru = page.locator('.pay-card[data-payment="p2"]');
      await expect(guru.getByRole('button', {name: 'Refund in full'})).toBeDisabled();
      await expect(guru).toContainText('Guru subscriptions are cancelled');
      // A failed payment has no refund button at all.
      await expect(page.locator('.pay-card[data-payment="f0"]').getByRole('button', {name: 'Refund in full'})).toHaveCount(0);
    });
  });
}

test('View receipt shows the member\'s receipt, masked', async ({page}, info) => {
  await page.setViewportSize({width: 1280, height: 900});
  await open(page);
  await nav(page, 'payments').click();
  const card = page.locator('.pay-card[data-payment="p1"]');
  await card.getByRole('button', {name: 'View receipt'}).click();
  const receipt = card.locator('.receipt-panel');
  await expect(receipt).toContainText('Receipt DS-P1P1P1P1P1');
  await expect(receipt).toContainText('pay_…8F2k');
  await expect(receipt).toContainText('Payment receipt. Not a tax invoice.');
  await page.screenshot({path: info.outputPath('payments-receipt.png'), clip: await card.boundingBox()});
});

for (const width of [1440, 1280, 1024]) {
  test.describe(`sidebar at ${width} px`, () => {
    test.use({viewport: {width, height: 800}});
    test('stays in view on long pages, footer visible, no sideways scroll, no large empty gap', async ({page}, info) => {
      await open(page);
      await expect(page.locator('#fees-policy')).toHaveCount(0);                      // item 8: no billing chip in the header
      for (const s of ['users', 'payments', 'checks']) {
        await nav(page, s).click();
        await expect(page.locator('#report[aria-busy="false"]')).toBeVisible();
        await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
        const aside = await page.locator('aside').boundingBox();
        expect(aside.y).toBeGreaterThanOrEqual(-1); expect(aside.y).toBeLessThanOrEqual(1);
        await expect(page.locator('.sidebar-footer')).toBeInViewport();
        await expect(nav(page, s)).toHaveAttribute('aria-current', 'page');
        await noSideScroll(page);
        const gap = await page.evaluate(() => document.documentElement.scrollHeight - document.querySelector('main').getBoundingClientRect().height);
        expect(gap, `${s}: blank space beyond the content`).toBeLessThan(40);
        const filterGap = await page.evaluate(() => { const f = document.querySelector('.filters.card'); if (!f) return 0; const first = f.querySelector('label,select,input'); return first.getBoundingClientRect().top - f.getBoundingClientRect().top; });
        expect(filterGap, `${s}: blank area above the filters`).toBeLessThan(30);
        if (s === 'users') await page.screenshot({path: info.outputPath(`sidebar-${width}.png`)});
      }
    });
  });
}

test.describe('compact menu at 768 px', () => {
  test.use({viewport: {width: 768, height: 900}});
  test('the menu opens from a button, groups collapse, the current page is marked and the menu closes after a choice', async ({page}, info) => {
    await open(page);
    const toggle = page.getByRole('button', {name: 'Menu'});
    await expect(toggle).toHaveAttribute('aria-expanded', 'false');
    await expect(nav(page, 'payments')).toBeHidden();
    await toggle.click();
    await expect(toggle).toHaveAttribute('aria-expanded', 'true');
    await expect(page.locator('.nav-group > summary')).toHaveText(['Overview', 'Members', 'Verification', 'Money', 'Growth', 'System']);
    await page.screenshot({path: info.outputPath('menu-768.png')});
    await page.locator('.nav-group > summary', {hasText: 'Members'}).click();               // a group folds on narrow screens
    await expect(nav(page, 'users')).toBeHidden();
    await page.locator('.nav-group > summary', {hasText: 'Members'}).click();
    await nav(page, 'payments').click();
    await expect(page.locator('#page-title')).toHaveText('Payments');
    await expect(toggle).toHaveAttribute('aria-expanded', 'false');
    await toggle.click();
    await expect(nav(page, 'payments')).toHaveAttribute('aria-current', 'page');
    await page.keyboard.press('Escape');
    await expect(toggle).toHaveAttribute('aria-expanded', 'false');
    await noSideScroll(page);
  });
});

test.describe('every page has its own address (1280 px)', () => {
  test.use({viewport: {width: 1280, height: 860}});
  test('refresh keeps the page, filters and search; Back and Forward work; a copied link opens that page', async ({page}) => {
    await open(page);
    await expect(page.locator('#navigation .nav-group > summary')).toHaveText(['Overview', 'Members', 'Verification', 'Money', 'Growth', 'System']);
    await nav(page, 'payments').click();
    await page.locator('select[name="status"]').selectOption('paid');
    // Payments polish (owner, 2 Dec; deliberately changed): a filter applies as soon as it changes (no Apply button).
    await expect(page).toHaveURL(/\?s=payments&pstatus=paid$/);
    await page.reload();
    await expect(page.locator('#page-title')).toHaveText('Payments');
    await expect(page.locator('select[name="status"]')).toHaveValue('paid');
    await nav(page, 'users').click();
    await page.locator('#user-search').pressSequentially('member-12', {delay: 20});
    await expect(page).toHaveURL(/s=users&q=member-12/);
    await page.reload();
    await expect(page.locator('#user-search')).toHaveValue('member-12');
    await expect(page.locator('#report tbody tr')).toHaveCount(1);
    await page.goBack();
    await expect(page.locator('#page-title')).toHaveText('Users');
    await expect(page.locator('#user-search')).toHaveValue('');
    await page.goBack();
    await expect(page.locator('#page-title')).toHaveText('Payments');
    await page.goForward();
    await expect(page.locator('#page-title')).toHaveText('Users');
    // A copied link, and one naming a page this admin may not open or an outside address, stay inside.
    const fresh = await page.context().newPage();
    await open(fresh, {path: '/admin-preview?s=marketing'});
    await expect(fresh.locator('#page-title')).toHaveText('Marketing');
    await fresh.goto('/admin-preview?s=https://evil.example/&p=-3');
    await expect(fresh.locator('#page-title')).toHaveText('Overview');
    expect(new URL(fresh.url()).host).toBe(new URL(page.url()).host);
  });
});

test.describe('waitlist, member page, overview and marketing (1280 px)', () => {
  test.use({viewport: {width: 1280, height: 900}});
  test('missing setting is named and the button says why it is off', async ({page}) => {
    await open(page, {state: {missingKey: true}});
    await nav(page, 'waitlist').click();
    await expect(page.locator('#report')).toContainText('Set WAITLIST_HASH_KEY on dhashu-admin');
    await expect(page.getByRole('button', {name: 'Create invite link'}).first()).toBeDisabled();
    await expect(page.locator('#report')).not.toContainText("'WAITLIST_HASH_KEY'");
  });
  test('a new invite shows at once with the person invited; duplicates once; test entry hidden until asked', async ({page}, info) => {
    const {state} = await open(page);
    await nav(page, 'waitlist').click();
    await expect(page.locator('.wait-card')).toHaveCount(1);
    await expect(page.locator('.wait-card').first()).toContainText('2 registrations');
    await page.getByText('Show test entries (1)').click();
    await expect(page.locator('.wait-card')).toHaveCount(2);
    await expect(page.locator('.wait-card').last()).toContainText('Test entry');
    await page.getByText('Show test entries (1)').click();
    await page.locator('.wait-card').first().getByRole('button', {name: 'Create invite link'}).click();
    await expect(page.locator('.invite-made')).toContainText('ABCDE-FGHJK');
    await expect(page.locator('.invite-made')).toContainText('https://app.example.org/invite/ABCDE-FGHJK');
    await expect(page.locator('.wait-card').first()).toContainText('Invited');
    // waitlist-polish (owner, 2 Dec; wording deliberately changed): a pending invite reads "Not sent yet".
    await expect(page.locator('#report table')).toContainText('Not sent yet');
    expect(state.requests.filter((r) => r.startsWith('/api/reports/waitlist')).length).toBeGreaterThanOrEqual(2);   // re-read after the action
    await page.screenshot({path: info.outputPath('waitlist-after.png'), fullPage: true});
  });
  test('member page plain values, Overview links only when clickable, Marketing website registrations', async ({page}) => {
    await open(page);
    const enabled = page.getByRole('button', {name: 'View Enabled accounts'});
    await expect(enabled).toBeVisible();
    await expect(page.locator('p.metric')).toHaveText('0');                              // 0 opens nothing: plain number
    await nav(page, 'users').click();
    await page.getByRole('button', {name: 'synthetic-member-01'}).click();
    const account = page.locator('#report table').first();
    await expect(account.locator('td[data-field="auth_enabled"]')).toHaveText('Yes');
    await expect(account.locator('td[data-field="locked_at"]')).toHaveText('Not locked');
    await expect(account.locator('td[data-field="lock_reason"]')).toHaveText('—');
    await expect(account.locator('td[data-field="bgv_status"]')).toHaveText('Declared (not verified yet)');
    await nav(page, 'marketing').click();
    // Marketing polish (owner, 2 Dec; deliberately changed): its own section, registrations and people, test entries apart.
    await expect(page.locator('#report')).toContainText('Website waitlist (interest)');
    await expect(page.locator('#website-waitlist')).toContainText('2 registrations');
    await expect(page.locator('#website-waitlist')).toContainText('1 test entry not counted');
  });
});
