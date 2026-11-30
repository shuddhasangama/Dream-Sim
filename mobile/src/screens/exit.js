// e2e-flow A.3 + feat-exit: ending a relationship from the app. The server runs the exit and
// enforces every rule (POST /couples/<cid>/exits, then /interview, /feedback, /reentry).
// feat-exit: either partner can start, and the other cannot block it. The other partner has
// 72 hours to add their input; after that the exit completes on its own and the 14-day
// cool-off starts. Reasons are private: each member sees only their own.
import {confirmAction} from '../ui/confirmSheet.js';
import {sentence} from '../errors.js';

export const REASONS = [
  ['different_things', 'We want different things right now'], ['values', 'Our values or plans did not line up'],
  ['connection', 'The connection is not what I hoped for'], ['timing', 'The timing is not right for me'],
  ['circumstances', 'Distance or life circumstances'], ['private', 'I would rather not say'],
];

export async function load(session, params = {}) {
  if (!params.coupleId || !params.exitId) return {intro: true, params};
  return {...(await session.get(`/api/v1/couples/${encodeURIComponent(params.coupleId)}/exits/${encodeURIComponent(params.exitId)}`)), params};
}

const day = (stamp) => { if (!stamp) return ''; const d = new Date(typeof stamp === 'number' ? stamp * 1000 : stamp); return Number.isNaN(d.getTime()) ? String(stamp) : d.toLocaleDateString(undefined, {day: 'numeric', month: 'long', year: 'numeric'}); };
const moment = (stamp) => { const d = new Date(stamp); return Number.isNaN(d.getTime()) ? '' : d.toLocaleString(undefined, {weekday: 'long', day: 'numeric', month: 'long', hour: 'numeric', minute: '2-digit'}); };
const reasonList = (safe, chosen) => `<fieldset class="exit-reasons"><legend>Why are you ending it? <span class="hint">Private: your partner never sees this.</span></legend>
  ${REASONS.map(([k, label]) => `<label class="checkbox-row exit-reason"><input type="radio" name="reason" value="${safe(k)}" ${chosen === k ? 'checked' : ''}> ${safe(label)}</label>`).join('')}</fieldset>`;

export function render({data, safe, busy}) {
  if (!data) return '<section class="card">Loading…</section>';
  if (data.intro) return `<section class="intro"><h1 id="exit-title" tabindex="-1">End the relationship</h1>
      <p class="lede">Ending is guided and respectful. Nothing changes until you confirm.</p></section>
    <section class="card"><h2>What happens</h2><ol class="settings-list">
      <li>Your partner is told kindly and has 3 days to share their thoughts if they want to. They cannot stop the ending.</li>
      <li>You can each leave private feedback. It is never shown to your partner.</li>
      <li>A 14-day cool-off follows. After it ends you can return to matching.</li></ol>
      <form id="exit-start-form">${reasonList(safe, data._reason)}
      ${data._error ? `<p role="alert" class="warn">${safe(data._error)}</p>` : ''}
      <button type="submit" id="exit-start" class="danger" ${busy ? 'disabled' : ''}>End the relationship</button></form></section>`;
  const window = data.input_open && data.partner_deadline;
  const done = ['cooloff', 'complete'].includes(data.status);
  const steps = data.started_by_me ? [
    ['You started ending the relationship', 'Done'],
    ['Your partner’s 3 days to respond', done ? 'Closed' : window ? `Until ${moment(data.partner_deadline)}` : 'Closing'],
    ['Cool-off (14 days)', data.cooloff_ends ? `Ends ${day(data.cooloff_ends)}` : 'Starts when the 3 days end, or sooner if they respond'],
    ['Return to matching', data.my_reentry_complete ? 'Done' : 'After the cool-off'],
  ] : [
    ['Your partner has chosen to end the relationship', 'This step is theirs to take'],
    ['Your thoughts (optional)', data.my_feedback != null ? 'Shared privately' : window ? `Until ${moment(data.partner_deadline)}` : done ? 'Closed' : 'Waiting for you'],
    ['Cool-off (14 days)', data.cooloff_ends ? `Ends ${day(data.cooloff_ends)}` : 'Starts after your 3 days'],
    ['Return to matching', data.my_reentry_complete ? 'Done' : 'After the cool-off'],
  ];
  const head = data.started_by_me
    ? `<h1 id="exit-title" tabindex="-1">Ending your relationship</h1><p class="lede">${done ? 'Your relationship has ended. Take the cool-off to rest and reflect.' : 'We have let your partner know, gently. Nothing more is needed from you.'}</p>`
    : `<h1 id="exit-title" tabindex="-1">Your partner has ended the relationship</h1><p class="lede">${done ? 'Your relationship has ended. Be kind to yourself during the cool-off.' : 'We are sorry. You can share your thoughts privately in the next 3 days, or simply let it close.'}</p>`;
  const canFeedback = !done && data.my_feedback == null;
  return `<section class="intro">${head}</section>
    <section class="card"><ol class="exit-steps">${steps.map(([t, s]) => `<li><strong>${safe(t)}</strong><span>${safe(s)}</span></li>`).join('')}</ol>
      ${data.my_reason_label ? `<p class="hint">Your private reason: ${safe(data.my_reason_label)}</p>` : ''}</section>
    ${data._error ? `<p role="alert" class="notice is-error"><span class="error-message">${safe(data._error)}</span></p>` : ''}
    ${!data.my_interview_complete && !done ? `<section class="card"><h2>A short exit interview</h2><p>We ask a few gentle questions about how things went, to help you both close well. Acknowledge to continue.</p>
      <button type="button" id="exit-interview" class="primary" ${busy ? 'disabled' : ''}>I acknowledge the exit interview</button></section>` : ''}
    ${data.my_interview_complete && canFeedback && data.status === 'feedback' ? `<form id="exit-feedback" class="card"><h2>Private feedback</h2>
      ${data.started_by_me ? '' : reasonList(safe, data.my_reason)}
      <label for="exit-feedback-text">What would you like us to know? (optional)</label>
      <textarea id="exit-feedback-text" name="text" rows="4" maxlength="2000" aria-describedby="exit-feedback-hint"></textarea>
      <p id="exit-feedback-hint" class="hint">Only our team sees this. Your partner never does.</p>
      <button type="submit" class="primary" ${busy ? 'disabled' : ''}>Send privately</button>
      <button type="button" id="exit-feedback-skip" class="secondary" ${busy ? 'disabled' : ''}>Skip</button></form>` : ''}
    ${data.my_interview_complete && canFeedback && data.status === 'interview' ? '<p class="hint card">Private feedback opens once your partner responds, or when their 3 days end.</p>' : ''}
    ${done && data.my_reflection ? `<section class="card"><h2>A reflection from Guru</h2><p>${safe(data.my_reflection)}</p></section>` : ''}
    ${done && !data.my_reentry_complete ? `<section class="card"><h2>Return to matching</h2>
      <p class="hint">${data.cooloff_ends ? `You can return once your cool-off ends on ${safe(day(data.cooloff_ends))}.` : 'You can return once the cool-off has ended.'}</p>
      <button type="button" id="exit-reentry" class="primary" ${busy ? 'disabled' : ''}>Return to matching</button></section>` : ''}`;
}

