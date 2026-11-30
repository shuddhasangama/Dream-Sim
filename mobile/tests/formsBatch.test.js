// forms batch: unit tests for every helper (focus rules, OTP, phone formatting, clear button
// rules, live checks, strength meter, counters, .ics content, maps URLs, reminder scheduling and
// cancelling, the install id, image loading).
import test from 'node:test';
import assert from 'node:assert/strict';
import * as forms from '../src/ui/forms.js';
import {passwordProblems, strength, COMMON_WORDS} from '../src/ui/passwordRules.js';
import * as realLife from '../src/realLife.js';
import {deviceId} from '../src/ui/deviceId.js';

test('phone: any pasted shape becomes 10 digits shown as 98765 43210 (+91 kept)', () => {
  for (const raw of ['+91 98765 43210', '+91-9876543210', '09876543210', '919876543210', '(98765) 43210', '98765 432101234']) {
    assert.equal(forms.phoneDigits(raw), '9876543210', raw);
  }
  assert.equal(forms.formatPhone('987654'), '98765 4');
  assert.equal(forms.formatPhone('9876543210'), '98765 43210');
  assert.equal(forms.fullPhone('9876543210'), '+91 98765 43210');
  assert.equal(forms.formatPhone('98'), '98');
});

test('live checks: calm, specific, and only real problems', () => {
  const f = (o) => ({value: '', required: false, type: 'text', min: '', max: '', minLength: -1, pattern: '', name: '', dataset: {}, ...o});
  assert.equal(forms.liveMessage(f({required: true})), 'This is required.');
  assert.equal(forms.liveMessage(f({})), '');
  assert.match(forms.liveMessage(f({type: 'email', value: 'name@'})), /name@example\.com/);
  assert.equal(forms.liveMessage(f({type: 'email', value: 'a@b.in'})), '');
  assert.match(forms.liveMessage(f({type: 'tel', value: '12345'})), /10-digit/);
  assert.equal(forms.liveMessage(f({type: 'tel', value: '98765 43210'})), '');
  assert.match(forms.liveMessage(f({value: '17', dataset: {check: 'age'}})), /18 or older/);
  assert.equal(forms.liveMessage(f({value: '30', dataset: {check: 'age'}})), '');
  assert.match(forms.liveMessage(f({name: 'height_cm', value: '230'})), /140 and 210/);
  assert.match(forms.liveMessage(f({value: 'R2-D2!', dataset: {check: 'name'}})), /letters/);
  assert.equal(forms.liveMessage(f({value: "Anaïs O'Neil", dataset: {check: 'name'}})), '');
  assert.ok(forms.LIVE_DELAY_MS >= 500);                                              // never on the first keystroke
});

test('keyboard keys and Next/Done order', () => {
  assert.deepEqual(forms.keysFor({type: 'tel', name: 'phone', autocomplete: ''}), {inputmode: 'tel', autocomplete: 'tel'});
  assert.deepEqual(forms.keysFor({type: 'text', name: 'code'}), {inputmode: 'numeric', autocomplete: 'one-time-code'});
  assert.equal(forms.keysFor({type: 'number', name: 'age'}).inputmode, 'numeric');
  assert.equal(forms.keysFor({type: 'email', name: 'email'}).inputmode, 'email');
  assert.equal(forms.keysFor({type: 'text', name: 'display_name'}).autocapitalize, 'words');
  const a = {tagName: 'INPUT'}, b = {tagName: 'INPUT'}, t = {tagName: 'TEXTAREA'};
  assert.equal(forms.enterAction([a, b], a), 'next');
  assert.equal(forms.enterAction([a, b], b), 'submit');
  assert.equal(forms.enterAction([a, t], t), 'newline');                             // no keyboard trap in text boxes
});

test('counters match the field limit and warn near it', () => {
  assert.equal(forms.counterText(120, 500), '120 / 500');
  assert.equal(forms.nearLimit(449, 500), false);
  assert.equal(forms.nearLimit(450, 500), true);
});

test('friendly inline errors replace the browser bubbles', () => {
  assert.equal(forms.friendlyError({validity: {valueMissing: true}, type: 'text'}), 'This is required.');
  assert.equal(forms.friendlyError({validity: {valueMissing: true}, type: 'checkbox'}), 'Tick this to continue.');
  assert.equal(forms.friendlyError({validity: {tooShort: true}, minLength: 12}), 'Use at least 12 characters.');
  assert.equal(forms.friendlyError({validity: {rangeOverflow: true}, max: '210'}), 'Enter 210 or less.');
});

test('auto-focus picks the first EMPTY required field, never on first open or under a dialog', () => {
  const fields = [
    {required: true, value: 'filled', disabled: false, type: 'text', offsetParent: {}},
    {required: true, value: '', disabled: false, type: 'checkbox', offsetParent: {}},
    {required: true, value: '', disabled: false, type: 'text', offsetParent: {}, focus() { this.focused = true; }},
  ];
  const form = {querySelectorAll: () => fields};
  const root = {querySelector: () => form, ownerDocument: {activeElement: null}};
  assert.equal(forms.firstEmptyRequired(root), fields[2]);
  assert.equal(forms.autofocus(root, {firstOpen: true}), null);
  assert.equal(forms.autofocus(root, {dialogOpen: true}), null);
  assert.equal(forms.autofocus(root), fields[2]);
  assert.equal(fields[2].focused, true);
});

