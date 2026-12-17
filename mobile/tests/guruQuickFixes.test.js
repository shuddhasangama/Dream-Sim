// quick-fixes (owner, 2 Dec phone test): bug 4 voice input on Android, bug 7 haptics while typing,
// bug 8 the coach-replies choice, bug 9 structured, safe Guru answers. Plugins are mocked; no provider.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {renderRich, escapeHtml} from '../src/ui/guruText.js';
import {createHaptics, typingNow, ONCE_MS} from '../src/ui/haptics.js';
import * as voice from '../src/ui/voice.js';
import {renderChat, renderMemories, COACH_PRIVACY, _resetNavigatorForTest} from '../src/screens/guruNavigator.js';

const read = (p) => readFileSync(new URL('../' + p, import.meta.url), 'utf8');
const safe = escapeHtml;

// ---- bug 9: structured, safe replies ---------------------------------------------------------------
test('bug 9: bullets, numbers, bold and italic become lists and emphasis', () => {
  const html = renderRich('Here are a few ideas.\n\n- **Pick a calm place** to talk\n- Ask *one* open question\n\n1. Listen first\n2. Then share\n\nWhat feels right to you?');
  assert.equal(html, '<p>Here are a few ideas.</p><ul><li><strong>Pick a calm place</strong> to talk</li><li>Ask <em>one</em> open question</li></ul>'
    + '<ol><li>Listen first</li><li>Then share</li></ol><p>What feels right to you?</p>');
  assert.equal(renderRich('Line one\nline two'), '<p>Line one<br>line two</p>');            // old plain history still reads
  assert.equal(renderRich('3. third\n4. fourth'), '<ol start="3"><li>third</li><li>fourth</li></ol>');
  assert.equal(renderRich('2 * 3 = 6, a lone * stays'), '<p>2 * 3 = 6, a lone * stays</p>');
  assert.equal(renderRich(''), '');
});

test('bug 9: script, img onerror, javascript: links and raw HTML stay plain escaped text', () => {
  const attacks = ['<script>alert(1)</script>', '<img src=x onerror="alert(1)">', '[tap](javascript:alert(1))', '<a href="javascript:alert(1)">x</a>',
    '**<b onmouseover=alert(1)>bold</b>**', '- <iframe src="https://evil.example"></iframe>', '<svg onload=alert(1)>', '"><script>x</script>'];
  for (const a of attacks) {
    const html = renderRich(a);
    assert.doesNotMatch(html, /<(?!\/?(p|br|ul|ol|li|strong|em)\b)[a-z]/i, a);              // only our own tags
    assert.doesNotMatch(html, /<[a-z]+[^>]*\s(on[a-z]+|href|src)=/i, a);                        // no attribute on any real tag
    assert.match(html, /&lt;|\[tap\]/, a);                                                     // shown as text
  }
});