export function bind(root, ctx) {
  const {session, run, patch, data, navigateTo} = ctx;
  const params = data?.params || ctx.params || {};
  const base = `/api/v1/couples/${encodeURIComponent(params.coupleId || '')}/exits`;
  const toast = (text) => ctx.payments?.toast?.(text);
  const act = (fn, done) => run(async () => { try { patch({...(await fn()), params}); if (done) toast(done); } catch (e) { if (e?.status === 401) throw e; patch({...data, _error: sentence(e)}); } });
  root.querySelector('#exit-start-form')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const reason = new FormData(e.target).get('reason') || undefined;
    if (!(await confirmAction({title: 'End the relationship?', body: 'Your partner will be told kindly. They have 3 days to share their thoughts, then a 14-day cool-off starts.', confirm: 'End relationship', cancel: 'Keep relationship', danger: true}))) return;
    act(() => session.post(base, {stage: params.stage || 'relationship', ...(reason ? {reason} : {})}), 'Your partner has been told. Take care of yourself.');
  });
  const eid = () => encodeURIComponent(data.id);
  root.querySelector('#exit-interview')?.addEventListener('click', () => act(() => session.post(`${base}/${eid()}/interview`, {acknowledged: true})));
  root.querySelector('#exit-feedback')?.addEventListener('submit', (e) => {
    e.preventDefault();
    const form = new FormData(e.target);
    const text = String(form.get('text') || '').trim();
    const reason = form.get('reason') || undefined;
    act(() => session.post(`${base}/${eid()}/feedback`, {...(text ? {declined: false, text} : {declined: true}), ...(reason ? {reason} : {})}), 'Shared privately. Thank you.');
  });
  root.querySelector('#exit-feedback-skip')?.addEventListener('click', () => act(() => session.post(`${base}/${eid()}/feedback`, {declined: true})));
  root.querySelector('#exit-reentry')?.addEventListener('click', () => run(async () => {
    try { await session.post(`${base}/${eid()}/reentry`, {}); await ctx.refreshJourney(); ctx.celebrate?.('back_to_matching'); setTimeout(() => navigateTo('dashboard')); }
    catch (e) { if (e?.status === 401) throw e; patch({...data, _error: sentence(e)}); }
  }));
}
