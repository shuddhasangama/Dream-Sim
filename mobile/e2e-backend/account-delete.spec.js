// adithya-merge (A-to-Z): the last step of the journey, account deletion, against the REAL local
// backend (tools/e2e_server.py). One synthetic member confirms with a local-only password (no SMS is
// ever sent): deletion is scheduled with its grace period, the member disappears from another
// member's REACH at once, a wrong password is refused, and cancelling restores everything.
import {test, expect, request as playwrightRequest} from '@playwright/test';

const BACKEND = 'http://127.0.0.1:5001';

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
    return text ? JSON.parse(text) : null;
  }
}

const reachView = async (m) => JSON.stringify((await m.call('GET', '/reach')).data);

test('delete account: scheduled with grace, hidden from others at once, wrong password refused, cancel restores', async () => {
  const api = await playwrightRequest.newContext({baseURL: BACKEND});
  const {delete_check: check} = await (await api.get('/__e2e/constants')).json();
  const leaving = new Member(api, check.member);
  const other = new Member(api, 'test_delete_partner');
  for (const m of [leaving, other]) await m.signIn();

  const reachBefore = await reachView(other);
  const before = await leaving.call('GET', '/account/deletion');
  expect(before.data.scheduled).toBe(false);
  const refused = await leaving.call('POST', '/account/deletion', {password: 'not the password'}, 400);
  expect(refused.error.code).toBe('invalid_credentials');
  expect((await leaving.call('GET', '/account/deletion')).data.scheduled).toBe(false);

  const scheduled = await leaving.call('POST', '/account/deletion', {password: check.password});
  expect(scheduled.data.scheduled).toBe(true);
  expect(scheduled.data.due_at).toBeGreaterThan(Date.now() / 1000);
  expect(scheduled.data.grace_days).toBeGreaterThan(0);
  expect(await reachView(other)).not.toBe(reachBefore);   // counted out of the other member's REACH at once (cache cleared)

  // Asking for deletion signs the member out everywhere; to change their mind they sign in again.
  expect((await leaving.call('GET', '/account/deletion', undefined, 401)).error.code).toBe('authentication_required');
  await leaving.signIn();
  expect((await leaving.call('GET', '/account/deletion')).data.scheduled).toBe(true);
  const cancelled = await leaving.call('POST', '/account/deletion/cancel', {});
  expect(cancelled.data.scheduled).toBe(false);
  expect((await leaving.call('GET', '/account/deletion')).data.scheduled).toBe(false);
  expect(await reachView(other)).toBe(reachBefore);       // back in REACH after cancelling
});