test('bug 9: chat bubbles use the safe renderer; the provider prompt asks for points (see Python test)', () => {
  _resetNavigatorForTest();
  const html = renderChat({enabled: true, ai_available: true, ai_consent: true, history: [{role: 'guru', text: 'Try this:\n- **Breathe**\n- <script>x</script>', at: '2026-12-02T06:00:00Z', mode: 'ai'}]}, safe, {aiAvailable: true});
  assert.match(html, /<div class="guru-rich"><p>Try this:<\/p><ul><li><strong>Breathe<\/strong><\/li><li>&lt;script&gt;x&lt;\/script&gt;<\/li><\/ul><\/div>/);
  assert.match(read('src/ui.css'), /\.guru-rich ul li::marker\{color:#9E4F35\}/);
});

// ---- bug 8: the coach-replies choice ----------------------------------------------------------------
test('bug 8: consent card on top when AI is available but off; Not now is per session; calm line when not configured', () => {
  _resetNavigatorForTest();
  const off = {enabled: true, ai_available: true, ai_consent: false, history: []};
  const html = renderChat(off, safe, {aiAvailable: true});
  assert.ok(html.indexOf('guru-coach-card') < html.indexOf('guru-chat card'));               // above the chat
  assert.match(html, /Get real answers from Guru/);
  assert.match(html, /id="guru-coach-on" data-coach-on>Turn on coach replies/);
  assert.match(html, /Not now/);
  assert.ok(html.includes(COACH_PRIVACY));                                                    // same privacy text as the switch
  assert.ok(renderMemories({...off, enabled: true, memories: []}, safe).includes(COACH_PRIVACY));
  assert.doesNotMatch(renderChat({...off, ai_consent: true}, safe, {aiAvailable: true}), /guru-coach-card/);   // on: no card
  const notConfigured = renderChat({enabled: true, ai_available: false, ai_consent: false, history: []}, safe, {aiAvailable: false});
  assert.doesNotMatch(notConfigured, /guru-coach-card/);
  assert.match(notConfigured, /Coach replies are not available right now\. You can still use the guided topics\./);
  assert.doesNotMatch(notConfigured, /is-error|role="alert"/);
});

test('bug 8: a "coach replies are off" reply carries an inline Turn on (only while they are off)', () => {
  _resetNavigatorForTest();
  const reply = {role: 'guru', text: 'Coach replies are off, so I can only ask the guided questions for this topic.', at: '2026-12-02T06:00:00Z', mode: 'guided', coach_off: true};
  assert.match(renderChat({enabled: true, ai_available: true, ai_consent: false, history: [reply]}, safe, {aiAvailable: true}), /guru-coach-inline" data-coach-on>Turn on coach replies/);
  assert.doesNotMatch(renderChat({enabled: true, ai_available: true, ai_consent: true, history: [reply]}, safe, {aiAvailable: true}), /guru-coach-inline/);
  // The card and the inline button use the same consent call as the memories switch.
  const nav = read('src/screens/guruNavigator.js');
  assert.match(nav, /querySelectorAll\('\[data-coach-on\]'\)\.forEach\(\(b\) => b\.addEventListener\('click', \(\) => privateAction\(\{action: 'ai_setting', enabled: true\}\)\)\)/);
});

// ---- bug 7: haptics never while typing; Send once ---------------------------------------------------
function fakeHaptics(win = {}, clock = {t: 0}) {
  const calls = [];
  const mod = {Haptics: {impact: async (o) => calls.push(o.style), notification: async (o) => calls.push(o.type)}, ImpactStyle: {Light: 'LIGHT', Medium: 'MEDIUM'}, NotificationType: {Warning: 'WARNING'}};
  return {calls, clock, win, h: createHaptics({native: true, load: async () => mod, win, now: () => clock.t})};
}
test('bug 7: typing never calls haptics; a deliberate tap does, once per action', async () => {
  const {calls, clock, win, h} = fakeHaptics();
  for (const type of ['input', 'keydown', 'keyup', 'beforeinput', 'compositionupdate']) {
    win.event = {type}; await h.tap(); await h.warning(); clock.t += 1000;
  }
  assert.deepEqual(calls, []);                                                                // nothing while typing
  win.event = {type: 'submit'}; await h.tap(); await h.tap();                                 // Send: once
  assert.deepEqual(calls, ['LIGHT']);
  clock.t += ONCE_MS; win.event = {type: 'click'}; await h.tap();                             // the next action
  assert.deepEqual(calls, ['LIGHT', 'LIGHT']);
  win.event = undefined; win.matchMedia = () => ({matches: true}); clock.t += ONCE_MS; await h.tap();   // reduced motion
  assert.deepEqual(calls, ['LIGHT', 'LIGHT']);
  assert.equal(typingNow({event: {type: 'input'}}), true);
  assert.equal(typingNow({event: {type: 'click'}}), false);
});

test('bug 7: no haptics wired to typing anywhere in the app; Guru Send taps once', () => {
  for (const file of ['src/main.js', 'src/screens/guru.js', 'src/screens/guruNavigator.js', 'src/signup.js', 'src/ui/forms.js', 'src/screens/chemistry.js']) {
    const src = read(file);
    assert.doesNotMatch(src, /addEventListener\(\s*'(input|keydown|keyup|keypress|beforeinput)'[^\n]{0,200}(haptic|vibrate)/i, file);
    assert.doesNotMatch(src, /navigator\.vibrate/, file);
  }
  const nav = read('src/screens/guruNavigator.js');
  assert.equal((nav.match(/sendHaptics\.tap\(\)/g) || []).length, 1);
});

// ---- bug 4: voice input ------------------------------------------------------------------------------
test('bug 4: the plugin proxy never passes through await (the "then() is not implemented" error)', async () => {
  // A Capacitor plugin proxy answers ANY property, including "then", with a native call that rejects.
  const proxy = new Proxy({}, {get: (t, k) => (k === 'then' ? () => { throw new Error('SpeechRecognition.then() is not implemented on android'); }
    : k === 'available' ? async () => ({available: true}) : undefined)});
  assert.equal(await voice.available(async () => ({plugin: proxy})), true);                  // a holder: no then() call
  const src = read('src/ui/voice.js');
  assert.match(src, /then\(\(m\) => \(\{plugin: m\.SpeechRecognition\}\)\)/);
  assert.doesNotMatch(src, /return plugin;/);
});

test('bug 4: explained first, live words, stop on tap, final words in the box, never sent', async () => {
  const listeners = {}; let stopped = false; const asked = [];
  const plugin = {available: async () => ({available: true}), checkPermissions: async () => ({speechRecognition: 'prompt'}), requestPermissions: async () => ({speechRecognition: 'granted'}),
    addListener: async (name, fn) => { listeners[name] = fn; return {remove: async () => { delete listeners[name]; }}; },
    start: async (o) => { assert.equal(o.language, 'en-IN'); assert.equal(o.partialResults, true); assert.equal(o.popup, false); },
    stop: async () => { stopped = true; listeners.listeningState?.({status: 'stopped'}); }};
  const partial = []; const states = []; const controller = {};
  const done = voice.listen({get: async () => ({plugin}), ask: async (o) => { asked.push(o.title); return true; }, controller,
    onPartial: (w) => partial.push(w), onState: (s) => states.push(s)});
  await new Promise((r) => setTimeout(r, 0)); await new Promise((r) => setTimeout(r, 0));
  listeners.partialResults({matches: ['hello']}); listeners.partialResults({matches: ['hello there']});
  await controller.stop();
  assert.equal(await done, 'hello there');
  assert.deepEqual(partial, ['hello', 'hello there']);
  assert.deepEqual(states, ['listening', 'stopped']);
  assert.deepEqual(asked, ['Speak your message?']);
  assert.equal(stopped, true);
  assert.deepEqual(Object.keys(listeners), []);                                               // listeners removed
});

test('bug 4: silence ends listening by itself; unsupported and denied give a calm reason, never a throw', async () => {
  const listeners = {};
  const plugin = {available: async () => ({available: true}), checkPermissions: async () => ({speechRecognition: 'granted'}),
    addListener: async (n, fn) => { listeners[n] = fn; return {remove: async () => {}}; }, start: async () => {}, stop: async () => {}};
  const p = voice.listen({get: async () => ({plugin}), onPartial: () => {}});
  await new Promise((r) => setTimeout(r, 0)); await new Promise((r) => setTimeout(r, 0));
  listeners.partialResults({matches: ['see you soon']}); listeners.listeningState({status: 'stopped'});   // silence
  assert.equal(await p, 'see you soon');
  const reasons = [];
  assert.equal(await voice.listen({get: async () => ({plugin: null}), win: {}, reason: (r) => reasons.push(r)}), '');           // web, no Web Speech
  assert.equal(await voice.listen({get: async () => ({plugin: {available: async () => ({available: false})}}), reason: (r) => reasons.push(r)}), '');
  const denied = {available: async () => ({available: true}), checkPermissions: async () => ({speechRecognition: 'denied'})};
  assert.equal(await voice.listen({get: async () => ({plugin: denied}), ask: async () => false, reason: (r) => reasons.push(r)}), '');
  const broken = {available: async () => ({available: true}), checkPermissions: async () => { throw new Error('boom'); }};
  assert.equal(await voice.listen({get: async () => ({plugin: broken}), reason: (r) => reasons.push(r)}), '');
  assert.deepEqual(reasons, ['unavailable', 'unavailable', 'denied', 'unavailable']);
  assert.equal(voice.UNAVAILABLE, "Voice input isn't available on this phone. You can type instead.");
});

test('launch: Guru microphone permissions are absent for Android and iOS', () => {
  assert.doesNotMatch(read('android/app/src/main/AndroidManifest.xml'), /android\.permission\.RECORD_AUDIO/);
  // iOS: no ios/ project in the repo; Codemagic regenerates it and runs this script to write Info.plist.
  const ios = read('scripts/configure-ios-privacy.py');
  assert.doesNotMatch(ios, /'NSMicrophoneUsageDescription':/);
  assert.doesNotMatch(ios, /'NSSpeechRecognitionUsageDescription':/);
});

// quick-fixes item 7 extra (owner, 2 Dec) → dec3 phone fixes (owner, 3 Dec; deliberately changed): a failing action
// shows the calm error message AND gives one short error haptic; Send / Saved still give one light tap.
test('a failing action shows the calm error with one short error haptic; Send / Saved give one light tap', async () => {
  const {createHaptics, forOutcome} = await import('../src/ui/haptics.js');
  const {readFileSync} = await import('node:fs');
  const calls = [];
  const mod = {Haptics: {impact: async (o) => calls.push(['impact', o.style]), notification: async (o) => calls.push(['notify', o.type])},
    ImpactStyle: {Light: 'LIGHT', Medium: 'MEDIUM'}, NotificationType: {Warning: 'WARNING', Error: 'ERROR'}};
  const h = createHaptics({native: true, load: async () => mod, win: {}});
  // The shared action wrapper's rule: an error picks the error haptic (the platform's own short error pattern).
  const outcome = forOutcome({error: new Error('offline'), message: 'You seem to be offline. Check your connection and try again.'});
  assert.equal(outcome, 'error');
  await h.error();
  assert.deepEqual(calls, [['notify', 'ERROR']]);
  await h.tap();                                                     // a deliberate success (Send / Saved): one light tap
  assert.deepEqual(calls, [['notify', 'ERROR'], ['impact', 'LIGHT']]);
  // Every error path in the app shell gives it: the action wrapper's catch, a failed tap, the payment helper, and a
  // form that fails validation.
  const main = readFileSync(new URL('../src/main.js', import.meta.url), 'utf8');
  const catchBlock = main.slice(main.indexOf('  catch(e) {'), main.indexOf('  catch(e) {') + 900);
  assert.match(catchBlock, /haptics\.error\(\)/);
  assert.match(main.slice(main.indexOf('function tapFailed'), main.indexOf('function tapFailed') + 600), /haptics\.error\(\)/);
  assert.match(main, /kind === 'error' \? haptics\.error\(\)/);
  assert.match(main, /forms\.onInvalid\(\(\) => haptics\.error\(\)\)/);
});
