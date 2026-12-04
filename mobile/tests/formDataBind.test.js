// Owner phone test, 4 Dec: "Failed to construct 'FormData': parameter 1 is not of type
// 'HTMLFormElement'", an error banner and buzz on every tap, until the app was restarted.
// Cause: Chemistry armed the leave guard with a read() that looked its form up again on
// every call. When the app left Chemistry without disarming the guard (an expired session,
// sign-out, a deep link), the next tab or Back tap asked the guard, read() found no form,
// and new FormData(null) threw before navigation could happen.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as chemistry from '../src/screens/chemistry.js';
import * as leaveGuard from '../src/leaveGuard.js';
import {bindScreen} from '../src/screenBind.js';

// The browser's FormData: anything that is not a form throws, with the phone's exact words.
class BrowserFormData {
  constructor(form) {
    if (form !== undefined && !(form && form.isForm)) {
      throw new TypeError("Failed to construct 'FormData': parameter 1 is not of type 'HTMLFormElement'.");
    }
    this.pairs = form ? form.fields() : [];
  }
  entries() { return this.pairs[Symbol.iterator](); }
  getAll(key) { return this.pairs.filter(([k]) => k === key).map(([, v]) => v); }
  get(key) { return this.getAll(key)[0] ?? null; }
  has(key) { return this.getAll(key).length > 0; }
}

function node(extra = {}) {
  return {handlers: {}, isConnected: true, addEventListener(type, fn) { this.handlers[type] = fn; }, ...extra};
}

// A Chemistry screen as bind() sees it: the form, Save and Add.
function chemistryRoot(answers) {
  const form = node({isForm: true, fields: () => Object.entries(answers).map(([name, value]) => ['act__' + name, value])});
  const els = {'#activities-form': form, '#save-chemistry': node({disabled: true}), '#add-activity': node(), '#custom-activity': node({value: ''})};
  const root = {
    showing: 'chemistry',
    querySelector(sel) { return this.showing === 'chemistry' ? els[sel] || null : null; },
    querySelectorAll() { return []; },
  };
  return {root, els, form};
}

const data = () => ({activity_options: ['Cooking', 'Hiking'], buckets: [['good', '★', 'Already good']], activities: {Cooking: 'good'}, partner_any: [], custom_activities: []});
const ctx = (d) => ({data: d, session: {}, run: () => {}, patch: () => {}, safe: String});

test('chemistry: after the app leaves the screen without disarming, navigation still works', (t) => {
  const real = globalThis.FormData;
  globalThis.FormData = BrowserFormData;
  t.after(() => { globalThis.FormData = real; leaveGuard.disarm(); });

  const {root, form} = chemistryRoot({Cooking: 'good'});
  chemistry.bind(root, ctx(data()));
  assert.equal(leaveGuard.dirty(), false);                       // armed, nothing edited

  // An expired session / sign-out / deep link: root now shows Home, the guard is still armed.
  root.showing = 'home';
  form.isConnected = false;
  assert.doesNotThrow(() => leaveGuard.dirty());                  // threw the phone's FormData error
  assert.equal(leaveGuard.dirty(), false);                        // a form no longer on screen holds no unsaved edits
  assert.equal(leaveGuard.confirmLeave(), true);                  // so every tab and Back goes ahead
});

test('chemistry: unsaved edits still ask before leaving (behaviour unchanged when the form is there)', (t) => {
  const real = globalThis.FormData;
  globalThis.FormData = BrowserFormData;
  const asked = [];
  leaveGuard.setAsk((m) => { asked.push(m); return false; });
  t.after(() => { globalThis.FormData = real; leaveGuard.disarm(); leaveGuard.setAsk(() => true); });

  const answers = {Cooking: 'good'};
  const {root} = chemistryRoot(answers);
  chemistry.bind(root, ctx(data()));
  answers.Hiking = 'good';                                         // the member picks another answer
  assert.equal(leaveGuard.dirty(), true);
  assert.equal(leaveGuard.confirmLeave(), false);                  // stays, as before
  assert.deepEqual(asked, [leaveGuard.MESSAGE]);
});

test('chemistry: first render binds every button; a render without the form binds nothing and releases the guard', (t) => {
  const real = globalThis.FormData;
  globalThis.FormData = BrowserFormData;
  t.after(() => { globalThis.FormData = real; leaveGuard.disarm(); });

  const {root, els} = chemistryRoot({Cooking: 'good'});
  assert.doesNotThrow(() => chemistry.bind(root, ctx(data())));
  assert.equal(typeof els['#activities-form'].handlers.change, 'function');
  assert.equal(typeof els['#activities-form'].handlers.submit, 'function');   // Save
  assert.equal(typeof els['#add-activity'].handlers.click, 'function');       // Add activity

  leaveGuard.arm(() => { throw new Error('stale guard from an earlier render'); });
  root.showing = 'loading';                                                    // skeleton: no form
  assert.doesNotThrow(() => chemistry.bind(root, ctx(data())));
  assert.equal(leaveGuard.dirty(), false);
});

test('leave guard: a guard that throws is reported and released, never blocks navigation', (t) => {
  const reported = [];
  leaveGuard.onError((e) => reported.push(e.message));
  t.after(() => { leaveGuard.onError(() => {}); leaveGuard.disarm(); });

  leaveGuard.arm(() => { throw new TypeError("Failed to construct 'FormData'"); });
  assert.equal(leaveGuard.confirmLeave(), true);
  assert.deepEqual(reported, ["Failed to construct 'FormData'"]);
  assert.equal(leaveGuard.dirty(), false);                          // released: asked once, reported once
  assert.equal(reported.length, 1);
});

test('router: a screen whose bind() throws is reported, and the router carries on', () => {
  const reported = [];
  const broken = {bind() { new BrowserFormData(null); }};
  const error = bindScreen(broken, {}, {}, (e) => reported.push(e));
  assert.match(String(error), /Failed to construct 'FormData'/);
  assert.equal(reported.length, 1);
  let bound = 0;
  assert.equal(bindScreen({bind() { bound++; }}, {}, {}, () => assert.fail('no error')), null);
  assert.equal(bound, 1);
  assert.equal(bindScreen(undefined, {}, {}, () => assert.fail('no error')), null);   // no screen: nothing to bind
});

test('formValues: a missing form reads as empty; a real form reads exactly as new FormData(form)', async (t) => {
  const {formValues, isForm} = await import('../src/ui/form.js');
  const real = globalThis.FormData, hadForm = 'HTMLFormElement' in globalThis, realForm = globalThis.HTMLFormElement;
  class FakeHTMLFormElement { constructor(pairs) { this.isForm = true; this.fields = () => pairs; } }
  globalThis.FormData = BrowserFormData;
  globalThis.HTMLFormElement = FakeHTMLFormElement;                           // as in the browser
  t.after(() => { globalThis.FormData = real; if (hadForm) globalThis.HTMLFormElement = realForm; else delete globalThis.HTMLFormElement; });

  for (const missing of [null, undefined, {}, {isForm: false}]) {
    assert.doesNotThrow(() => formValues(missing));
    assert.deepEqual([...formValues(missing).entries()], []);
    assert.equal(isForm(missing), false);
  }
  const form = new FakeHTMLFormElement([['act__Cooking', 'good'], ['partner_any', 'Cooking']]);
  assert.equal(isForm(form), true);
  assert.deepEqual([...formValues(form).entries()], [['act__Cooking', 'good'], ['partner_any', 'Cooking']]);
  assert.deepEqual(formValues(form).getAll('partner_any'), ['Cooking']);
});
