// signup-pay (production bug, 1 Dec): a NEW member still in sign-up pays for verification against
// the REAL local backend in billing TEST mode with NO bypass (tools/e2e_server.py --payments, port
// 5001; PayU is a fake inside that process and /__e2e/payu/pay plays its hosted page).
// - DigiLocker is refused until the payment is captured, and passes the payment gate after it;
// - the member stays in sign-up throughout (journey onboarding, never admitted by paying);
// - the Verification summary shows the payment as it changes.
// The screens (Pay inside sign-up, the return to step 4) are covered by the preview spec
// e2e/signup-verification-pay.spec.js: this harness server refuses Verification's own reads
// without the app's secure sign-in (app_session_required), a rule that predates this change.
import {test, expect, request as playwrightRequest} from '@playwright/test';

const BACKEND = 'http://127.0.0.1:5001';
const DIGILOCKER = {consent: true, consent_version: 'digilocker-screening-v3'};

class Member {
  constructor(api, id, token) { this.api = api; this.id = id; this.headers = {Authorization: 'Bearer ' + token}; }
  async call(method, path, body, expected = 200) {
    const r = await this.api.fetch('/api/v1' + path, {method, headers: this.headers, data: body});
    const text = await r.text();
    expect(r.status(), `${method} ${path}: ${text.slice(0, 300)}`).toBe(expected);
    return text ? JSON.parse(text) : null;
  }
  async get(path, expected) { return (await this.call('GET', path, undefined, expected))?.data; }
  async post(path, body = {}, expected) { return (await this.call('POST', path, body, expected)); }
}

test('a new member in sign-up pays verification; DigiLocker opens only after capture; still in sign-up', async () => {
  const api = await playwrightRequest.newContext({baseURL: BACKEND});
  const fresh = await (await api.post('/__e2e/signup?stats=1')).json();
  const me = new Member(api, fresh.user_id, fresh.access_token);
  const inSignup = async () => {
    const journey = await me.get('/journey/status');
    expect(journey.user.journey_state).toBe('onboarding');
    expect(journey.user.bgv_status).not.toBe('verified');
  };
  await inSignup();

  const incomplete = await me.post('/verification/digilocker/sessions', {request_id: crypto.randomUUID(), ...DIGILOCKER}, 409);
  expect(incomplete.error.code).toBe('signup_incomplete');
  await me.call('PUT', '/profile/vision/template', {schema_version: 2, template: 'custom',
    pillars: {Intimacy: ['Physical'], 'Travel together': []}});
  const chem = await me.get('/profile/chemistry');
  const activities = Object.fromEntries(chem.activity_options.slice(0, chem.min_activities).map(a => [a, 'good']));
  await me.call('PUT', '/profile/chemistry/activities', {activities});

  // Before paying: the real price, Test label, refund link; DigiLocker refused.
  const before = await me.get('/verification/payment');
  expect([before.required, before.can_begin, before.state, before.amount, before.test_payment]).toEqual([true, false, 'not_paid', 199900, true]);
  expect(before.links.refund_policy).toBe('/refund-policy');
  const refused = await me.post('/verification/digilocker/sessions', {request_id: crypto.randomUUID(), ...DIGILOCKER}, 402);
  expect(refused.error.code).toBe('verification_payment_required');
  const offer = await me.get('/payments/offer/verification');
  expect([offer.state, offer.amount, offer.test_payment]).toEqual(['not_paid', 199900, true]);

  // Pay: order -> the hosted checkout's success answer -> the server checks signature and capture.
  const order = (await me.post('/payments/orders', {product: 'verification', idempotency_key: crypto.randomUUID().replaceAll('-', '')})).data;
  expect(order.state).toBe('checkout');
  expect(order.checkout_path).toMatch(/^\/pay\/checkout\//);
  await inSignup();                                                    // mid-payment: still sign-up
  const fields = await (await api.post('/__e2e/payu/pay', {data: {purchase_id: order.purchase_id}})).json();   // {fields: {...}}
  const paid = (await me.post(`/payments/orders/${order.purchase_id}/verify`, fields)).data;
  expect(paid.state).toBe('paid');

  // After capture: the payment is Done and DigiLocker passes the payment gate (this local server
  // has no Signzy, so it then stops at "not open yet", never at the payment again).
  const after = await me.get('/verification/payment');
  expect([after.can_begin, after.state]).toEqual([true, 'paid']);
  const next = await api.fetch('/api/v1/verification/digilocker/sessions', {method: 'POST', headers: me.headers, data: {request_id: crypto.randomUUID(), ...DIGILOCKER}});
  const nextBody = JSON.parse((await next.text()) || '{}');
  expect(next.status()).not.toBe(402);
  expect(nextBody?.error?.code || 'ok').not.toBe('verification_payment_required');
  await inSignup();                                                    // paying never admits the member

  // A second tap never charges twice; the receipt is in history.
  const again = (await me.post('/payments/orders', {product: 'verification', idempotency_key: crypto.randomUUID().replaceAll('-', '')})).data;
  expect(again.state).toBe('already_paid');
  const history = await me.get('/payments/history');
  expect(history.payments[0]).toMatchObject({product: 'verification', status: 'paid', test_payment: true, amount: 199900});
});
