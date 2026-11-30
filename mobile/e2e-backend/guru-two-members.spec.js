// guru-batch: Guru with two members against the REAL local backend (tools/e2e_server.py;
// Guru on, AI off, encryption key generated per run). Private vs shared: a partner never
// reads the other's private chat, saved notes, checklist ticks or reply ratings; only text
// submitted in Talk together crosses over. Uses the Chennai pair (no other spec does).
import {test, expect, request as playwrightRequest} from '@playwright/test';

const BACKEND = 'http://127.0.0.1:5000';

class Member {
  constructor(api, id) { this.api = api; this.id = id; this.headers = {}; }
  async signIn() {
    const r = await this.api.post('/api/v1/dev/login-as', {data: {user_id: this.id}});
    expect(r.status(), await r.text()).toBe(200);
    this.headers = {Authorization: 'Bearer ' + (await r.json()).data.access_token};
  }
  async call(method, path, body, expected = 200) {
    const r = await this.api.fetch('/api/v1' + path, {method, headers: this.headers, data: body});
    const text = await r.text();
    expect(r.status(), `${method} ${path}: ${text.slice(0, 300)}`).toBe(expected);
    return {data: text ? JSON.parse(text).data : null, raw: text};
  }
  async get(path, expected) { return (await this.call('GET', path, undefined, expected)).data; }
  async post(path, body = {}, expected) { return (await this.call('POST', path, body, expected)).data; }
  async put(path, body, expected) { return (await this.call('PUT', path, body, expected)).data; }
}

test('two members: private Guru stays private; Talk together shares only what is submitted', async ({page}) => {
  const api = await playwrightRequest.newContext({baseURL: BACKEND});
  const [owner, partner] = ['test_g_owner', 'test_g_partner'].map((id) => new Member(api, id));
  for (const m of [owner, partner]) await m.signIn();
  await owner.post('/simulated-clock', {week: 1, day: 'Mon', hour: 12});
  const matches = {};
  for (const m of [owner, partner]) matches[m.id] = (await m.post('/week/prepare')).matches[0].id;
  for (const m of [owner, partner]) await m.post(`/matches/${matches[m.id]}/actions`, {action: 'interest'});

  // Private chat, notes, checklist and a rating for the owner.
  let state = await owner.get('/guru/state');
  expect(state.enabled).toBe(true);
  expect(state.ai_available).toBe(false);                                       // guided replies here
  const topic = state.topics[0].id;
  state = await owner.post('/guru/private', {action: 'message', topic, text: 'PRIVATE-OWNER-WORDS', request_id: 'g1'});
  const reply = state.history.find((m) => m.role === 'guru');
  expect(reply.mode).toBe('guided');
  await owner.post('/guru/private', {action: 'memory_setting', enabled: true});
  await owner.post('/guru/private', {action: 'save_memory', text: 'PRIVATE-OWNER-NOTE'});
  const checklist = await owner.put('/guru/checklist', {ticks: {arrive: true}});
  expect(checklist.items.find((i) => i.key === 'arrive').done).toBe(true);
  await owner.post('/guru/feedback', {message_at: reply.at, rating: 'up'});

  // The partner sees none of it — not in their state, checklist or anywhere in the raw answers.
  const partnerRaw = (await partner.call('GET', '/guru/state')).raw + (await partner.call('GET', '/guru/checklist')).raw;
  for (const secret of ['PRIVATE-OWNER-WORDS', 'PRIVATE-OWNER-NOTE']) expect(partnerRaw).not.toContain(secret);
  const partnerState = await partner.get('/guru/state');
  expect(partnerState.history).toEqual([]);
  expect(partnerState.feedback).toEqual({});
  expect((await partner.get('/guru/checklist')).items.every((i) => !i.done)).toBe(true);
  await partner.call('POST', '/guru/feedback', {message_at: reply.at, rating: 'down'}, 404);   // cannot rate the owner's reply

  // Talk together: invite, accept, share — only the submitted perspective crosses over.
  const sharedTopic = state.shared_topics?.[0]?.id || (await owner.get('/guru/state')).shared_topics[0].id;
  let d = (await owner.post('/guru/discussions', {topic: sharedTopic})).discussions[0];
  d = (await partner.post(`/guru/discussions/${d.id}`, {action: 'accept', revision: d.revision})).discussions[0];
  d = (await owner.post(`/guru/discussions/${d.id}`, {action: 'perspective', revision: d.revision, text: 'SHARED-ON-PURPOSE'})).discussions[0];
  const seen = (await partner.get('/guru/state')).discussions[0];
  expect(seen.partner_perspective).toBe('SHARED-ON-PURPOSE');
  expect(JSON.stringify(seen)).not.toContain('PRIVATE-OWNER');

  // Delete all: the owner's private data goes; the partner's shared conversation stays.
  const cleared = await owner.post('/guru/private', {action: 'delete_private'});
  expect(cleared.history).toEqual([]); expect(cleared.memories).toEqual([]); expect(cleared.feedback).toEqual({});
  expect((await owner.get('/guru/checklist')).items.every((i) => !i.done)).toBe(true);
  expect((await partner.get('/guru/state')).discussions).toHaveLength(1);

  // The app: the redesigned Guru opens for the owner, with the private chat empty after deletion.
  await page.request.post('/login/test_g_owner');
  await page.goto('/');
  await page.locator('.p-tabbar').getByRole('button', {name: /Guru/}).click();
  await expect(page.locator('.guru-head')).toBeVisible();
  await expect(page.locator('.guru-stage-pill')).toContainText('Dating');
  await expect(page.getByText('Ask anything. Only you can see this conversation.')).toBeVisible();
  await expect(page.getByRole('heading', {name: 'Talk together'})).toBeVisible();
});