test('password strength uses the same rules as the server', () => {
  assert.deepEqual(passwordProblems('Password@2026'), ['Too common. Choose something only you would know.']);
  assert.deepEqual(passwordProblems('123456789012'), ['Too common. Choose something only you would know.']);
  assert.match(passwordProblems('short')[0], /12 to 128/);
  assert.match(passwordProblems('call 9876543210!', '+919876543210').join(' '), /phone number/);
  assert.equal(strength('Password@2026'), 0);
  assert.equal(strength('TwelveChars!'), 2);
  assert.equal(strength('a quiet morning by the river'), 3);
  assert.ok(strength('Correct-Horse-Battery-Staple-9') >= 3);
  assert.ok(COMMON_WORDS.has('dhashu'));
});

test('.ics: title, local time, two hours, venue, reminder 1 hour before, no partner details', () => {
  const text = realLife.icsFor({id: 'plan:lockin:a|b:1', datetime: '2026-12-05T19:30', venue: 'Cafe, Indiranagar', partner: 'SECRET NAME'}, new Date(Date.UTC(2026, 11, 1)));
  for (const line of ['SUMMARY:DhaShu date', 'DTSTART:20261205T193000', 'DTEND:20261205T213000', 'LOCATION:Cafe\\, Indiranagar', 'TRIGGER:-PT1H', 'BEGIN:VALARM']) assert.ok(text.includes(line), line);
  assert.ok(!text.includes('SECRET NAME'));
  assert.ok(text.endsWith('\r\n'));
  assert.throws(() => realLife.icsFor({datetime: ''}));
});

test('maps: Apple Maps on iPhone, geo on Android, the web otherwise', () => {
  const place = {venue: 'Cafe X', address: '12 Main Rd'};
  assert.equal(realLife.mapsUrl(place, 'ios'), 'maps://?q=Cafe%20X%2C%2012%20Main%20Rd');
  assert.equal(realLife.mapsUrl(place, 'android'), 'geo:0,0?q=Cafe%20X%2C%2012%20Main%20Rd');
  assert.equal(realLife.mapsUrl(place, 'web'), 'https://www.google.com/maps/search/?api=1&query=Cafe%20X%2C%2012%20Main%20Rd');
  assert.equal(realLife.mapsUrl({lat: 12.97, lng: 77.64, venue: 'X'}, 'android'), 'geo:12.97,77.64?q=12.97%2C77.64');
  assert.equal(realLife.mapsUrl({}), null);
});

test('reminders: the day before and 1 hour before a confirmed date, Guru 2 days before renewal, grace now; private text', () => {
  const now = Date.UTC(2026, 11, 1, 9);
  const date = {datetime: new Date(now + 3 * 86400e3).toISOString().slice(0, 16), status: 'confirmed'};
  const plan = realLife.reminderPlan({date, guru: {state: 'active', next_renewal: Math.floor((now + 10 * 86400e3) / 1000)}}, {dates: true, guru_billing: true}, now);
  assert.deepEqual(plan.map((p) => p.extra.kind).sort(), ['dateDayBefore', 'dateHourBefore', 'guruRenewal']);
  for (const p of plan) assert.doesNotMatch(p.body, /Cafe|name|₹/);
  assert.deepEqual(realLife.reminderPlan({date}, {dates: false}, now), []);                     // the member turned them off
  assert.deepEqual(realLife.reminderPlan({date: {...date, status: 'cancelled'}}, {}, now), []);   // a cancelled date: nothing
  const grace = realLife.reminderPlan({guru: {state: 'grace'}}, {}, now);
  assert.equal(grace[0].extra.kind, 'guruGrace');
});

test('reminders: every DhaShu reminder is cancelled before re-scheduling, and on sign-out', async () => {
  const calls = [];
  const fake = {cancel: async (a) => calls.push(['cancel', a.notifications.length]), schedule: async (a) => calls.push(['schedule', a.notifications.length])};
  assert.equal(await realLife.syncReminders(fake, [{id: 1001, at: new Date(), title: 't', body: 'b', extra: {}}]), 1);
  assert.equal(await realLife.clearReminders(fake), 0);
  assert.deepEqual(calls, [['cancel', 4], ['schedule', 1], ['cancel', 4]]);
  assert.equal(await realLife.syncReminders(null, []), 0);
});

test('the install id is random, kept, and never personal', () => {
  const store = new Map();
  const fake = {getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v)};
  const a = deviceId(fake), b = deviceId(fake);
  assert.equal(a, b);
  assert.match(a, /^[A-Za-z0-9-]{16,64}$/);
  store.set('dhashu.deviceId', 'bad id!');
  assert.notEqual(deviceId(fake), 'bad id!');
});

test('images load lazily with a placeholder until they arrive', () => {
  const listeners = {};
  const img = {dataset: {}, hasAttribute: () => false, complete: false, naturalWidth: 0, classList: new Set(), addEventListener: (k, fn) => { listeners[k] = fn; }};
  img.classList.add = img.classList.add.bind(img.classList); img.classList.remove = img.classList.delete.bind(img.classList);
  assert.equal(forms.prepareImage(img), 'loading');
  assert.equal(img.loading, 'lazy'); assert.equal(img.decoding, 'async');
  assert.ok(img.classList.has('img-loading'));
  listeners.load();
  assert.ok(!img.classList.has('img-loading'));
});
