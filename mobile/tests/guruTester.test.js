import test from 'node:test';
import assert from 'node:assert/strict';
import {guruLine} from '../src/screens/payments.js';
test('Test access, open access and old offers have no billing card', () => {
  for (const state of ['tester', 'open', 'not_subscribed', 'locked']) {
    assert.equal(guruLine({state, required: true, tester: true}), null);
  }
});
test('Existing subscriptions can still be cancelled without offering renewal', () => {
  for (const state of ['active', 'grace']) {
    const line = guruLine({state, required: false, next_renewal: 1798600000});
    assert.equal(line.cancel, true);
    assert.ok(!line.renew);
  }
});
