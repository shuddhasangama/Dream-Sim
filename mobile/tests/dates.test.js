// bgv-results (owner, 2 Dec): one date format in every screen: "2 Dec 2026, 11:35 am" (en-IN, IST).
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync, readdirSync, statSync} from 'node:fs';
import {join} from 'node:path';
import {dateTime, date, time, dayMonth, longDate, toDate} from '../src/dates.js';

test('the 2 Dec phone example reads the Indian way, in IST, whatever the phone locale', () => {
  // 11:35:31 IST = 06:05:31 UTC
  for (const value of ['2026-12-02T06:05:31Z', '2026-12-02T11:35:31+05:30', 1796191531, 1796191531000, new Date('2026-12-02T06:05:31Z'), '1796191531']) {
    assert.equal(dateTime(value), '2 Dec 2026, 11:35 am', String(value));
  }
  assert.equal(date('2026-12-02T06:05:31Z'), '2 Dec 2026');
  assert.equal(time('2026-12-02T06:05:31Z'), '11:35 am');
  assert.equal(dayMonth('2026-12-02T06:05:31Z'), '2 Dec');
  assert.equal(longDate('2026-12-02T06:05:31Z'), '2 December 2026');
});

test('midnight, noon and the IST date change are right', () => {
  assert.equal(dateTime('2026-12-01T18:30:00Z'), '2 Dec 2026, 12:00 am');   // IST midnight
  assert.equal(dateTime('2026-12-02T06:30:00Z'), '2 Dec 2026, 12:00 pm');   // IST noon
  assert.equal(dateTime('2026-12-01T18:29:00Z'), '1 Dec 2026, 11:59 pm');
  assert.equal(dateTime('2026-09-05T03:04:00Z'), '5 Sep 2026, 8:34 am');    // never "Sept", one-digit hour
});

test('unreadable values give an empty string, never "Invalid Date"', () => {
  for (const bad of [null, undefined, '', 'soon', NaN, {}]) assert.equal(dateTime(bad), '');
  assert.equal(toDate('not a date'), null);
});

test('no screen formats dates on its own any more (no US order, no phone locale)', () => {
  const files = [];
  const walk = (dir) => { for (const name of readdirSync(dir)) { const p = join(dir, name); if (statSync(p).isDirectory()) walk(p); else if (p.endsWith('.js')) files.push(p); } };
  walk(new URL('../src', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1'));
  const offenders = files.filter((p) => /toLocale(?:Date|Time)?String\((?:\)|undefined)/.test(readFileSync(p, 'utf8')) ||
    /new Date\([^)]*\)\.toLocale(?:Date|Time)?String\(/.test(readFileSync(p, 'utf8')));
  assert.deepEqual(offenders, []);
});

test('payments: "Started … · Paid …" on the list, never two "Paid" times; the receipt shows only Paid', async () => {
  const {when} = await import('../src/screens/payments.js');
  const {receiptText} = await import('../src/payments.js');
  const started = Date.parse('2026-12-01T19:28:00Z') / 1000, paid = Date.parse('2026-12-01T19:32:00Z') / 1000;   // 12:58 / 1:02 am IST
  assert.equal(when({started_at: started, paid_at: paid}), 'Started 2 Dec 2026, 12:58 am · Paid 1:02 am');
  assert.equal(when({paid_at: paid}), 'Paid 2 Dec 2026, 1:02 am');
  assert.equal((when({started_at: started, paid_at: paid}).match(/Paid/g) || []).length, 1);
  const text = receiptText({label: 'Verification', amount: 199900, paid_at: paid, started_at: started, status_label: 'Paid', payment_reference: 'pay_x'});
  assert.match(text, /Paid: 2 Dec 2026, 1:02 am/);
  assert.doesNotMatch(text, /12:58/);
});
