// e2e-flow A.3: ending a relationship from the app. The server already runs the exit
// (POST /couples/<cid>/exits, then /interview, /feedback, /reentry; GET for status) and
// enforces every rule: both acknowledge the exit interview first, feedback stays private,
// a cool-off must end before re-entry. Before this screen the app had no way in, so a
// member in a relationship could not leave from the phone (a dead end). UI only.
import {confirmAction} from '../ui/confirmSheet.js';
import {sentence} from '../errors.js';

export async function load(session, params = {}) {
  if (!params.coupleId) return {intro: true, params};
  if (!params.exitId) return {intro: true, params};
  return {...(await session.get(`/api/v1/couples/${encodeURIComponent(params.coupleId)}/exits/${encodeURIComponent(params.exitId)}`)), params};
}

const day = (stamp) => { if (!stamp) return ''; const d = new Date(typeof stamp === 'number' ? stamp * 1000 : stamp); return Number.isNaN(d.getTime()) ? String(stamp) : d.toLocaleDateString(undefined, {day: 'numeric', month: 'long', year: 'numeric'}); };

export function render({data, safe, busy}) {
  if (!data) return '<section class="card">Loading…</section>';
  if (data.intro) return `<section class="intro"><h1 id="exit-title" tabindex="-1">End the relationship</h1>
      <p class="lede">Ending is guided and respectful. Nothing changes until you confirm.</p></section>
    <section class="card"><h2>What happens</h2><ol class="settings-list">
      <li>You each acknowledge a short exit interview.</li>
      <li>You can leave private feedback. It is never shown to your partner.</li>
      <li>A cool-off period follows. After it ends you can return to matching.</li></ol>
      ${data._error ? `<p role="alert" class="warn">${safe(data._error)}</p>` : ''}
      <button type="button" id="exit-start" class="danger" ${busy ? 'disabled' : ''}>End the relationship</button></section>`;
  const steps = [
    ['Exit interview', data.my_interview_complete ? 'Acknowledged' : 'Waiting for you'],
    ['Private feedback', data.my_feedback != null ? 'Done' : data.my_interview_complete ? 'Waiting for you' : 'After the interview'],
    ['Cool-off', data.cooloff_ends ? `Ends ${day(data.cooloff_ends)}` : 'Starts after both interviews'],
    ['Return to matching', data.my_reentry_complete ? 'Done' : 'After the cool-off'],
  ];
  return `<section class="intro"><h1 id="exit-title" tabindex="-1">Ending your relationship</h1>
      <p class="lede">Status: ${safe(String(data.status || '').replaceAll('_', ' '))}</p></section>
    <section class="card"><ol class="exit-steps">${steps.map(([t, s]) => `<li><strong>${safe(t)}</strong><span>${safe(s)}</span></li>`).join('')}</ol></section>
    ${data._error ? `<p role="alert" class="notice is-error"><span class="error-message">${safe(data._error)}</span></p>` : ''}
    ${!data.my_interview_complete ? `<section class="card"><h2>Exit interview</h2><p>We will ask you both a few short questions about how things went. Acknowledge to continue.</p>
      <button type="button" id="exit-interview" class="primary" ${busy ? 'disabled' : ''}>I acknowledge the exit interview</button></section>` : ''}
    ${data.my_interview_complete && data.my_feedback == null ? `<form id="exit-feedback" class="card"><h2>Private feedback</h2>
      <label for="exit-feedback-text">What would you like us to know? (optional)</label>
      <textarea id="exit-feedback-text" name="text" rows="4" maxlength="2000" aria-describedby="exit-feedback-hint"></textarea>
      <p id="exit-feedback-hint" class="hint">Only our team sees this. Your partner never does.</p>
      <button type="submit" class="primary" ${busy ? 'disabled' : ''}>Send feedback</button>
      <button type="button" id="exit-feedback-skip" class="secondary" ${busy ? 'disabled' : ''}>Skip feedback</button></form>` : ''}
    ${data.my_interview_complete && !data.my_reentry_complete ? `<section class="card"><h2>Return to matching</h2>
      <p class="hint">${data.cooloff_ends ? `You can return once your cool-off ends on ${safe(day(data.cooloff_ends))}.` : 'You can return once the cool-off has ended.'}</p>
      <button type="button" id="exit-reentry" class="secondary" ${busy ? 'disabled' : ''}>Return to matching</button></section>` : ''}`;
}

export function bind(root, ctx) {
  const {session, run, patch, data, navigateTo} = ctx;
  const params = data?.params || ctx.params || {};
  const base = `/api/v1/couples/${encodeURIComponent(params.coupleId || '')}/exits`;
  // Each action shows the server's refusal (for example "Cool-off in progress") in the catalogue's words.
  const act = (fn) => run(async () => { try { patch({...(await fn()), params}); } catch (e) { if (e?.status === 401) throw e; patch({...data, _error: sentence(e)}); } });
  root.querySelector('#exit-start')?.addEventListener('click', async () => {
    if (!(await confirmAction({title: 'End the relationship?', body: 'Your partner will be told. You will both go through the exit steps and a cool-off.', confirm: 'End relationship', cancel: 'Keep relationship', danger: true}))) return;
    act(() => session.post(base, {stage: params.stage || 'relationship'}));
  });
  const eid = () => encodeURIComponent(data.id);
  root.querySelector('#exit-interview')?.addEventListener('click', () => act(() => session.post(`${base}/${eid()}/interview`, {acknowledged: true})));
  root.querySelector('#exit-feedback')?.addEventListener('submit', (e) => {
    e.preventDefault();
    const text = String(new FormData(e.target).get('text') || '').trim();
    act(() => session.post(`${base}/${eid()}/feedback`, text ? {declined: false, text} : {declined: true}));
  });
  root.querySelector('#exit-feedback-skip')?.addEventListener('click', () => act(() => session.post(`${base}/${eid()}/feedback`, {declined: true})));
  root.querySelector('#exit-reentry')?.addEventListener('click', () => run(async () => {
    try { await session.post(`${base}/${eid()}/reentry`, {}); await ctx.refreshJourney(); setTimeout(() => navigateTo('dashboard')); }   // after the busy state ends
    catch (e) { if (e?.status === 401) throw e; patch({...data, _error: sentence(e)}); }
  }));
}
