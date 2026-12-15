// payments-verify Part A: the app side of every paid step. The server owns the price, the
// order and the result; this module only asks, opens the hosted checkout in the in-app
// browser, and reads back the server-confirmed state. Nothing here unlocks anything.
import {expectExternal} from './appLock.js';   // quick-fixes item 14: hand-offs that must not re-lock
import {dateTime} from './dates.js';  // bgv-results: one date format everywhere (en-IN, IST)
import {Browser} from '@capacitor/browser';

export const PRODUCTS = ['verification', 'date_mechanics', 'relationship_entry', 'engagement_marriage', 'guru', 'late_cancellation'];
export const PENDING_POLL_MS = 4000;
export const PENDING_POLL_LIMIT = 30;          // 2 minutes, then "Check again" (never a stuck spinner)

export function money(minor, currency = 'INR') {
  const rupees = Math.round(Number(minor || 0)) / 100;
  const text = rupees.toLocaleString('en-IN', {minimumFractionDigits: rupees % 1 ? 2 : 0, maximumFractionDigits: 2});
  return (currency === 'INR' ? '₹' : currency + ' ') + text;
}

export function offerPath(product, reference) {
  if (!PRODUCTS.includes(product)) throw new Error('Unknown product.');
  return `/api/v1/payments/offer/${product}` + (reference ? `?reference=${encodeURIComponent(reference)}` : '');
}

export function newKey(random = globalThis.crypto) {
  return random?.randomUUID ? random.randomUUID().replaceAll('-', '') : String(Date.now()) + Math.random().toString(36).slice(2, 12);
}

// The hosted checkout must be OUR server and https (or the same origin in preview).
export function checkoutUrl(apiOrigin, path, here = globalThis.location?.origin) {
  if (typeof path !== 'string' || !/^\/pay\/checkout\/[A-Za-z0-9._-]{20,200}$/.test(path)) throw new Error('Invalid checkout link.');
  const base = apiOrigin || here;
  const url = new URL(path, base);
  if (url.origin !== new URL(base).origin) throw new Error('Invalid checkout link.');
  if (url.protocol !== 'https:' && !['localhost', '127.0.0.1'].includes(url.hostname)) throw new Error('Invalid checkout link.');
  return url.href;
}

// What each server state means to the member: one title, one sentence, one action.
export const STATES = {
  not_paid: {title: null, body: null, action: 'pay'},
  checkout: {title: 'Paying…', body: 'Finish the payment in the secure window. Come back here when you are done.', action: 'check'},
  pending: {title: 'Confirming your payment', body: 'This usually takes a few seconds. We will update this screen on its own.', action: 'check'},
  paid: {title: 'Paid', body: 'Thank you. Your payment is confirmed.', action: 'continue'},
  already_paid: {title: 'Already paid', body: 'You have already paid for this. Nothing more to pay.', action: 'continue'},
  waiting_for_match: {title: 'Waiting for your match', body: 'You have paid your share. This opens as soon as your match pays theirs. We have let them know.', action: 'continue'},
  failed: {title: 'Payment did not go through', body: 'You have not paid. If your bank shows a deduction, it is returned automatically. Try again, or use another payment method.', action: 'pay'},
  cancelled: {title: 'Payment cancelled', body: 'No problem. Nothing was charged. You can try again whenever you are ready.', action: 'pay'},
  // Back in the app, but the result could not be read (no network). Never called cancelled: money may have moved.
  unknown: {title: 'We could not check your payment', body: 'Check your connection, then tap Check again. Please do not pay a second time until this is confirmed.', action: 'check'},
  unavailable: {title: 'Payments are not open yet', body: 'You cannot pay for this yet. We will show it here as soon as it opens.', action: 'back'},
  not_required: {title: 'Nothing to pay', body: 'Payments are switched off in this test, so this step is open.', action: 'continue'},
  timeout: {title: 'Still confirming', body: 'Your payment is taking longer than usual. If you were charged, it will show here within a few minutes.', action: 'check'},
};

export function view(data, {polls = 0} = {}) {
  const state = data?.state === 'pending' && polls >= PENDING_POLL_LIMIT ? 'timeout' : data?.state || 'not_paid';
  return {state, ...(STATES[state] || STATES.not_paid)};
}

export const settled = (state) => ['paid', 'already_paid', 'waiting_for_match', 'not_required'].includes(state);

// Create (or reuse) the order and open the hosted checkout. Resolves with the server's answer.
export async function start({session, product, reference, key, apiOrigin, browser = Browser}) {
  const body = {product, idempotency_key: key};
  if (reference) body.reference = reference;
  const result = await session.post('/api/v1/payments/orders', body);
  if (result?.state === 'checkout' && result.checkout_path) {
    expectExternal(result.provider === 'payu' ? 'payu' : 'razorpay');   // the backend chooses the gateway; the app follows
    await browser.open({url: checkoutUrl(apiOrigin, result.checkout_path), presentationStyle: 'popover', toolbarColor: '#FCFBF9'});
  }
  return result;
}

export async function refresh(session, purchaseId) {
  return session.post(`/api/v1/payments/orders/${encodeURIComponent(purchaseId)}/refresh`, {});
}

export function receiptText(r) {
  return [`DhaShu payment receipt ${r.receipt_number}`, `${r.label}: ${money(r.amount, r.currency)}${r.test_payment ? ' (Test payment)' : ''}`,
    `Paid: ${dateTime(r.paid_at)}`, `Status: ${r.status_label}`, `Payment reference: ${r.payment_reference || '—'}`,
    'Payment receipt. Not a tax invoice.'].join('\n');
}
