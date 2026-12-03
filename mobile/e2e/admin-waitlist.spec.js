// waitlist-polish (owner, 2 Dec 12:14): Admin › Waitlist invites at 1280 / 1024 / 768 px. The real
// template, CSS and JS are served; the API answers like test_waitlist_polish.py's real routes.
// Checks: one card per person with the most advanced status, invited / joined card states and
// buttons, New link confirm, Cancel invite, test-entry invites hidden until asked, per-row Mark sent /
// Cancel with no run-on text, plain status words, summary chips that filter and stay in the address,
// Export CSV beside Refresh. Screenshots to the test output folder.
import {test, expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

const base = new URL('../../admin_dashboard/', import.meta.url);
const now = 1796189131;           // 2 Dec 2026, 9:35 pm IST
const SECTIONS = ['overview', 'users', 'sessions', 'checks', 'marketing', 'audit', 'activities', 'markets', 'waitlist', 'problems', 'guru', 'signzy', 'payments', 'providers'];

function fresh() {
  return {
    calls: [],
    entries: [
      {entry_id: 'e1', city: 'Bangalore', status: 'invited', contact: 'Shekhar · sh•••@gmail.com', created_at: '2026-11-30T04:00:00+00:00', registrations: 2, entry_ids: ['e1', 'e1b'], test_entry: false, joined_at: null,
        invite: {invite_id: 'i1', status: 'pending', created_at: 1796182920, expires_at: 1798774920, sent_at: null, wrong_address: false}},
      {entry_id: 'e2', city: 'Bangalore', status: 'waiting', contact: 'Dhar · dh•••@gmail.com', created_at: '2026-11-30T05:00:00+00:00', registrations: 1, entry_ids: ['e2'], test_entry: false, joined_at: null, invite: null},
      {entry_id: 'e3', city: 'Bangalore', status: 'joined', contact: 'Asha R. · as•••@example.com', created_at: '2026-11-29T05:00:00+00:00', registrations: 1, entry_ids: ['e3'], test_entry: false, joined_at: 1796100000, invite: null},
      {entry_id: 'e4', city: null, status: 'invitation_expired', contact: 'Ravi · ra•••@example.com', created_at: '2026-11-01T05:00:00+00:00', registrations: 1, entry_ids: ['e4'], test_entry: false, joined_at: null, invite: null},
      {entry_id: 'e5', city: 'Bangalore', status: 'invited', contact: 'DEPLOYMENT r. · de•••@example.invalid', created_at: '2026-11-28T05:00:00+00:00', registrations: 1, entry_ids: ['e5'], test_entry: true, joined_at: null,
        invite: {invite_id: 'i5', status: 'pending', created_at: 1796000000, expires_at: 1798592000, sent_at: null, wrong_address: true}},
    ],
    invites: [
      {invite_id: 'i1', entry_id: 'e1', contact: 'Shekhar · sh•••@gmail.com', city: 'Bangalore', status: 'pending', created_at: 1796182920, expires_at: 1798774920, sent_at: null, used_at: null, test_entry: false, wrong_address: false},
      {invite_id: 'i2', entry_id: 'e2', contact: 'Dhar · dh•••@gmail.com', city: 'Bangalore', status: 'revoked', created_at: 1796100000, expires_at: 1798692000, sent_at: null, used_at: null, test_entry: false, wrong_address: false},
      {invite_id: 'i3', entry_id: 'e3', contact: 'Asha R. · as•••@example.com', city: 'Bangalore', status: 'used', created_at: 1796000000, expires_at: 1798592000, sent_at: 1796000500, used_at: 1796100000, test_entry: false, wrong_address: false},
      {invite_id: 'i5', entry_id: 'e5', contact: 'DEPLOYMENT r. · de•••@example.invalid', city: 'Bangalore', status: 'pending', created_at: 1796000000, expires_at: 1798592000, sent_at: null, used_at: null, test_entry: true, wrong_address: true},
    ],
  };
}

function answer(path, state, body) {
  const g = {generated_at: now};
  if (path === '/api/session') return {email: 'owner@example.test', role: 'owner', sections: SECTIONS, csrf: 'synthetic', payment_mode: 'Test payments'};
  if (path.endsWith('/waitlist')) return {...g, invite_days: 30, can_send: false, link_problem: null, missing_settings: [], entries: state.entries, invites: state.invites};
  if (path === '/api/waitlist/invites/sent') {
    state.calls.push(['sent', body.invite_id]);
    for (const i of state.invites) if (i.invite_id === body.invite_id) { i.status = 'sent'; i.sent_at = now; }
    for (const e of state.entries) if (e.invite?.invite_id === body.invite_id) { e.invite.status = 'sent'; e.invite.sent_at = now; }
    return {ok: true};
  }
  if (path === '/api/waitlist/invites/cancel') {
    state.calls.push(['cancel', body.invite_id]);
    for (const i of state.invites) if (i.invite_id === body.invite_id) i.status = 'revoked';
    for (const e of state.entries) if (e.invite?.invite_id === body.invite_id) { e.invite = null; e.status = 'waiting'; }
    return {ok: true};
  }
  if (path === '/api/waitlist/invites') {
    state.calls.push(['create', body.entry_id]);
    return {invite_id: 'i9', entry_id: body.entry_id, code: 'ABCDE-FGHJK', link: 'https://app.example.org/invite/ABCDE-FGHJK', link_problem: null, expires_at: now + 30 * 86400, status: 'pending', replaced: 1};
  }
  return {...g, rows: [], has_more: false};
}

async function open(page, path = '/admin-preview?s=waitlist') {
  const state = fresh();
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.route(/\/admin-preview(\?.*)?$/, (r) => r.fulfill({contentType: 'text/html', body: readFileSync(new URL('templates/dashboard.html', base), 'utf8')}));
  await page.route(/\/static\//, (r) => {
    const name = new URL(r.request().url()).pathname.replace('/static/', '');
    const type = name.endsWith('.js') ? 'text/javascript' : name.endsWith('.css') ? 'text/css' : name.endsWith('.svg') ? 'image/svg+xml' : name.endsWith('.png') ? 'image/png' : 'font/ttf';
    return r.fulfill({contentType: type, body: readFileSync(new URL('static/' + name, base))});
  });
  await page.route(/\/api\//, (r) => {
    let body = {};
    try { body = r.request().postDataJSON() || {}; } catch { body = {}; }
    return r.fulfill({json: answer(new URL(r.request().url()).pathname, state, body)});
  });
  // dec3 (deliberately changed): the admin session is tab-scoped; this page is the tab that signed in.
  await page.addInitScript(() => { try { sessionStorage.setItem('dhashu-admin.tab', '1'); } catch { /* storage off */ } });
  await page.goto(path);
  await expect(page.locator('#workspace')).toBeVisible();
  await expect(page.locator('.wait-card').first()).toBeVisible();
  return {state, errors};
}
const card = (page, who) => page.locator('.wait-card').filter({hasText: who});

