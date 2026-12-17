// guru-batch: quick actions by stage and eligibility, intro flag, daily tip rotation,
// tab badge, suggested replies, chat labels and states, offline queue without duplicates,
// voice input (mocked plugin), parallel load, and the Settings delete entry.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import * as guru from '../src/screens/guru.js';
import {renderChat, renderTogether, SUGGESTIONS, sendMessage, resendQueued, queuedMessage, _resetNavigatorForTest} from '../src/screens/guruNavigator.js';
import * as voice from '../src/ui/voice.js';
import * as settings from '../src/screens/settings.js';
import {ApiError} from '../src/session.js';

const safe = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const read = (p) => readFileSync(new URL('../' + p, import.meta.url), 'utf8');
const store = (init = {}) => { const m = new Map(Object.entries(init)); return {getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, String(v)), map: m}; };
const surfaces = (...keys) => keys.map((key) => ({key, eligible: true, request: {path: '/x'}}));

test('quick actions follow the stage and only show eligible screens', () => {
  const ids = (data, s) => guru.quickActionsFor(data, s).map((a) => a.id);
  assert.deepEqual(ids({topic_stage: 'matching'}, surfaces('vision', 'chemistry')), ['vision', 'stats', 'chemistry', 'help']);   // "How matching works" is already an Ask chip
  assert.deepEqual(ids({topic_stage: 'matching'}, []), ['stats', 'help']);                     // closed screens never become links
  const before = {topic_stage: 'before_date', navigator: {enabled: true, topics: [{id: 'prepare'}], checklist: {available: true}, shared_topics: [{id: 'sharing'}], history: [{role: 'user'}]}};
  assert.deepEqual(ids(before, surfaces('plan', 'after_date')), ['plan', 'checklist', 'share', 'together', 'help', 'clear']);
  const share = guru.quickActionsFor({topic_stage: 'planning', navigator: {enabled: true, topics: [{id: 'planning'}]}}, []).find((a) => a.id === 'share');
  assert.equal(share.go, null);                                                           // not eligible -> answers in the chat instead
  assert.equal(share.answer, 'sharing');
  assert.equal(guru.quickActionsFor({topic_stage: 'before_date', navigator: {enabled: true, checklist: {available: false}}}, []).some((a) => a.id === 'checklist'), false);
});

test('intro is shown once (a flag only); stage pill labels every stage', () => {
  const s = store();
  assert.equal(guru.introSeen(s), false);
  s.setItem(guru.INTRO_FLAG, '1');
  assert.equal(guru.introSeen(s), true);
  assert.deepEqual(guru.INTRO_SLIDES.map((x) => x.title), ['Your private guide', 'Ask anything, privately', 'Grows with your journey']);
  for (const stage of ['matching', 'match_available', 'planning', 'repeat_planning', 'agreement', 'before_date', 'debrief', 'post_debrief', 'next_step_agreement', 'relationship']) {
    assert.ok(guru.STAGE_LABELS[stage], stage);
  }
});

test('daily tip rotates by day and fits the stage', () => {
  const a = guru.tipFor('before_date', new Date(2026, 10, 30)), b = guru.tipFor('before_date', new Date(2026, 11, 1));
  assert.notEqual(a, b);
  assert.ok(guru.TIPS.before_date.includes(a));
  assert.ok(guru.TIPS.planning.includes(guru.tipFor('repeat_planning')));
  assert.ok(guru.TIPS.matching.includes(guru.tipFor('unknown')));
});

test('tab badge: new next step or shared message shows a dot; opening Guru clears it', () => {
  const s = store();
  const journey = {next_action: {headline: 'Plan your date', destination: {key: 'calendar'}}};
  assert.equal(guru.hasBadge(journey, null, s), true);
  guru.markSeen(journey, null, s);
  assert.equal(guru.hasBadge(journey, null, s), false);
  assert.equal(guru.hasBadge(journey, {discussions: [{id: 'd1', revision: 2}]}, s), true);          // a new shared message
  assert.equal(guru.hasBadge({next_action: {headline: 'Reflect on your date'}}, null, s), true);   // a new next step
  assert.doesNotMatch([...s.map.values()].join(' '), /Plan your date/);                          // a fingerprint, not the text
});

test('suggested replies are short questions, never actions', () => {
  for (const [topic, list] of Object.entries(SUGGESTIONS)) {
    assert.ok(list.length >= 2 && list.length <= 3, topic);
    for (const s of list) { assert.match(s, /\?$/); assert.doesNotMatch(s, /\b(I (shared|booked|paid|confirmed)|done)\b/i); }
  }
});

