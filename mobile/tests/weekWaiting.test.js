// next-fixes item 9 (owner, 2 Dec): the Week page for a member with no match this week. Header "Waiting for next
// week · Your matches arrive Mon 7 Dec, 12:00 PM" with a countdown, the server's real reason, plain moment labels with a
// one-line description, the exact next step, and an icon legend. "Pick your times" only for a locked-in pair.
import test from 'node:test';
import assert from 'node:assert/strict';
import {render, stageLabel, plainMoment, waitingCountdown, arrivalText, nextStepText, dayLegend} from '../src/screens/week.js';
import {weekMoment} from '../src/dates.js';

const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
const sim = (day, hour) => ({mode: 'simulation', week: 48, day, hour});
const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const m = (key, label, tone, hour) => ({key, label, tone, hour});
const grid = (today) => ({days: days.map((day, i) => ({day, is_today: i === today})), rows: [{days: [
  {day: 'Mon', moments: [m('rc_ends', 'RC Closes', 'reality', 11), m('match_1', 'Match 1', 'match', 12)]},
  {day: 'Tue', moments: [m('match_1_closes', 'M1 closes', 'match', 11)]},
  {day: 'Wed', moments: [m('slots', 'Slots', 'calendar', 18)]},
  {day: 'Thu', moments: [m('calendar_closes', 'Publish', 'publish', 12)]},
  {day: 'Fri', moments: []}, {day: 'Sat', moments: []}, {day: 'Sun', moments: []}]}]});
const waiting = (code, review = code === 'filters') => ({code, review_reach: review, next: {week: 49, day: 'Mon', hour: 12},
  message: {joined_late: "You joined after this week's matching ran on Monday at 12:00. Your first matches arrive next week.",
    filters: 'Nobody fit both your REACH filters and theirs this week.'}[code]});
const noMatch = (over = {}) => ({mode: 'dating', prepared: true, phase: 'calendar_open', clock: sim('Wed', 20), lock_in: null, date_plan: null,
  matches: [], schedule: {grid: grid(2)}, waiting: waiting('joined_late'), ...over});
const ctx = (data) => ({data, safe, journey: {surfaces: [{key: 'reach', eligible: true}, {key: 'calendar', eligible: true}], next_action: {body: 'Your next match will appear here when available.'}}});

test('the shared IST helper names the exact checkpoint: week 49 Monday 12:00 is Mon 7 Dec, 12:00 PM', () => {
  assert.equal(weekMoment(49, 'Mon', 12), 'Mon 7 Dec, 12:00 PM');
  assert.equal(weekMoment(48, 'Thu', 9), 'Thu 3 Dec, 9:00 AM');
  assert.equal(weekMoment(null, 'Mon', 12), '');
  assert.equal(arrivalText(waiting('filters')), 'Mon 7 Dec, 12:00 PM');
});

test('a no-match member mid-week: waiting header with arrival and countdown, the real reason, no Pick your times', () => {
  const html = render(ctx(noMatch()));
  assert.match(html, /class="wk-stage"[^>]*>Waiting for next week</);
  assert.match(html, /Your matches arrive <strong>Mon 7 Dec, 12:00 PM<\/strong>/);
  assert.match(html, /4 d 16 h to go/);                 // Wed 20:00 -> next Mon 12:00
  assert.match(html, /data-waiting-reason="joined_late"/);
  assert.match(html, /joined after this week's matching ran/);
  assert.doesNotMatch(html, /Pick your times/);
  assert.doesNotMatch(html, /Nobody fit both/);                           // not blamed on filters
  assert.doesNotMatch(html, /data-week-nav="reach"/);                    // REACH is not the reason
  assert.match(html, /Next step<\/h2><p>Your matches arrive Mon 7 Dec, 12:00 PM\. Nothing for you to do until then\./);
});

test('filters as the reason: the REACH button and a next step with the exact time', () => {
  const html = render(ctx(noMatch({waiting: waiting('filters')})));
  assert.match(html, /data-waiting-reason="filters"/);
  assert.match(html, /data-week-nav="reach"/);
  assert.match(nextStepText(ctx(noMatch({waiting: waiting('filters')}))), /^Your matches arrive Mon 7 Dec, 12:00 PM\. Reviewing your REACH filters/);
});

test('a mutual-match (locked-in) member still sees Pick your times', () => {
  assert.equal(stageLabel({mode: 'locked_in', phase: 'calendar_open'}), 'Pick your times');
  assert.equal(stageLabel({mode: 'dating', phase: 'calendar_open'}), 'Waiting for next week');
  assert.equal(stageLabel({mode: 'dating', phase: 'match_2_open', waiting: waiting('filters')}), 'Waiting for next week');
  assert.equal(stageLabel({mode: 'dating', phase: 'before_week_start', waiting: waiting('filters')}), 'Matches arrive Monday');
});

test('plain labels, each with a one-line description', () => {
  const expected = {rc_ends: 'Weekly matching closes', match_1: 'Match 1 revealed', match_1_closes: 'Decide on match 1 by Tue 12:00 PM',
    slots: 'Choose your date times', calendar_closes: 'Choose a time and area'};
  for (const [key, label] of Object.entries(expected)) {
    const plain = plainMoment({key, hour: key === 'match_1_closes' ? 11 : 12}, 'Tue');
    assert.equal(plain.label, label, key);
    assert.ok(plain.hint && !plain.hint.includes('\n') && plain.hint.length < 90, key);
  }
  assert.equal(plainMoment({key: 'match_1_closes', hour: 11}, 'Tue').time, '12:00 PM');   // the real close, not the grid's 11:00 row
  assert.equal(plainMoment({key: 'sign'}, 'Thu'), null);
});

test('the event list shows the plain label and its description', () => {
  const html = render(ctx(noMatch({schedule: {grid: grid(1)}})));          // Tuesday selected
  assert.match(html, /p-event-title">Decide on match 1 by Tue 12:00 PM<\/span><span class="p-event-hint">/);
  assert.doesNotMatch(html, /p-event-title">M1 closes/);
});

test('a legend under the day strip, drawn with our icons', () => {
  const legend = dayLegend();
  for (const icon of ['heart', 'calendar', 'together', 'star']) assert.match(legend, new RegExp(`data-icon="${icon}"`));
  assert.match(legend, /Matches[\s\S]*Calendar[\s\S]*Date[\s\S]*Debrief/);
  const html = render(ctx(noMatch()));
  assert.ok(html.indexOf('wk-legend') > html.indexOf('p-day-strip'));
});

test('the waiting countdown counts to Monday 12:00', () => {
  assert.equal(waitingCountdown(sim('Mon', 9)), '3 h to go');
  assert.equal(waitingCountdown(sim('Sun', 22)), '14 h to go');
  assert.equal(waitingCountdown(null), '');
});
