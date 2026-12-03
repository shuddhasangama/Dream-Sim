// dec3 phone fixes (owner, 3 Dec phone test): C (Verification duplicates, "Your turn", the verification button),
// E1 (one dropdown open at a time), E2 (one How it works on sign-in), E4 (video Back / fullscreen / hidden playback).
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {render, steps, goToTurn} from '../src/screens/verification.js';
import {decideBack} from '../src/ui/back.js';
import {closeOthers} from '../src/ui/oneOpen.js';

const src = (p) => readFileSync(new URL(p, import.meta.url), 'utf8');
const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
const count = (html, re) => (html.match(re) || []).length;
const paidNoDigiLocker = {enabled: true, environment: 'preproduction', bundle: {enabled: true, consented: false},
  digilocker: {enabled: true, session: null}, payment: {required: true, can_begin: true, state: 'paid'}, face: null, avatar: null, results: []};

test('C: Verification shows one step list, one explainer (closed), no repeated Next line or face row', () => {
  const html = render({data: paidNoDigiLocker, safe});
  assert.equal(count(html, /class="verify-steps"/g), 1);
  assert.equal(count(html, /data-explainer=/g), 1);
  assert.doesNotMatch(html, /class="explainer is-open"/);               // its numbered steps would repeat "Your steps"
  assert.doesNotMatch(html, /class="verify-next"/);
  assert.doesNotMatch(html, /Identity \/ live face/);
  assert.doesNotMatch(html, /Follow each check below|After live face verification, your verified selfie/);
  assert.doesNotMatch(html, /bgv-live-status/);                         // nothing running: no status line at all
  assert.doesNotMatch(html, />false</);
});

test('C: "Your turn" in the header is a button to its step; goToTurn opens and scrolls to it', () => {
  const html = render({data: paidNoDigiLocker, safe});
  assert.match(html, /<button type="button" class="verify-here-go" data-here-go="digilocker"/);
  assert.equal(steps(paidNoDigiLocker).find((x) => x.key === 'digilocker').status, 'turn');
  const calls = [];
  const card = {tagName: 'DETAILS', open: false, classList: {add: (c) => calls.push(c)}, scrollIntoView: (o) => calls.push(o), setAttribute() {}, focus() {}};
  const root = {querySelector: (sel) => (sel === '[data-step-card="digilocker"]' ? card : null)};
  assert.equal(goToTurn(root, paidNoDigiLocker), true);
  assert.equal(card.open, true);
  assert.ok(calls.some((c) => c?.block === 'start'));
});

test('C: "Go to identity & background checks" never just sits there with unsaved edits', () => {
  const s = src('../src/signup.js');
  assert.doesNotMatch(s, /error='Save your edits before opening verification\.';return;/);
  assert.match(s, /title:'Open verification now\?'/);
  assert.match(s, /verification\.goToTurn\(root, ctx\(\)\.data\)/);
});

test('E1: opening one fold closes the other open folds in the same scope, and pauses their videos', () => {
  const paused = [];
  const mk = (name) => ({name, open: true, closest: () => null, contains: (o) => o === undefined, querySelectorAll: () => [{pause: () => paused.push(name)}]});
  const a = mk('a'), b = mk('b'), keep = {name: 'keep', contains: () => false, closest: () => null};
  const scope = {querySelectorAll: (sel) => (sel === 'details[open]' ? [a, b] : [])};
  a.ownerDocument = b.ownerDocument = keep.ownerDocument = scope;     // all three sit on the same page
  const n = closeOthers(keep, scope);
  assert.equal(n, 2);
  assert.equal(a.open, false); assert.equal(b.open, false);
  assert.deepEqual(paused, ['a', 'b']);
  assert.match(src('../src/main.js'), /bindOneOpen\(document\)/);
});

