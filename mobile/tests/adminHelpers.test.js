// bgv-results: the admin's shared formatter (adminFormat.js) and Back/history helper (adminHistory.js).
import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';

const require = createRequire(import.meta.url);
const F = require('../../admin_dashboard/static/adminFormat.js');
const H = require('../../admin_dashboard/static/adminHistory.js');
const LABELS = {overview: 'Overview', users: 'Users', payments: 'Payments', problems: 'Problem reports', checks: 'Verification & errors'};

test('numbers: Indian grouping, nothing for empty values, never -0 / NaN / null / undefined', () => {
  assert.equal(F.num(123456), '1,23,456');
  assert.equal(F.num('1234567'), '12,34,567');
  assert.equal(F.num(0), '0');
  assert.equal(F.num(-0), '0');
  for (const v of [null, undefined, '', NaN, 'NaN', 'null', 'undefined', Infinity, true]) assert.equal(F.num(v), '—', String(v));
  assert.equal(F.num(16.66, 1), '16.7');
});

test('percent: one decimal at most, never negative or above 100', () => {
  assert.equal(F.pct(20), '20%');
  assert.equal(F.pct(16.666), '16.7%');
  assert.equal(F.pct(0), '0%');
  assert.equal(F.pct(-100), '—');
  assert.equal(F.pct(null), '—');
  assert.equal(F.pct(150), '100%');
});

test('money: rupees from paise with ₹ and Indian grouping', () => {
  assert.equal(F.money(199900), '₹1,999');
  assert.equal(F.money(12345678), '₹1,23,456.78');
  assert.equal(F.money(0), '₹0');
  assert.equal(F.money(null), '—');
});

test('funnel drop-off: "1 left (20%)", "—" for none, no sign built twice', () => {
  assert.equal(F.dropText({drop: 1, drop_pct: 20}), '1 left (20%)');
  assert.equal(F.dropText({drop: 0, drop_pct: 0}), '—');
  assert.equal(F.dropText({drop: null}), '');
  assert.equal(F.dropText({drop: -1, drop_pct: -100}), '—');         // a counting error never shows "--1" or "-100%"
  assert.equal(F.conversionText({conversion_pct: 40}), '40% of sign-ups');
  for (const text of ['4 · --1', 'x -0 y', 'NaN', 'undefined', 'null', '-100%']) assert.match(text, F.BAD, text);
  for (const text of ['4 · 1 left (20%)', '₹1,999', '10.05', 'v-0.5', 'su_0-1']) assert.doesNotMatch(text, F.BAD, text);
});

test('history: top-level pages have no Back', () => {
  for (const p of [{}, {s: 'users', q: 'asha', p: '2'}, {s: 'payments', pstatus: 'paid'}]) assert.equal(H.plan(null, p, LABELS), null);
  assert.deepEqual(H.crumbs({s: 'users'}, LABELS), []);
});

test('history: Back returns to the exact previous view when there is one', () => {
  const state = H.entry('s=users&q=asha&p=2', 'Users');
  assert.deepEqual(H.plan(state, {s: 'users', member: 'su_907ff5744d19'}, LABELS), {mode: 'history', label: 'Users'});
});

test('history: opened from a link, Back goes to the parent list', () => {
  const cases = [[{s: 'users', member: 'su_1'}, 'Users', 'users'], [{s: 'payments', receipt: 'p1'}, 'Payments', 'payments'],
    [{s: 'problems', report: 'r1'}, 'Problem reports', 'problems'], [{s: 'users', cohort: 'stuck:paid', cl: 'Stuck before Paid'}, 'Overview', 'overview'],
    [{s: 'checks', op: 'fir_result', env: 'preproduction', st: 'verified'}, 'Verification & errors', 'checks']];
  for (const [params, label, s] of cases) {
    assert.deepEqual(H.plan({admin: 1}, params, LABELS), {mode: 'parent', label, params: {s}});
    assert.deepEqual(H.plan(null, new URLSearchParams(params), LABELS).params, {s});
  }
});

test('history: labels and breadcrumb, long ids truncated', () => {
  assert.equal(H.labelOf({s: 'users', member: 'su_907ff5744d19'}, LABELS), 'Member su_907ff5744d…');
  assert.equal(H.labelOf({s: 'users', cohort: 'stuck:paid', cl: 'Stuck before Paid'}, LABELS), 'Stuck before Paid');
  assert.equal(H.labelOf({s: 'payments'}, LABELS), 'Payments');
  assert.deepEqual(H.crumbs({s: 'users', member: 'su_1'}, LABELS), ['Users', 'Member su_1']);
});

test('history: scroll is stored per entry and read back safely', () => {
  const s = H.withScroll(H.entry('s=users', 'Users'), 812.4);
  assert.equal(H.scrollOf(s), 812);
  assert.equal(s.from, 's=users');
  assert.equal(H.scrollOf(H.withScroll(null, -5)), 0);
  assert.equal(H.scrollOf(null), 0);
  assert.equal(H.scrollOf({scrollY: 'x'}), 0);
});
