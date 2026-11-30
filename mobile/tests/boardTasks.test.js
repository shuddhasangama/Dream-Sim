// Board tasks: feat-exit (one-sided exit screens), vis-vision (plan rows), bug-safearea
// (keyboard detection) and the payments-verify app helpers (prices, states, checkout link).
import test from 'node:test';
import assert from 'node:assert/strict';
import * as exitScreen from '../src/screens/exit.js';
import * as planRows from '../src/ui/planRows.js';
import {keyboardOpen, keyboardTarget} from '../src/nav.js';
import * as payments from '../src/payments.js';
import * as payCard from '../src/ui/payCard.js';
import * as deepLinks from '../src/ui/deepLinks.js';
import {exitCard} from '../src/screens/home.js';

const safe = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

test('feat-exit: the starter sees a private reason list and that the partner cannot block', () => {
  const intro = exitScreen.render({safe, data: {intro: true, params: {coupleId: 'c1'}}});
  assert.match(intro, /3 days to share their thoughts/);
  assert.match(intro, /They cannot stop the ending/);
  assert.equal((intro.match(/name="reason"/g) || []).length, exitScreen.REASONS.length);
  assert.match(intro, /Private: your partner never sees this/);
  const mine = exitScreen.render({safe, data: {id: 'c1:exit', status: 'interview', started_by_me: true, my_interview_complete: true, my_feedback: null,
    input_open: true, partner_deadline: '2030-01-03T10:00:00+00:00', my_reason_label: 'The timing is not right for me'}});
  assert.match(mine, /We have let your partner know, gently/);
  assert.match(mine, /Your private reason: The timing is not right for me/);
  assert.doesNotMatch(mine, /exit-interview/);                               // starting was the acknowledgement
});

test('feat-exit: the partner gets a kind screen, an optional 3-day window, then the cool-off and matching', () => {
  const partner = exitScreen.render({safe, data: {id: 'c1:exit', status: 'interview', started_by_me: false, my_interview_complete: false, my_feedback: null, input_open: true, partner_deadline: '2030-01-03T10:00:00+00:00'}});
  assert.match(partner, /Your partner has ended the relationship/);
  assert.match(partner, /share your thoughts privately in the next 3 days, or simply let it close/);
  assert.match(partner, /I acknowledge the exit interview/);
  const feedback = exitScreen.render({safe, data: {id: 'c1:exit', status: 'feedback', started_by_me: false, my_interview_complete: true, my_feedback: null, input_open: true}});
  assert.match(feedback, /name="reason"/);                                    // the partner may give their own private reason
  const cool = exitScreen.render({safe, data: {id: 'c1:exit', status: 'cooloff', started_by_me: false, my_interview_complete: true, my_feedback: '', cooloff_ends: '2030-01-17', my_reentry_complete: false}});
  assert.match(cool, /Return to matching/);
  assert.match(cool, /Be kind to yourself during the cool-off/);
  assert.match(exitCard({exit: {couple_id: 'c1', exit_id: 'c1:exit', started_by_me: false, status: 'interview', stage: 'relationship'}}, safe), /Your partner has ended the relationship/);
  assert.equal(exitCard({}, safe), '');
});

test('vis-vision: four rows with icon, label, description and one selection marker; Custom always there', () => {
  const html = planRows.render({selected: 'custom', safe});
  assert.equal((html.match(/class="plan-row[ "]/g) || []).length, 4);
  assert.equal((html.match(/plan-icon/g) || []).length, 4);
  assert.equal((html.match(/plan-check/g) || []).length, 1);
  assert.match(html, /data-signup-plan="custom" aria-pressed="true"/);
  assert.match(html, /at least one of Kids, Cohabitate or Travel/);
  assert.match(html, /Emotional intimacy is optional on Custom/);
  const none = planRows.render({selected: null, safe});
  assert.equal((none.match(/plan-check/g) || []).length, 0);
  assert.match(none, /Customise your plan/);
  const home = planRows.render({selected: 'grow', safe, attr: 'data-vision-plan', readOnly: true});
  assert.match(home, /data-vision-plan="grow" aria-pressed="true"/);
  assert.doesNotMatch(home, /plan-follow-up/);
});