test('E2/E3: sign-in renders exactly one How it works, below the form, and its fold draws one chevron', () => {
  const main = src('../src/main.js');
  const signin = main.slice(main.indexOf('function signin()'), main.indexOf('// ── generic fallback'));
  assert.equal(count(signin, /howItWorks\(safe\)/g), 1);
  assert.ok(signin.indexOf('howItWorks(safe)') > signin.indexOf('id="signin-form"'));
  assert.match(src('../src/howItWorks.js'), /explainer-fold has-chevron"/);   // no second (generic) chevron
});

test('E4: Back leaves full screen first; the player is 16:9 and stops when its screen is gone', () => {
  assert.equal(decideBack({fullscreen: true, confirmOpen: true, depth: 3}), 'exit-fullscreen');
  assert.notEqual(decideBack({fullscreen: false, depth: 3}), 'exit-fullscreen');
  const css = src('../src/dec3.css');
  assert.match(css, /\.vp-stage\{[^}]*aspect-ratio:16\/9/);
  assert.match(css, /\.vp \.vp-video[^{]*\{position:absolute;inset:0;width:100%;height:100%;max-height:none;margin:0/);
  const vp = src('../src/ui/videoPlayer.js');
  assert.match(vp, /export function pauseDetached\(\)/);
  assert.match(vp, /fullscreenchange/);
  assert.match(src('../src/main.js'), /case 'exit-fullscreen': document\.exitFullscreen/);
});

test('I4: sign-up shows the Privacy policy / Terms links from app config (hidden when unset) and opens them in-app', () => {
  const main = src('../src/main.js');
  const signin = main.slice(main.indexOf('function signin()'), main.indexOf('// ── generic fallback'));
  assert.match(signin, /\$\{!challenge\?policyLinks\(appConfig,safe,\{mode:authIntent==='signup'\?'signup':'login'\}\):''\}/);   // O3: login gets the small Privacy link
  assert.match(main, /if \(!signedIn\) bindPolicyLinks\(root, \(url\) => paymentHelpers\.openLink\(url\)\)/);
});

test('F: REACH inside sign-up shows a next-step card: what Continue does, a charcoal button naming the step', () => {
  const s = src('../src/signup.js');
  assert.match(s, /class="card next-step-card"/);
  assert.match(s, /Continue takes you back to your \$\{safe\(SIGNUP_STEPS\[step\]\)\} step, where you left off\./);
  assert.match(s, /<button id="signup-reach-back" class="primary" type="button">Continue to \$\{safe\(SIGNUP_STEPS\[step\]\)\}/);
  assert.match(s, /#signup-reach-back'\)\?\.addEventListener\('click',\(\)=>run\(async\(\)=>\{showingReach=false;\}\)\)/);   // back to that step
});

test('A5: the live face camera opens as soon as its link is ready; the screen refreshes behind it, not before', async () => {
  globalThis.localStorage ??= {getItem: () => null, setItem() {}, removeItem() {}};
  globalThis.sessionStorage ??= {getItem: () => null, setItem() {}, removeItem() {}};
  const {bind} = await import('../src/faceMatch.js');
  const order = [];
  const handlers = {};
  const note = {textContent: '', innerHTML: ''};
  const el = (id) => ({checked: true, addEventListener: (_, fn) => { handlers[id] = fn; }});
  const nodes = {'#face-match-start': el('start'), '#face-match-consent': {checked: true}, '#face-match-note': note};
  const root = {querySelector: (s) => nodes[s] || null};
  const session = {post: async () => ({state: 'queued_create'}), get: async () => ({state: 'pending', capture_url: 'https://liveliness-preproduction.signzy.app/x', session_id: 'f1'})};
  let runP;
  const run = (fn) => { runP = fn(); return runP; };
  const refresh = () => new Promise((r) => { order.push('refresh-start'); setTimeout(() => { order.push('refresh-end'); r(); }, 30); });
  const browser = {addListener: async () => ({remove() {}}), open: async () => { order.push('open'); }};
  bind(root, {session, run}, {operation: 'liveness_secure', consent_version: 'v1'}, refresh, browser, async () => {});
  handlers.start();
  assert.match(note.innerHTML, /Preparing your camera… usually a few seconds\./);
  await runP;
  assert.ok(order.indexOf('open') < order.indexOf('refresh-end'), order.join(','));   // never waits for the reload
  assert.ok(order.includes('refresh-end'));
});

test('A4/A5: a member-scoped face failure is the member\'s Try again (fresh session), never "Waiting for our team"', async () => {
  const {render: renderFace, tryAgain} = await import('../src/faceMatch.js');
  const face = {operation: 'liveness_secure', state: 'outcome_unknown', member_state: 'retry', can_restart: true, provider_paused: false,
    user_message: 'The face check did not finish. Tap Try again to start a fresh one.', consent_version: 'v1'};
  const html = renderFace(face, safe, true);
  assert.match(html, /The face check did not finish\. Tap Try again to start a fresh one\./);
  assert.match(html, /id="face-try-again" class="primary">Try again</);
  assert.doesNotMatch(html, /waiting for our team|can be reset|not available/i);
  const data = {...paidNoDigiLocker, digilocker: {enabled: true, session: {id: 's', state: 'complete', identity: {name: 'A', age: 30}}}, face};
  const step = steps(data).find((x) => x.key === 'face');
  assert.equal(step.status, 'attention');
  assert.equal(step.text, face.user_message);
  // a real global pause: no button, Working…, its own calm line
  const paused = {...face, member_state: 'paused', provider_paused: true, can_restart: false, user_message: "Verification is paused for a short while. We'll continue automatically."};
  assert.equal(tryAgain(paused), false);
  assert.doesNotMatch(renderFace(paused, safe, true), /face-try-again/);
  assert.equal(steps({...data, face: paused}).find((x) => x.key === 'face').status, 'working');
  // matching: honest wait, no button until it runs past its time
  const working = {...face, state: 'queued_get', member_state: 'working', can_restart: false, user_message: 'Matching your face with Aadhaar. Usually under a minute.'};
  assert.match(renderFace(working, safe, true), /bgv-progress-dot[\s\S]*Usually under a minute/);
  assert.equal(tryAgain({...working, timed_out: true, can_restart: true}), true);
});

test('K2: the first-frame Home skeleton follows design A (greeting, ring card with 3 rings, dark Next card, Week)', async () => {
  const {skeleton} = await import('../src/ui/skeleton.js');
  const html = skeleton('dashboard');
  assert.equal((html.match(/sk-ring-col/g) || []).length, 3);
  const order = ['sk-home-head', 'sk-ring-card', 'sk-next-card is-dark', 'sk-week-home'].map((c) => html.indexOf(c));
  assert.ok(order.every((v, i) => v > -1 && (i === 0 || v > order[i - 1])), order.join(','));
  assert.match(src('../src/home.css'), /\.skeleton \.sk-ring-card \.sk-ring\{width:92px;height:92px/);
});

test('I: the deletion screens say how to cancel: sign in AND tap Cancel deletion (matches the privacy policy)', () => {
  assert.match(src('../src/accountDeletion.js'), /To cancel, sign in within \$\{safe\(days\)\} days and tap Cancel deletion\. Signing in alone does not cancel it\./);
  assert.match(src('../src/main.js'), /To cancel, sign in within the grace period and tap Cancel deletion\./);
});

test('A4: DigiLocker shows the server\'s one member line; a member-scoped failure gets one Try again', async () => {
  const {render: renderDl} = await import('../src/digilocker.js');
  const line = 'DigiLocker did not finish this time. Tap Try again to start a fresh link.';
  const data = {enabled: true, consent_text: 'c', consent_version: 'v3', member_state: 'retry', user_message: line, can_restart: true, provider_paused: false,
    provider_issue: {user_message: 'The verification service is not available.'},
    session: {id: 's1', state: 'unavailable', message: 'Aadhaar could not be verified right now.', can_restart: true}};
  const html = renderDl(data, safe, true);
  assert.equal(html.split(line).length - 1, 1);
  assert.doesNotMatch(html, /not available|could not be verified|waiting for our team/i);
  assert.match(html, /<form id="digilocker-start" data-retry="1">/);
  const paused = renderDl({...data, member_state: 'paused', provider_paused: true, can_restart: false, user_message: "Verification is paused for a short while. We'll continue automatically.", session: {...data.session, can_restart: false}}, safe, true);
  assert.match(paused, /continue automatically/);
  assert.doesNotMatch(paused, /data-retry="1"/);
});

test('A4: the DigiLocker step follows member_state: retry is Needs attention with the calm line, a pause is Working', () => {
  const dl = (extra) => ({...paidNoDigiLocker, digilocker: {enabled: true, session: {id: 's', state: 'unavailable', recovery_required: true}, ...extra}});
  const retry = steps(dl({member_state: 'retry', user_message: 'Tap Try again.', can_restart: true})).find((x) => x.key === 'digilocker');
  assert.deepEqual([retry.status, retry.text], ['attention', 'Tap Try again.']);
  assert.equal(steps(dl({member_state: 'paused', user_message: 'Paused.'})).find((x) => x.key === 'digilocker').status, 'working');
  assert.equal(steps(dl({member_state: 'team', user_message: 'Our team is checking.'})).find((x) => x.key === 'digilocker').status, 'team');
});

test('C3 follow-up: "Discard unsaved edits" drops the in-memory draft, so a discarded value never comes back', async () => {
  const src = (await import('node:fs')).readFileSync(new URL('../src/signup.js', import.meta.url), 'utf8');
  const handler = src.slice(src.indexOf("'#signup-reload'"), src.indexOf("'#signup-reload'") + 300);
  assert.match(handler, /draft=\[\];dirty=false;/);
  assert.ok(handler.indexOf('draft=[]') < handler.indexOf('await load()'), 'the draft is dropped before the step reloads');
});

test('CI: the age check uses the field\'s own range (Stats 21–75), never "18 or older" for 200', async () => {
  const forms = await import('../src/ui/forms.js');
  const age = (value) => forms.liveMessage({value, name: 'age', type: 'number', min: '21', max: '75', dataset: {}});
  assert.equal(age('200'), 'Enter an age between 21 and 75.');
  assert.equal(age('19'), 'Enter an age between 21 and 75.');
  assert.equal(age('30'), '');
  assert.match(forms.liveMessage({value: '17', name: 'age', dataset: {}}), /18 or older/);   // no range given: the legal minimum
});
test('CI: one error per field; a live error never stacks on a shown one, and goes after a stepper', async () => {
  const src = (await import('node:fs')).readFileSync(new URL('../src/ui/forms.js', import.meta.url), 'utf8');
  assert.match(src, /data-error-for="\$\{CSS\.escape\(field\.name\)\}"/);
  assert.match(src, /if \(shown && !note\) \{ field\.setAttribute\('aria-invalid', 'true'\); return; \}/);
  assert.match(src, /\(field\.closest\?\.\('\[data-stepper\]'\) \|\| field\)\.insertAdjacentElement\('afterend', note\)/);
});
