// quick-fixes item 18 (owner, 2 Dec): Guru "Need help?" showed an error on the phone. It must work at every stage with
// no server topic: the link is on every stage's screen, and it opens a support card built on the phone.
import test from 'node:test';
import assert from 'node:assert/strict';
// Intro already seen (the same stub as tests/guruFreeAccess.test.js), so render() shows the Guru screen itself.
Object.defineProperty(globalThis, 'localStorage', {value: {getItem: (k) => (k === 'dhashu.guruIntroSeen' ? '1' : null), setItem() {}, removeItem() {}}, configurable: true});
const guru = await import('../src/screens/guru.js');

const safe = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const STAGES = ['matching', 'match_available', 'planning', 'repeat_planning', 'agreement', 'before_date', 'debrief', 'post_debrief', 'next_step_agreement', 'gate', 'relationship'];

test('the support card has the safety text, Report a problem, Contact support and the emergency line', () => {
  const html = guru.supportCard(safe);
  assert.match(html, /Need help\?/);
  assert.match(html, /If you feel unsafe/);
  assert.match(html, /href="tel:112"/);
  assert.match(html, /data-support="report"[^>]*>Report a problem</);
  assert.match(html, /href="mailto:[^"]+@[^"]+"[^>]*>Contact support</);
  assert.doesNotMatch(html, /error|409|stale/i);
});

test('"Need help?" is on the Guru screen at every stage', () => {
  for (const stage of STAGES) {
    guru._resetForTest();
    const html = guru.render({safe, data: {topic_stage: stage, headline: 'Next', navigator: {enabled: true, topics: [], history: []}}, journey: {surfaces: []}});
    assert.match(html, /data-quick="help"[^>]*>Need help\?</, stage);
  }
});
