// payments-verify: payments against the REAL local backend in billing TEST mode with NO bypass
// (tools/e2e_server.py --payments, port 5001). PayU is a fake inside that process and
// /__e2e/payu/pay plays the part of PayU's hosted page; the browser never reaches PayU
// (test.payu.in is blocked in this spec). Synthetic members only.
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
  async get(path, expected) { return (await this.call('GET', path, undefined, expected))?.data; }
  async post(path, body = {}, expected) { return (await this.call('POST', path, body, expected))?.data; }
  async put(path, body, expected) { return this.call('PUT', path, body, expected); }
  // Order -> the hosted checkout's success answer -> the server's signature + payment checks.
  async pay(product, reference) {
    const order = await this.post('/payments/orders', {product, idempotency_key: crypto.randomUUID().replaceAll('-', ''), ...(reference ? {reference} : {})});
    expect(order.state).toBe('checkout');
    expect(order.test_payment).toBe(true);
    const fields = await (await this.api.post('/__e2e/payu/pay', {data: {purchase_id: order.purchase_id}})).json();   // {fields: {...}}
    return this.post(`/payments/orders/${order.purchase_id}/verify`, fields);
  }
}

test('two members paying for a date: one pays -> waiting; both pay -> planning opens', async ({page}) => {
  const api = await playwrightRequest.newContext({baseURL: BACKEND});
  const [owner, partner] = ['test_owner', 'test_partner'].map((id) => new Member(api, id));
  for (const m of [owner, partner]) await m.signIn();
  await owner.post('/simulated-clock', {week: 1, day: 'Mon', hour: 12});
  const matches = {};
  for (const m of [owner, partner]) matches[m.id] = (await m.post('/week/prepare')).matches[0].id;
  for (const m of [owner, partner]) await m.post(`/matches/${matches[m.id]}/actions`, {action: 'interest'});
  const lock = (await owner.get('/lock-ins/current')).lock_in;
  const base = `/lock-ins/${lock.id}`;
  for (const m of [owner, partner]) {
    const options = (await m.get(base + '/calendar')).alignment.options;
    await m.put(base + '/alignment', Object.fromEntries(Object.entries(options).map(([k, v]) => [k, k === 'diet' ? v[0] : [v[0]]])));
  }

  // Before anyone pays: the real price with the Test label; choosing times is closed.
  const offer = (await owner.get(base + '/calendar')).payment.offer;
  expect([offer.state, offer.amount, offer.test_payment, offer.both_pay]).toEqual(['not_paid', 99900, true, true]);
  await owner.put(base + '/availability', {slots: [{day: 'Sat', meal_slot: 'dinner'}]}, 403);

  // The hosted checkout page shows the price and the Test label (PayU itself is blocked here).
  await page.route('https://test.payu.in/**', (route) => route.abort());
  // Stop native form navigation so the checkout remains visible after automatic submit.
  await page.addInitScript(() => { document.addEventListener('submit', event => { event.preventDefault(); window.payuTarget = event.target.action; }, true); });
  const order = await owner.post('/payments/orders', {product: 'date_mechanics', reference: lock.id, idempotency_key: crypto.randomUUID().replaceAll('-', '')});
  await page.goto(BACKEND + order.checkout_path);
  await expect(page.getByText('Test payment · no real money moves')).toBeVisible();
  await expect(page.locator('.pay-amount')).toContainText('₹999');
  await expect(page.getByRole('link', {name: 'Refund & cancellation policy'})).toBeVisible();

  await expect.poll(() => page.evaluate(() => window.payuTarget)).toBe('https://test.payu.in/_payment');
  // One member pays -> "Waiting for your match"; their availability is still closed.
  expect((await owner.pay('date_mechanics', lock.id)).state).toBe('waiting_for_match');
  const blocked = await owner.put(base + '/availability', {slots: [{day: 'Sat', meal_slot: 'dinner'}]}, 409);
  expect(blocked.error.code).toBe('partner_payment_pending');
  expect((await partner.get(`/payments/offer/date_mechanics?reference=${lock.id}`)).partner_paid).toBe(true);
  // A double tap after paying never creates a second order or charge.
  expect((await owner.post('/payments/orders', {product: 'date_mechanics', reference: lock.id, idempotency_key: crypto.randomUUID().replaceAll('-', '')})).state).toBe('waiting_for_match');

  // Both pay -> planning opens for both, and a time can be confirmed.
  expect((await partner.pay('date_mechanics', lock.id)).state).toBe('paid');
  for (const m of [owner, partner]) await m.put(base + '/availability', {slots: [{day: 'Sat', meal_slot: 'dinner'}]});
  const slot = {day: 'Sat', meal_slot: 'dinner', cycle: 1};
  await owner.post(base + '/date-plan', slot);
  const {time_proposal: proposal} = await partner.get(base + '/calendar');
  expect(proposal).toMatchObject({mine: false, day: slot.day, meal_slot: slot.meal_slot});
  const plan = await partner.post(base + '/date-plan', {...slot, proposal_id: proposal.id});
  expect(plan.id).toBeTruthy();
  const history = await owner.get('/payments/history');
  expect(history.payments[0]).toMatchObject({product: 'date_mechanics', status: 'paid', test_payment: true, amount: 99900});
});

test('Guru stays free even with a working payment provider', async () => {
  const api = await playwrightRequest.newContext({baseURL: BACKEND});
  const member = new Member(api, 'test_g_owner');
  await member.signIn();
  const access = await member.get('/payments/guru');
  expect([access.required, access.state, access.locked]).toEqual([false, 'open', false]);
  expect(access.offer).toBeUndefined();
  const refused = await member.call('POST', '/payments/orders',
    {product:'guru',idempotency_key:crypto.randomUUID()}, 503);
  expect(refused.error.code).toBe('checkout_paused');
  await api.dispose();
});

test('verification: DigiLocker stays closed until the verification payment is captured', async () => {
  const api = await playwrightRequest.newContext({baseURL: BACKEND});
  const member = new Member(api, 'test_stranger');
  await member.signIn();
  let view = await member.get('/verification/payment');
  expect([view.required, view.can_begin, view.flow, view.amount]).toEqual([true, false, 'checkout', 199900]);
  const refused = await member.call('POST', '/verification/digilocker/sessions', {request_id: crypto.randomUUID(), consent: true, consent_version: 'digilocker-screening-v3'}, 402);
  expect(refused.error.code).toBe('verification_payment_required');
  expect((await member.pay('verification')).state).toBe('paid');
  view = await member.get('/verification/payment');
  expect(view.can_begin).toBe(true);
  // Paid: the payment gate no longer refuses (DigiLocker itself is not configured on this test server).
  const next = await member.call('POST', '/verification/digilocker/sessions', {request_id: crypto.randomUUID(), consent: true, consent_version: 'digilocker-screening-v3'}, 503);
  expect(next.error.code).toBe('digilocker_unavailable');
  const receipt = await member.get(`/payments/receipts/${(await member.get('/payments/history')).payments[0].id}`);
  expect(receipt).toMatchObject({test_payment: true, tax_invoice: false, amount: 199900});
});
