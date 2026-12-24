// e2e-flow: entry to exit against the REAL local backend (tools/e2e_server.py; temporary
// SQLite, synthetic members, local harness, simulated clock; never a deployed server).
//
//   1. A brand-new account (harness sign-up) reaches the app's own server features:
//      notification choices, "Report a problem", the public app config (version check).
//      The sign-up Stats need a real phone + OTP session, which this server does not have
//      (see ramya-journey.spec.js), so the match onwards uses a seeded, verified pair.
//   2. Two members (the Delhi pair, used by no other spec): match -> lock-in -> date
//      preferences -> alignment and availability -> date plan signed by both -> the date ->
//      debrief -> one member ends the pairing -> both are back in discovery (REACH).
//   3. In the browser (same-origin proxy session): Settings, a saved notification choice,
//      a problem report, and a sign-out that really ends the session.
import {test, expect, request as playwrightRequest} from '@playwright/test';

const BACKEND = 'http://127.0.0.1:5000';

class Member {
  constructor(api, id, token) { this.api = api; this.id = id; this.headers = token ? {Authorization: 'Bearer ' + token} : {}; }
  async signIn() {
    const r = await this.api.post('/api/v1/dev/login-as', {data: {user_id: this.id}});
    expect(r.status(), await r.text()).toBe(200);
    this.headers = {Authorization: 'Bearer ' + (await r.json()).data.access_token};
  }
  async call(method, path, body, expected = 200) {
    const r = await this.api.fetch('/api/v1' + path, {method, headers: this.headers, data: body});
    const text = await r.text();
    expect(r.status(), `${method} ${path}: ${text.slice(0, 300)}`).toBe(expected);
    return text ? JSON.parse(text) : null;
  }
  async get(path, expected) { return (await this.call('GET', path, undefined, expected))?.data; }
  async post(path, body = {}, expected) { return (await this.call('POST', path, body, expected))?.data; }
  async put(path, body, expected) { return (await this.call('PUT', path, body, expected))?.data; }
  async sign(path, kind, acks) {
    for (const body of [{step: 'playbook'}, {step: 'sign', signed_name: this.id, acks: acks[kind]}, {step: 'face'}]) await this.post(path, body);
  }
}
const eligible = (journey, key) => !!journey.surfaces.find((s) => s.key === key)?.eligible;

test('a new account reaches settings, problem reports and the public app config', async () => {
  const api = await playwrightRequest.newContext({baseURL: BACKEND});
  const fresh = await (await api.post('/__e2e/signup')).json();
  const me = new Member(api, fresh.user_id, fresh.access_token);
  const prefs = await me.get('/settings/notifications');
  expect(prefs.preferences).toEqual({matches: true, dates: true, partner: true, verification: true, guru_billing: true, news: true});
  expect(prefs.push_enabled).toBe(false);                                     // off until Firebase
  const saved = await me.put('/settings/notifications', {preferences: {news: false}});
  expect(saved.preferences.news).toBe(false);
  const bad = await me.call('POST', '/support/reports', {category: 'bug', message: 'short'}, 400);
  expect(bad.error.code).toBe('validation_error');                            // a catalogue code
  expect(await me.post('/support/reports', {category: 'bug', message: 'The Week tab did not load for me.', app_version: '1.0.0'})).toMatchObject({received: true});
  const config = await (await api.get('/api/v1/catalog/app-config')).json();
  expect(config.data.min_version).toBeNull();                                  // update screen off when unset
  expect(config.data.support_email).toBe('hello@dhashu.com');
});

