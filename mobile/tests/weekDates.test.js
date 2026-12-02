// quick-fixes item 11 (owner, 2 Dec): members see real dates in IST, never "Week 48".
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {formatWeek, weekRange, weekOf, WEEK_ONE_MONDAY} from '../src/dates.js';

const NOW = Date.parse('2026-12-02T06:00:00Z');        // Wed 2 Dec 2026, 11:30 am IST: week 48

test('this, next and last week, and any other week', () => {
  assert.equal(formatWeek(48, {now: NOW}), 'This week · 30 Nov – 6 Dec');
  assert.equal(formatWeek(49, {now: NOW}), 'Next week · 7 – 13 Dec');
  assert.equal(formatWeek(47, {now: NOW}), 'Last week · 23 – 29 Nov');
  assert.equal(formatWeek(50, {now: NOW}), '14 – 20 Dec');
  assert.equal(formatWeek(46, {now: NOW}), '16 – 22 Nov');
});

test('the journey clock decides "this week" when the app has it (simulated clocks follow it)', () => {
  assert.equal(formatWeek(2, {current: 2, now: NOW}), 'This week · 12 – 18 Jan');
  assert.equal(formatWeek(3, {current: 2, now: NOW}), 'Next week · 19 – 25 Jan');
});

test('a range crossing a month, and one crossing a year (written out in full)', () => {
  assert.equal(weekRange(48, {now: NOW}), '30 Nov – 6 Dec');
  assert.equal(weekRange(52, {now: NOW}), '28 Dec 2026 – 3 Jan 2027');
  assert.equal(weekRange(53, {now: NOW}), '4 – 10 Jan 2027');            // another year: the year once
  assert.equal(weekRange(1, {now: NOW}), '5 – 11 Jan');
});

test('IST boundaries: Sunday 23:59 is still this week, Monday 00:00 is the next', () => {
  assert.equal(weekOf(Date.parse('2026-12-06T18:29:00Z')), 48);          // Sun 6 Dec, 11:59 pm IST
  assert.equal(weekOf(Date.parse('2026-12-06T18:30:00Z')), 49);          // Mon 7 Dec, 12:00 am IST
  assert.equal(formatWeek(48, {now: Date.parse('2026-12-06T18:29:00Z')}), 'This week · 30 Nov – 6 Dec');
  assert.equal(formatWeek(48, {now: Date.parse('2026-12-06T18:30:00Z')}), 'Last week · 30 Nov – 6 Dec');
});

test('no raw value for a missing week; one start date shared with the server clock', () => {
  for (const bad of [undefined, null, 'x', 1.5]) assert.equal(formatWeek(bad, {now: NOW}), '');
  const clock = readFileSync(new URL('../../clock.py', import.meta.url), 'utf8');
  const [, y, m, d] = clock.match(/WEEK_ONE_MONDAY = date\((\d+), (\d+), (\d+)\)/);
  assert.equal(WEEK_ONE_MONDAY, `${y}-${m.padStart(2, '0')}-${d.padStart(2, '0')}`);
});

test('member screens never print "Week N" (admin keeps it)', () => {
  for (const file of ['../src/main.js', '../src/rehearsal.js', '../src/screens/week.js', '../src/screens/home.js']) {
    const text = readFileSync(new URL(file, import.meta.url), 'utf8');
    assert.doesNotMatch(text, /Week \$\{|WEEK \$\{|Since week/, file);
  }
});
