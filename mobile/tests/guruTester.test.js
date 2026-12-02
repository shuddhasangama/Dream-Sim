// guru-testers (owner, 2 Dec): Settings › Payments shows a tester's Guru line, never a subscribe offer.
import test from 'node:test';
import assert from 'node:assert/strict';
import {guruLine} from '../src/screens/payments.js';
test('a test-mode Guru tester sees "Tester access (test mode)" with no renew or cancel', () => {
  assert.deepEqual(guruLine({required: false, state: 'tester', locked: false, tester: true}), {tone: 'done', text: 'Tester access (test mode)'});
});
test('everyone else is unchanged', () => {
  assert.equal(guruLine({required: false, state: 'open', locked: false}), null);
  assert.equal(guruLine({required: true, state: 'not_subscribed', locked: true}).text, 'Not subscribed');
});