test('bug-safearea: the keyboard is detected against the tallest height (Android shrinks the window)', () => {
  assert.equal(keyboardOpen(440, 760), true);
  assert.equal(keyboardOpen(700, 760), false);
  assert.equal(keyboardOpen(440, 0), false);
  const box = (top, bottom) => ({getBoundingClientRect: () => ({top, bottom})});
  const button = box(500, 548);
  const field = {...box(300, 340), closest: () => ({querySelectorAll: () => [button]})};
  assert.deepEqual(keyboardTarget(field, 400, 0), {el: button, block: 'end'});
  assert.deepEqual(keyboardTarget(field, 400, 150), {el: field, block: 'center'});   // the sticky header counts
});

test('payments: money, states, and the checkout link only ever opens our own https server', () => {
  assert.equal(payments.money(199900), '₹1,999');
  assert.equal(payments.money(19900), '₹199');
  assert.equal(payments.view({state: 'pending'}, {polls: payments.PENDING_POLL_LIMIT}).state, 'timeout');   // never a stuck spinner
  assert.equal(payments.view({state: 'failed'}).action, 'pay');
  assert.ok(payments.settled('waiting_for_match'));
  assert.equal(payments.checkoutUrl('https://api.dhashu.com', '/pay/checkout/' + 'a'.repeat(30)), 'https://api.dhashu.com/pay/checkout/' + 'a'.repeat(30));
  for (const bad of ['https://evil.example/pay/checkout/x', '//evil.example/pay/checkout/' + 'a'.repeat(30), '/pay/other/' + 'a'.repeat(30)]) {
    assert.throws(() => payments.checkoutUrl('https://api.dhashu.com', bad));
  }
  assert.throws(() => payments.checkoutUrl('http://api.dhashu.com', '/pay/checkout/' + 'a'.repeat(30)));
  assert.throws(() => payments.offerPath('free_money'));
});

test('payments: the pay card shows price, Test label, what it unlocks, policy link and one action', () => {
  const offer = {product: 'date_mechanics', label: 'Date mechanics', amount: 99900, currency: 'INR', unlocks: 'Opens date planning', test_payment: true,
    both_pay: true, state: 'not_paid', partner_paid: true, links: {refund_policy: '/refund-policy'}};
  const html = payCard.render(offer, safe);
  assert.match(html, /Pay ₹999/); assert.match(html, /Test payment/); assert.match(html, /each/);
  assert.match(html, /Your match has paid their share/); assert.match(html, /Refund &amp; cancellation policy/);
  assert.equal((html.match(/<button/g) || []).length, 1);
  assert.equal(payCard.render({...offer, state: 'not_required'}, safe), '');
  assert.doesNotMatch(payCard.render({...offer, state: 'paid'}, safe), /<button/);
});

test('deep links: pay and DigiLocker returns accept only their fixed shapes', () => {
  assert.deepEqual(deepLinks.parse('dhashu://pay/return?purchase=' + 'a'.repeat(32)), {kind: 'pay-return', purchase: 'a'.repeat(32)});
  assert.deepEqual(deepLinks.parse('dhashu://pay/return?purchase=../../x'), {kind: 'pay-return', purchase: null});
  assert.equal(deepLinks.parse('dhashu://pay/anything'), null);
  assert.deepEqual(deepLinks.parse('dhashu://verify/digilocker'), {kind: 'digilocker-return'});
  assert.equal(deepLinks.decide({kind: 'pay-return'}, true), 'return');
  assert.equal(deepLinks.decide({kind: 'digilocker-return'}, false), 'defer');
});
