// dec3 phone fixes (owner, 3 Dec): "the phone doesn't vibrate on errors". Root cause: our code, not the plugin
// (@capacitor/haptics is installed and synced; the merged Android manifest carries VIBRATE). On 2 Dec errors were
// deliberately made silent: warning() was a no-op and every error path skipped haptics. Now one short error haptic
// fires on a failed form submit and a failed action; success keeps its light tap. Haptics are mocked here.
import test from 'node:test';
import assert from 'node:assert/strict';
import {createHaptics} from '../src/ui/haptics.js';
import {onInvalid, enhance} from '../src/ui/forms.js';

const fake = () => {
  const calls = [];
  const mod = {Haptics: {impact: async (o) => calls.push(['impact', o.style]), notification: async (o) => calls.push(['notify', o.type])},
    ImpactStyle: {Light: 'LIGHT'}, NotificationType: {Error: 'ERROR'}};
  return {calls, mod};
};

test('error haptic: once per action, never while typing, silent on the web and under reduced motion', async () => {
  const {calls, mod} = fake();
  let t = 0; const win = {};
  const h = createHaptics({native: true, load: async () => mod, win, now: () => t});
  await h.error(); await h.error();                       // one per action
  assert.deepEqual(calls, [['notify', 'ERROR']]);
  t += 1000; win.event = {type: 'input'}; await h.error(); // typing: never
  assert.equal(calls.length, 1);
  win.event = undefined; win.matchMedia = () => ({matches: true}); t += 1000; await h.error();
  assert.equal(calls.length, 1);                          // reduced motion: off
  const web = createHaptics({native: false, load: async () => { throw new Error('must not load'); }});
  await web.error();                                      // no-op on the web preview, never throws
});

// Any DOM call the shared error display makes on the stub is accepted (a permissive stand-in element).
const anyNode = () => new Proxy(function () {}, {get: (t, k) => (k === Symbol.toPrimitive ? () => '' : k === 'length' ? 0 : anyNode()), apply: () => anyNode()});

test('a form that fails validation calls the hook once', async () => {
  let fired = 0;
  onInvalid(() => { fired += 1; });
  globalThis.CSS ??= {escape: (v) => String(v)};           // Node has no CSS.escape
  const listeners = {};
  const doc = {createElement: () => anyNode(), getElementById: () => null};
  const field = {willValidate: true, validity: {valid: false}, getAttribute: () => null, setAttribute() {}, removeAttribute() {}, focus() {}, scrollIntoView() {},
    closest: () => null, id: 'f1', name: 'f1', type: 'text', labels: [], parentElement: anyNode(), ownerDocument: doc, insertAdjacentElement() {}, nextElementSibling: null, form: null};
  const form = {dataset: {}, elements: [field], querySelectorAll: () => [], querySelector: () => null, addEventListener: (t, fn) => { listeners[t] = fn; },
    ownerDocument: doc, insertAdjacentElement() {}, contains: () => true, prepend() {}, append() {}};
  field.form = form;
  enhance({querySelectorAll: (sel) => (sel.includes('form') ? [form] : [])});
  assert.ok(listeners.invalid, 'the shared invalid handler is wired');
  listeners.invalid({preventDefault() {}, target: field});
  await new Promise((r) => setTimeout(r, 5));
  assert.equal(fired, 1);
  onInvalid(null);
});
