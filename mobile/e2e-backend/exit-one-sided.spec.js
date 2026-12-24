// feat-exit: the one-sided exit with two members against the REAL local backend
// (tools/e2e_server.py --payments, port 5001: billing in TEST mode, fake PayU). The Delhi
// pair pays for and plans two dates, pays relationship entry, enters Relationship; then ONE
// member ends it. The partner cannot block it: after their 72-hour window the exit completes,
// the 14-day cool-off runs, and each returns to matching on their own. Synthetic data only.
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
    return text ? JSON.parse(text).data : null;
  }
  get(path, expected) { return this.call('GET', path, undefined, expected); }
  post(path, body = {}, expected) { return this.call('POST', path, body, expected); }
  put(path, body, expected) { return this.call('PUT', path, body, expected); }
  async sign(path, kind, acks) {
    for (const body of [{step: 'playbook'}, {step: 'sign', signed_name: this.id, acks: acks[kind]}, {step: 'face'}]) await this.post(path, body);
  }
  async pay(product, reference) {
    const order = await this.post('/payments/orders', {product, reference, idempotency_key: crypto.randomUUID().replaceAll('-', '')});
    const fields = await (await this.api.post('/__e2e/payu/pay', {data: {purchase_id: order.purchase_id}})).json();   // {fields: {...}}
    return this.post(`/payments/orders/${order.purchase_id}/verify`, fields);
  }
}

test('one-sided exit: the partner cannot block it; 72 hours, then the 14-day cool-off, then matching', async () => {
  const api = await playwrightRequest.newContext({baseURL: BACKEND});
  const constants = await (await api.get('/__e2e/constants')).json();
  const [owner, partner] = ['test_e_owner', 'test_e_partner'].map((id) => new Member(api, id));
  for (const m of [owner, partner]) await m.signIn();
  const tick = (w, d, h) => owner.post('/simulated-clock', {week: w, day: d, hour: h});
  await tick(1, 'Mon', 12);
  const matches = {};
  for (const m of [owner, partner]) matches[m.id] = (await m.post('/week/prepare')).matches[0].id;
  for (const m of [owner, partner]) await m.post(`/matches/${matches[m.id]}/actions`, {action: 'interest'});
  const lid = (await owner.get('/lock-ins/current')).lock_in.id;
  const base = `/lock-ins/${lid}`;

  for (const cycle of [1, 2]) {                                           // two paid dates
    await tick(cycle, 'Mon', 12);
    for (const m of [owner, partner]) {
      const options = (await m.get(base + '/calendar')).alignment.options;
      await m.put(base + '/alignment', Object.fromEntries(Object.entries(options).map(([k, v]) => [k, k === 'diet' ? v[0] : [v[0]]])));
      await m.pay('date_mechanics', lid);
    }
    for (const m of [owner, partner]) await m.put(base + '/availability', {slots: [{day: 'Sat', meal_slot: 'dinner'}]});
    const slot = {day: 'Sat', meal_slot: 'dinner', cycle};
    await owner.post(base + '/date-plan', slot);
    const {time_proposal: proposal} = await partner.get(base + '/calendar');
    expect(proposal).toMatchObject({mine: false, day: slot.day, meal_slot: slot.meal_slot});
    const plan = await partner.post(base + '/date-plan', {...slot, proposal_id: proposal.id});
    expect(plan.id).toBeTruthy();
    for (const m of [owner, partner]) await m.sign(`/date-plans/${plan.id}/agreement/steps`, constants.kinds.date, constants.acks);
    await tick(cycle, 'Sat', 21);
    for (const m of [partner, owner]) {
      await m.put(`/date-plans/${plan.id}/feedback/flags`, {green_flags: constants.green_flags, red_flags: [], share_feedback: true});
      await m.post(`/date-plans/${plan.id}/feedback/decision`, {decision: 'continue'});
    }
    await owner.post(`/date-plans/${plan.id}/feedback/decision`, {decision: 'continue'});
  }
  await owner.get(base + '/after-date');
  for (const m of [owner, partner]) {
    await m.post('/profile/vision/details', {request_id: 'entry', pillar: 'Kids', sub_selection: 'Adoption'});
    await m.put('/profile/chemistry/entries/intimacy_pace', {value: 'slow'});
  }
  await tick(3, 'Mon', 12);
  for (const m of [owner, partner]) {
    for (const key of constants.chemistry_keys) await m.put('/profile/chemistry/entries/' + key, {value: key === 'physical_boundary' ? 'namaste' : key === 'intimacy_pace' ? 'slow' : 'yes'});
  }
  await owner.post(base + '/gate/raise');
  await owner.post(base + '/gate/ask', {round: 1, question_keys: ['exclusivity_check']});
  for (const m of [owner, partner]) await m.post(base + '/gate/answer', {round: 1, question_key: 'exclusivity_check', value: 'exclusive'});
  await tick(3, 'Wed', 12);
  for (const m of [owner, partner]) { await m.post(base + '/gate/confirm', {round: 1}); await m.post(base + '/gate/exclusivity-ack', {round: 1, acknowledged: true}); }
  // Relationship entry: Rs 999 each; the agreement opens only when both have paid.
  await owner.pay('relationship_entry', lid);
  await owner.post(base + '/agreements/relationship_entry/steps', {step: 'playbook'}, 409);
  await partner.pay('relationship_entry', lid);
  for (const m of [owner, partner]) await m.sign(base + '/agreements/relationship_entry/steps', constants.kinds.relationship_entry, constants.acks);
  await owner.post(base + '/gate/enter-relationship', {round: 1});
  const cid = (await owner.get('/dashboard')).current_couple.id;
  const couple = `/couples/${cid}`;

  // The PARTNER ends it, with a private reason. The owner is told; nothing from the owner is needed.
  const started = await partner.post(couple + '/exits', {stage: 'relationship', reason: 'timing'});
  expect(started.started_by_me).toBe(true);
  const exitPath = `${couple}/exits/${started.id}`;
  const ownerView = await owner.get(exitPath);
  expect([ownerView.started_by_me, ownerView.input_open, ownerView.my_reason]).toEqual([false, true, null]);
  const ownerHome = await owner.get('/journey/status');
  expect(ownerHome.exit).toMatchObject({started_by_me: false, exit_id: started.id});

  // The owner does nothing. Test server only: move this exit's 72-hour window into the past
  // (what real time does); the next read completes it.
  const r = await api.post('/__e2e/exit/expire', {data: {exit_id: started.id}});
  expect(r.status(), await r.text()).toBe(200);
  const after = await owner.get(exitPath);
  expect(after.status).toBe('cooloff');
  expect(after.cooloff_ends).toBeTruthy();
  for (const m of [owner, partner]) expect((await m.get('/me')).journey_state).toBe('cooloff');

  // Cool-off: 14 days, then each returns to matching on their own.
  await owner.post(exitPath + '/reentry', {}, 409);
  await tick(6, 'Mon', 12);
  await owner.post(exitPath + '/reentry');
  expect((await owner.get('/me')).journey_state).toBe('dating');
  expect((await partner.get('/me')).journey_state).toBe('cooloff');
});
