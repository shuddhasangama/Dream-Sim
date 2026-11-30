import test from 'node:test';
import assert from 'node:assert/strict';
import {render as renderSignup, inferPlan, emotionalOptional, save} from '../src/signupVision.js';
import {render as renderVision} from '../src/screens/vision.js';

// Owner decision 2026-11-28: Emotional intimacy is optional on Custom only.
const safe = (v) => String(v ?? '');
const data = {signup_presets: [{key: 'grow'}], signup_pillar_options: {Intimacy: ['Emotional', 'Physical']}};

test('signup: Emotional stays required and locked on Family, Together and Travel together', () => {
  for (const plan of ['grow', 'two', 'explore']) {
    const draft = {plan, pillars: {Intimacy: ['Emotional'], 'Travel together': []}, custom_pillars: []};
    const html = renderSignup({data: {...data, _signupVision: draft}, safe});
    assert.match(html, /value="Emotional" checked disabled/);
    assert.match(html, /<small>Required<\/small>/);
    assert.ok(!emotionalOptional(draft));
  }
});

test('signup: on Custom, Emotional and the whole Intimacy pillar are optional', () => {
  const draft = {plan: 'custom', pillars: {Intimacy: ['Physical'], Kids: []}, custom_pillars: [], focus: 'Intimacy'};
  const html = renderSignup({data: {...data, _signupVision: draft}, safe});
  assert.match(html, /value="Emotional"\s+>/);                      // not checked, not disabled
  assert.match(html, /data-signup-pillar="Intimacy"/);              // Intimacy can be switched off
  assert.match(html, /On the Custom plan, Emotional intimacy is optional/);
  assert.ok(emotionalOptional(draft));
  assert.equal(inferPlan({Intimacy: ['Physical'], 'Travel together': []}), 'custom');
  assert.equal(inferPlan({'Travel together': [], Kids: []}), 'custom');
  assert.equal(inferPlan({Intimacy: ['Emotional'], 'Travel together': []}), 'explore');
});

test('signup save sends Custom without Emotional, and adds it back on the named plans', async () => {
  const sent = [];
  const session = {put: async (_path, body) => { sent.push(structuredClone(body));
    return {schema_version: 2, template_key: body.template, goals: Object.entries(body.pillars).map(([key, stance]) => ({key, stance}))}; }};
  await save(session, {_signupVision: {plan: 'custom', pillars: {Intimacy: ['Physical'], Kids: []}, custom_pillars: []}});
  assert.deepEqual(sent[0].pillars.Intimacy, ['Physical']);
  await save(session, {_signupVision: {plan: 'explore', pillars: {Intimacy: [], 'Travel together': []}, custom_pillars: []}});
  assert.deepEqual(sent[1].pillars.Intimacy, ['Emotional']);
});

test('vision screen: "Required: Emotional" on named plans, removable on Custom', () => {
  const base = {goals: [{key: 'Intimacy', stance: ['Emotional', 'Physical']}], element_keys: ['Intimacy'],
    pillar_options: {Intimacy: ['Emotional', 'Physical']}, rc_open: true, changes: [], presets: []};
  const named = renderVision({data: {...base, template_key: 'grow'}, safe});
  assert.match(named, /disabled> Required: Emotional/);
  const custom = renderVision({data: {...base, template_key: 'custom'}, safe});
  assert.match(custom, /value="Emotional" > Remove Emotional/);
  assert.doesNotMatch(custom, /Required: Emotional/);
});