for (const width of [1280, 1024, 768]) {
  test.describe(`waitlist invites at ${width} px`, () => {
    test.use({viewport: {width, height: 900}});

    test('one card per person, invite state on the card, plain words, no run-on buttons', async ({page}, info) => {
      const {errors} = await open(page);
      await expect(card(page, 'Shekhar')).toHaveCount(1);                                     // merged across statuses
      await expect(card(page, 'Shekhar')).toContainText('2 registrations');
      await expect(card(page, 'Shekhar')).toContainText('Invited 2 Dec, 9:12 am · expires 1 Jan 2027 · not used yet');
      await expect(card(page, 'Shekhar').getByRole('button', {name: 'Create invite link'})).toHaveCount(0);
      for (const name of ['Mark as sent', 'New link (cancels the old one)', 'Cancel invite']) await expect(card(page, 'Shekhar').getByRole('button', {name})).toBeVisible();
      await expect(card(page, 'Asha R.')).toContainText('Joined the app on 1 Dec 2026');
      await expect(card(page, 'Asha R.').getByRole('button')).toHaveCount(0);                 // no invite buttons once joined
      await expect(card(page, 'Dhar').getByRole('button', {name: 'Create invite link'})).toBeVisible();
      await expect(card(page, 'Ravi')).toContainText('City not chosen yet');
      await expect(card(page, 'DEPLOYMENT')).toHaveCount(0);                                 // test entry hidden
      const table = page.locator('table.wait-invites');
      await expect(table).not.toContainText('DEPLOYMENT');
      for (const word of ['Not sent yet', 'Cancelled', 'Joined']) await expect(table).toContainText(word);
      await expect(table).not.toContainText(/\bpending\b|\brevoked\b|\bused\b/);
      const text = await page.locator('#report').innerText();
      expect(text).not.toMatch(/as sentMark|sentMark|undefined|NaN|null/);
      expect(text).not.toMatch(/\d{4}-\d{2}-\d{2}/);                                          // no ISO dates
      const row = table.locator('tbody tr').filter({hasText: 'Shekhar'});
      await expect(row.getByRole('button', {name: 'Mark sent'})).toBeVisible();
      await expect(row.getByRole('button', {name: 'Cancel'})).toBeVisible();
      await expect(table.locator('tbody tr').filter({hasText: 'Asha R.'}).getByRole('button')).toHaveCount(0);
      // Export CSV sits beside Refresh: one action row, no gap above the report.
      const refresh = await page.locator('#refresh').boundingBox(), exp = await page.getByRole('button', {name: 'Export CSV'}).boundingBox();
      expect(Math.abs(refresh.y - exp.y)).toBeLessThan(12);
      await expect(page.locator('#report > .export-line')).toHaveCount(0);
      await expect(page.locator('#pagination')).toBeHidden();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true);
      expect(errors).toEqual([]);
      await page.screenshot({path: info.outputPath(`waitlist-${width}.png`), fullPage: true});
    });

    test('row and card actions: mark sent, cancel with a confirm, new link with a confirm', async ({page}) => {
      const {state} = await open(page);
      await page.locator('table.wait-invites tbody tr').filter({hasText: 'Shekhar'}).getByRole('button', {name: 'Mark sent'}).click();
      await expect(card(page, 'Shekhar')).toContainText('sent, not used yet');
      await expect(page.locator('table.wait-invites tbody tr').filter({hasText: 'Shekhar'})).toContainText('Sent');
      const sh = card(page, 'Shekhar');
      await sh.getByRole('button', {name: 'New link (cancels the old one)'}).click();
      await expect(sh.locator('.wait-confirm')).toContainText('The old link stops working');
      await sh.locator('.wait-confirm').getByRole('button', {name: 'Cancel'}).click();       // nothing happens
      expect(state.calls.filter((c) => c[0] === 'create')).toEqual([]);
      await sh.getByRole('button', {name: 'New link (cancels the old one)'}).click();
      await sh.getByRole('button', {name: 'Make new link'}).click();
      await expect(page.locator('.invite-made')).toContainText('ABCDE-FGHJK');
      await card(page, 'Shekhar').getByRole('button', {name: 'Cancel invite'}).click();
      await card(page, 'Shekhar').locator('.wait-confirm').getByRole('button', {name: 'Cancel invite'}).click();
      await expect(card(page, 'Shekhar').getByRole('button', {name: 'Create invite link'})).toBeVisible();
      expect(state.calls).toEqual([['sent', 'i1'], ['create', 'e1'], ['cancel', 'i1']]);
    });

    test('summary chips filter and stay in the address; test entries on request', async ({page}) => {
      await open(page);
      const chip = (name) => page.locator(`.wait-chip[data-filter="${name}"]`);
      await expect(chip('waiting')).toContainText('1');
      await expect(chip('invited')).toContainText('1');
      await expect(chip('joined')).toContainText('1');
      await expect(chip('expired')).toContainText('1');
      await expect(chip('tests')).toContainText('1');
      await chip('joined').click();
      await expect(chip('joined')).toHaveAttribute('aria-pressed', 'true');
      await expect(page).toHaveURL(/[?&]wf=joined/);
      await expect(page.locator('.wait-card')).toHaveCount(1);
      await page.reload();
      await expect(page.locator('.wait-card')).toHaveCount(1);
      await expect(page.locator('.wait-card')).toContainText('Asha R.');
      await page.locator('.wait-chip[data-filter="tests"]').click();
      await expect(page).toHaveURL(/[?&]wf=tests/);
      await expect(card(page, 'DEPLOYMENT')).toContainText('Test entry');
      await expect(card(page, 'DEPLOYMENT')).toContainText('Link was created with a wrong address; create a new link.');
      await expect(card(page, 'DEPLOYMENT').getByRole('button', {name: 'Cancel invite'})).toBeVisible();
      await expect(page.locator('table.wait-invites')).toContainText('Test entry');
      await page.goBack();
      await expect(page).toHaveURL(/[?&]wf=joined/);
    });
  });
}
