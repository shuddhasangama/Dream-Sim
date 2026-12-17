// The local backend deliberately has the previous Guru flags on.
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

test('two members can use guidance but cannot start chat or share text', async ({page}) => {
  const api = await playwrightRequest.newContext({baseURL: BACKEND});
  const [owner, partner] = ['test_g_owner', 'test_g_partner'].map((id) => new Member(api, id));
  for (const m of [owner, partner]) await m.signIn();
  await owner.post('/simulated-clock', {week: 1, day: 'Mon', hour: 12});
  const matches = {};
  for (const m of [owner, partner]) matches[m.id] = (await m.post('/week/prepare')).matches[0].id;
  for (const m of [owner, partner]) await m.post(`/matches/${matches[m.id]}/actions`, {action: 'interest'});

  for (const m of [owner, partner]) {
    expect((await m.get('/guru/state')).enabled).toBe(false);
    expect((await m.get('/guidance')).date_context.shared_activities).toBeInstanceOf(Array);
    await m.post('/guru/private', {action:'message', text:'private', topic:'planning', request_id:'1'}, 409);
    await m.post('/guru/discussions', {topic:'planning'}, 409);
    expect((await m.get('/payments/guru')).required).toBe(false);
  }
  await api.dispose();
});
