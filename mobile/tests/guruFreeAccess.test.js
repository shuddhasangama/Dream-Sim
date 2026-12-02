// guru-admin (owner, 2 Dec): free Guru access given in admin, and Guru free for everyone.
// Settings › Payments and the Guru screen show the gift (never Renew / Cancel or a subscribe offer);
// when it ends the normal subscribe offer comes back.
import test from 'node:test';
import assert from 'node:assert/strict';
import {guruLine} from '../src/screens/payments.js';
import {render} from '../src/screens/guru.js';

// The intro slides show on a first open only; this member has seen them.
Object.defineProperty(globalThis, 'localStorage', {value: {getItem: (k) => (k === 'dhashu.guruIntroSeen' ? '1' : null), setItem() {}, removeItem() {}}, configurable: true});
const END = Date.parse('2027-01-02T06:00:00Z') / 1000;           // 2 Jan 2027, 11:30 am IST
const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;');
const guru = (subscription) => render({data: {navigator: {enabled: true, subscription, topics: [{id: 'values', label: 'Values'}], history: [], memories: []}, journey_state: 'dating'}, safe, busy: false});

test('Settings › Payments: a gift shows its end date with no renew or cancel', () => {
  assert.deepEqual(guruLine({required: false, state: 'free_access', locked: false, free_access: true, ends_at: END}), {tone: 'done', text: 'Free access until 2 Jan 2027'});
  assert.deepEqual(guruLine({required: false, state: 'free_access', locked: false, free_access: true, ends_at: null}), {tone: 'done', text: 'Free access'});
  assert.deepEqual(guruLine({required: false, state: 'free_for_all', locked: false, free_for_all: true}), {tone: 'done', text: 'Free for everyone right now'});
});

test('Settings › Payments: when the gift has ended the normal subscribe offer is back', () => {
  const line = guruLine({required: true, state: 'not_subscribed', locked: true, offer: {amount: 19900}});
  assert.equal(line.text, 'Not subscribed'); assert.equal(line.renew, true);
  const ending = guruLine({required: true, state: 'free_ending', locked: false});
  assert.equal(ending.renew, true); assert.match(ending.text, /₹199\/month/);
});

test('Guru screen: a gift or free-for-everyone opens Guru with a small label and no subscribe offer', () => {
  const gift = guru({required: false, state: 'free_access', locked: false, free_access: true, ends_at: END});
  assert.match(gift, /Free access until 2 Jan 2027/);
  assert.doesNotMatch(gift, /Subscribe to Guru|guru-pay/);
  const free = guru({required: false, state: 'free_for_all', locked: false, free_for_all: true});
  assert.match(free, /Free for everyone/); assert.doesNotMatch(free, /Subscribe to Guru|₹199/);
  const ended = guru({required: true, state: 'not_subscribed', locked: true, offer: {product: 'guru', amount: 19900, currency: 'INR', label: 'Guru'}});
  assert.match(ended, /Subscribe to Guru/); assert.doesNotMatch(ended, /Free access/);
  const ending = guru({required: true, state: 'free_ending', locked: false, notice: 'Guru is now ₹199/month. You can finish this conversation.'});
  assert.match(ending, /You can finish this conversation/); assert.doesNotMatch(ending, /Subscribe to Guru/);
});