test('two members: match -> lock-in -> date planned and held -> debrief -> pairing ended -> back in discovery', async () => {
  const api = await playwrightRequest.newContext({baseURL: BACKEND});
  const constants = await (await api.get('/__e2e/constants')).json();
  const [owner, partner] = ['test_e_owner', 'test_e_partner'].map((id) => new Member(api, id));
  for (const m of [owner, partner]) await m.signIn();
  const tick = (w, d, h) => owner.post('/simulated-clock', {week: w, day: d, hour: h});
  await tick(1, 'Mon', 12);

  // Matched: each sees exactly the other this week; both say yes -> locked in.
  const matches = {};
  for (const m of [owner, partner]) {
    const week = await m.post('/week/prepare');
    expect(week.matches.length).toBe(1);
    matches[m.id] = week.matches[0].id;
  }
  for (const m of [owner, partner]) await m.post(`/matches/${matches[m.id]}/actions`, {action: 'interest'});
  const lock = (await owner.get('/lock-ins/current')).lock_in;
  expect(lock.id).toBeTruthy();
  expect(eligible(await owner.get('/journey/status'), 'reach')).toBe(false);  // REACH pauses at lock-in (rule)
  const base = `/lock-ins/${lock.id}`;

  // Date: preferences, alignment, shared slot, plan signed by both, the date itself.
  for (const m of [owner, partner]) {
    expect((await m.get('/profile/date-preferences')).missing || []).toEqual([]);
    const options = (await m.get(base + '/calendar')).alignment.options;
    await m.put(base + '/alignment', Object.fromEntries(Object.entries(options).map(([k, v]) => [k, k === 'diet' ? v[0] : [v[0]]])));
    await m.put(base + '/availability', {slots: [{day: 'Sat', meal_slot: 'dinner'}]});
  }
  const slot = {day: 'Sat', meal_slot: 'dinner', cycle: 1};
  await owner.post(base + '/date-plan', slot);
  const {time_proposal: proposal} = await partner.get(base + '/calendar');
  expect(proposal).toMatchObject({mine: false, day: slot.day, meal_slot: slot.meal_slot});
  const plan = await partner.post(base + '/date-plan', {...slot, proposal_id: proposal.id});
  expect(plan.id).toBeTruthy();
  const path = `/date-plans/${plan.id}`;
  for (const m of [owner, partner]) await m.sign(path + '/agreement/steps', constants.kinds.date, constants.acks);
  await tick(1, 'Sat', 21);

  expect((await owner.get('/guidance')).date_context.phase).toBe('debrief');
  const journey = await owner.get('/journey/status');
  const debrief = journey.surfaces.find(s=>s.key==='debrief');
  expect(debrief.eligible).toBe(true);
  expect(debrief.request.path).toContain('/debrief');
  // Debrief: both give feedback; one member decides not to continue -> the pairing ends.
  for (const m of [partner, owner]) await m.put(path + '/feedback/flags', {green_flags: constants.green_flags, red_flags: [], share_feedback: true});
  await partner.post(path + '/feedback/decision', {decision: 'continue'});
  await owner.post(path + '/feedback/decision', {decision: 'pass'});
  const after = await owner.get('/lock-ins/current');
  expect(after.lock_in?.status === 'active').toBe(false);                    // no active lock-in any more
  // Exit of a date-stage pairing: both are back in discovery (REACH) without a manual reset.
  for (const m of [owner, partner]) {
    await tick(2, 'Mon', 12);
    expect(eligible(await m.get('/journey/status'), 'reach')).toBe(true);
  }
});

test('in the app: Settings, a saved notification choice, a problem report, sign out', async ({page}) => {
  await page.request.post('/login/test_stranger');
  await page.goto('/');
  await expect(page.locator('.p-tabbar')).toBeVisible();
  await page.locator('#profile-settings').click();
  await page.getByRole('button', {name: 'All settings'}).click();
  await expect(page.getByRole('heading', {name: 'Settings', level: 1})).toBeVisible();
  const news = page.locator('#settings-notifications input[name=notify_news]');
  await news.check();
  await page.getByRole('button', {name: 'Save notification choices'}).click();
  await expect(page.locator('#settings-notifications [role=status]')).toHaveText('Saved.');   // read back from the server
  await page.getByRole('button', {name: /Report a problem/}).click();
  await page.getByLabel(/What happened/).fill('Testing the report form against the local server.');
  await page.getByRole('button', {name: 'Send report'}).click();
  await expect(page.getByRole('heading', {name: 'Thank you'})).toBeVisible();
  await page.getByRole('button', {name: 'Back to Settings'}).click();
  await page.locator('#settings-signout').click();
  await page.getByRole('alertdialog').getByRole('button', {name: 'Sign out'}).click();
  await expect(page.locator('#notice')).toContainText('signed out');
  // The session is really gone: the member API now refuses this browser.
  const status = await page.evaluate(async () => (await fetch('/api/v1/journey/status')).status);
  expect(status).toBe(401);
});