test('chat: coach vs guided label, thinking indicator, empty state, partner label in Talk together', () => {
  const base = {enabled: true, topics: [{id: 'values', label: 'What matters to you?'}], history: [], memories: [], shared_topics: [], discussions: []};
  // quick-fixes bug 8 (owner, 2 Dec; deliberately reworded, same intent): AI not configured -> a calm line.
  assert.match(renderChat(base, safe, {aiAvailable: false}), /Coach replies are not available right now\. You can still use the guided topics\./);
  assert.match(renderChat(base, safe, {aiAvailable: false}), /Only you can see this/);
  const withReply = {...base, history: [{role: 'user', text: '<b>me</b>', at: 'a'}, {role: 'guru', text: 'Hi', at: 'b', topic: 'values', mode: 'ai'}], feedback: {b: 'up'}};
  const html = renderChat(withReply, safe, {aiAvailable: true});
  assert.match(html, /Coach reply/);
  assert.doesNotMatch(html, /<b>me<\/b>/);
  assert.match(html, /aria-label="Helpful" aria-pressed="true"/);
  assert.match(html, /data-suggest="What matters most to me in a partner\?"/);
  assert.match(renderChat({...base, pending_job: {job_id: 'j'}}, safe, {aiAvailable: true}), /data-busy-inline[\s\S]*Guru is thinking…/);
  assert.match(renderTogether({...base, shared_topics: [{id: 'sharing', label: 'Share'}], discussions: [{id: 'd', status: 'active', revision: 1, title: 'T', both_responded: false}]}, safe), /Your partner will see this/);
  assert.equal(renderTogether(base, safe), '');                                           // no partner/topic: hidden
});

test('offline: a message is kept in memory and resent once with the same request id', async () => {
  _resetNavigatorForTest();
  const posts = [];
  let online = false;
  const data = {navigator: {enabled: true}};
  const ctx = {data, patch: () => {}, run: async (fn) => fn(),
    session: {post: async (path, body) => { posts.push(body); if (!online) throw new ApiError('Connection unavailable.', 0, 'network'); return {enabled: true, history: []}; }}};
  await sendMessage(ctx, {topic: 'values', text: 'later', request_id: 'r1'});
  assert.equal(queuedMessage().request_id, 'r1');
  online = true;
  assert.equal(resendQueued(ctx), true);
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(resendQueued(ctx), false);                                                 // nothing left: never sent twice
  assert.deepEqual(posts.map((p) => p.request_id), ['r1', 'r1']);
  assert.equal(queuedMessage(), null);
});

test('voice: explained first, words go into the box (never sent), denied offers Settings', async () => {
  const asked = []; let opened = 0;
  const ask = async (o) => { asked.push(o.title); return true; };
  const plugin = (perm, matches = ['hello there']) => ({available: async () => ({available: true}), checkPermissions: async () => ({speechRecognition: perm}),
    requestPermissions: async () => ({speechRecognition: 'granted'}), start: async () => ({matches})});
  assert.equal(await voice.available(async () => plugin('granted')), true);
  assert.equal(await voice.available(async () => null), false);                          // web: hidden
  assert.equal(await voice.listen({get: async () => plugin('prompt'), ask}), 'hello there');
  assert.deepEqual(asked, ['Speak your message?']);
  asked.length = 0;
  assert.equal(await voice.listen({get: async () => plugin('denied'), ask, openSettings: async () => { opened++; }}), '');
  assert.deepEqual(asked, ['Microphone is blocked']);
  assert.equal(opened, 1);
  const g = read('src/screens/guru.js');
  assert.match(g, /box\.value = \(box\.value \? box\.value \+ ' ' : ''\) \+ words/);       // into the box, not sent
  assert.equal(JSON.parse(read('package.json')).dependencies['@capacitor-community/speech-recognition'], undefined);
  assert.doesNotMatch(read('android/app/src/main/AndroidManifest.xml'), /android\.permission\.RECORD_AUDIO/);
});

test('Guru loads guidance and its state in parallel; Settings › Privacy can delete Guru data', async () => {
  let inFlight = 0, peak = 0;
  const session = {get: async (p) => { inFlight++; peak = Math.max(peak, inFlight); await new Promise((r) => setTimeout(r, 5)); inFlight--; return p.endsWith('/guidance') ? {headline: 'h'} : {enabled: true}; }};
  const data = await guru.load(session);
  assert.equal(peak, 2);
  assert.deepEqual(data, {headline: 'h', navigator: {enabled: true}});
  const off = await guru.load({get: async (p) => { if (p.endsWith('/guru/state')) throw Object.assign(new Error('off'), {status: 503}); return {headline: 'h'}; }});
  assert.equal(off.navigator, undefined);
  assert.match(settings.render({safe, data: {notifications: null}, settings: {}}), /Delete all my Guru data/);
});
