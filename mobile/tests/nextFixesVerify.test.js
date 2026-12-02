// next-fixes items 2, 4, 5 (owner, 2 Dec evening phone test): the member Verification screen.
//  2. never a "Retrieve Court result" / "Retrieve FIR result" button (the worker collects results by itself);
//  4. "Waiting for our team. We will notify you." once, and the Next: line never repeats it word for word;
//  5. the DigiLocker pause sentence once, as one calm block with the cooldown end and the tries left.
import test from 'node:test';
import assert from 'node:assert/strict';
import {render, steps} from '../src/screens/verification.js';
import {render as renderDigilocker} from '../src/digilocker.js';

const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
const count = (html, text) => html.split(text).length - 1;
const identity = {name: 'Test Member', dob: '1995-01-01', age: 31, document_address: 'Addr'};
const TEAM_NOTE = 'Waiting for our team. We will notify you.';

function member({checks = [], results = [], verified = false} = {}) {
  return {enabled: true, environment: 'preproduction', bundle: {enabled: true, consented: true, pan_state: 'not_shared', employment_identifier_available: false},
    digilocker: {enabled: true, session: {id: 's1', state: 'complete', identity}}, payment: {required: true, can_begin: true, state: 'paid'},
    face: {operation: 'liveness_secure', state: 'matched'}, avatar: {state: 'accepted'}, results,
    status: {verified, checks, checks_done: verified, checks_running: checks.some((c) => c.state === 'running'), final_approval: {enabled: false, approved: verified}}};
}
const result = (operation, state, extra = {}) => ({id: `r-${operation}`, operation, state, environment: 'preproduction', can_check_again: true, ...extra});

test('item 2: no member retrieve button in any state', () => {
  for (const state of ['queued', 'processing', 'pending', 'result_available', 'verified', 'needs_review', 'outcome_unknown', 'unavailable']) {
    const data = member({results: [result('individual_result', state), result('fir_result', state)],
      checks: [{check: 'court', state: state === 'verified' ? 'done' : 'running', required: true}, {check: 'fir', state: 'running', required: true}]});
    const html = render({data, safe});
    assert.doesNotMatch(html, /Retrieve (Court|FIR) result/, state);
    assert.doesNotMatch(html, /data-bgv-poll/, state);
  }
});

test('item 2: a running check shows the calm partner line', () => {
  const html = render({data: member({checks: [{check: 'court', state: 'running', required: true}, {check: 'fir', state: 'done', required: true}]}), safe});
  assert.match(html, /Checking with our partner, usually a few minutes\./);
});

test('item 4: "Waiting for our team" sentence once on the summary, and Next: does not repeat it', () => {
  const data = member({checks: [{check: 'court', state: 'team', required: true}, {check: 'fir', state: 'done', required: true}]});
  const here = steps(data).find((x) => x.key === 'checks');
  assert.equal(here.status, 'team');
  const html = render({data, safe});
  assert.equal(count(html, TEAM_NOTE), 1, 'shown once');
  const header = html.slice(html.indexOf('<header class="verify-here"'), html.indexOf('</header>'));
  assert.equal(count(header, TEAM_NOTE), 1);
  const next = html.match(/<p role="status" class="verify-next">([\s\S]*?)<\/p>/)[1];
  assert.ok(!next.includes(TEAM_NOTE), next);
  assert.ok(!header.includes(next.replace(/<[^>]+>/g, '').replace(/^Next:\s*/, '')), 'Next line is not the header text word for word');
});

test('item 5: the pause sentence shows once, calm, with the cooldown end and tries left', () => {
  const paused = 'Verification is temporarily unavailable. Please try again later.';
  const html = renderDigilocker({enabled: true, consent_text: 'Consent', attempts_left: 3, daily_link_limit: 5,
    provider_issue: {error_code: 'authentication_failed', provider_paused: true, user_message: paused},
    session: {state: 'unavailable', message: paused, cooling_down: true, cooldown_until: '2026-12-02T14:30:00Z', can_restart: false}}, safe);
  assert.equal(count(html, paused), 1);
  assert.equal(count(html, 'class="dl-status '), 1);                 // one calm block
  assert.doesNotMatch(html, /class="notice"|class="verify-state/);   // never the red notice + bold line pair
  assert.match(html, /Cooldown ends: .*You can start again after that time\./);
  assert.match(html, /3 of 5 DigiLocker tries left today\./);
});

test('item 5: two different sentences are both kept, each once', () => {
  const html = renderDigilocker({enabled: true, consent_text: 'Consent', provider_issue: {user_message: 'Partner is slow today.'},
    session: {state: 'expired'}}, safe);
  assert.equal(count(html, 'Partner is slow today.'), 1);
  assert.equal(count(html, 'Your consent link has expired'), 1);
});
