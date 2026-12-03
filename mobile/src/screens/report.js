// e2e-flow 16: "Report a problem". The member types a message; nothing else is captured
// (no screenshots of private screens, no logs). Sent to POST /api/v1/support/reports,
// which is rate limited and listed for the owner in the admin dashboard.
import {skeleton} from '../ui/skeleton.js';   // dec3 item 4: skeletons, never a bare "Loading…"
import {sentence} from '../errors.js';

export const CATEGORIES = [
  ['bug', 'Something is not working'], ['display', 'A screen looks wrong'], ['account', 'Account or sign-in'],
  ['payment', 'Payments'], ['safety', 'Safety or a member'], ['other', 'Something else'],
];
export const MIN = 10, MAX = 1000;

export async function load() { return {draft: {category: 'bug', message: ''}}; }

export function validate({category, message}) {
  const errors = {};
  if (!CATEGORIES.some(([k]) => k === category)) errors.category = 'Choose what this is about.';
  const text = String(message || '').trim();
  if (text.length < MIN) errors.message = `Tell us a little more (at least ${MIN} characters).`;
  else if (text.length > MAX) errors.message = `Please keep it under ${MAX} characters.`;
  return Object.keys(errors).length ? errors : null;
}

export function render({data, safe, busy}) {
  if (!data) return skeleton('default');
  const d = data.draft || {}, e = data._errors || {};
  if (data._sent) return `<section class="card empty-state"><h1 tabindex="-1" id="report-title">Thank you</h1>
    <p>We have your report and will look into it. If we need more details we will write to you.</p>
    <button type="button" id="report-done" class="primary">Back to Settings</button></section>`;
  return `<section class="intro"><h1 id="report-title" tabindex="-1">Report a problem</h1><p>Tell us what happened and what you expected. We read every report.</p></section>
    <form id="report-form" class="card" novalidate>
      <label for="report-category">What is it about? <span class="required" aria-hidden="true">*</span></label>
      <select id="report-category" name="category" required ${e.category ? 'aria-invalid="true" aria-describedby="report-category-error"' : ''}>
        ${CATEGORIES.map(([k, l]) => `<option value="${k}" ${d.category === k ? 'selected' : ''}>${safe(l)}</option>`).join('')}</select>
      ${e.category ? `<p id="report-category-error" class="field-error" role="alert">${safe(e.category)}</p>` : ''}
      <label for="report-message">What happened? <span class="required" aria-hidden="true">*</span></label>
      <textarea id="report-message" name="message" rows="6" maxlength="${MAX}" required ${e.message ? 'aria-invalid="true" aria-describedby="report-message-error report-privacy"' : 'aria-describedby="report-privacy"'}>${safe(d.message || '')}</textarea>
      ${e.message ? `<p id="report-message-error" class="field-error" role="alert">${safe(e.message)}</p>` : ''}
      <p id="report-privacy" class="hint">Please do not include passwords, ID numbers or bank details. We do not take screenshots or read your private screens.</p>
      ${data._error ? `<p class="warn" role="alert">${safe(data._error)}</p>` : ''}
      <button type="submit" class="primary" ${busy ? 'disabled' : ''}>Send report</button>
    </form>`;
}

export function bind(root, ctx) {
  root.querySelector('#report-done')?.addEventListener('click', () => ctx.goBack());
  const form = root.querySelector('#report-form');
  form?.addEventListener('submit', (ev) => {
    ev.preventDefault();
    const f = new FormData(form);
    const draft = {category: String(f.get('category') || ''), message: String(f.get('message') || '')};
    const errors = validate(draft);
    if (errors) {                          // checked before anything is sent; typed text kept
      ctx.patch({...ctx.data, draft, _errors: errors, _error: ''});
      ctx.rerender?.();
      setTimeout(() => root.querySelector('[aria-invalid="true"]')?.focus(), 0);
      return;
    }
    ctx.run(async () => {
      try {
        const result = await ctx.session.post('/api/v1/support/reports', {category: draft.category, message: draft.message.trim(), app_version: ctx.appVersion || ''});
        ctx.patch({...ctx.data, draft: {category: 'bug', message: ''}, _sent: !!result?.received, _errors: null, _error: result?.received ? '' : 'Your report could not be confirmed. Please try again.'});
      } catch (err) {
        ctx.patch({...ctx.data, draft, _errors: null, _error: sentence(err)});
      }
    });
  });
}
