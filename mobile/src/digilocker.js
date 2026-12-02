// Consent confirmation is a retrieval trigger, never a client-side verification.
import {expectExternal} from './appLock.js';   // quick-fixes item 14: hand-offs that must not re-lock
import * as dates from './dates.js';  // bgv-results: one date format everywhere (en-IN, IST)
import { Browser } from '@capacitor/browser';
export const RESTORED = 'The service is available again. You can start a new DigiLocker link.';
export const CANCELLED = 'You cancelled DigiLocker. Try again when ready.';
let returnListener = null;
// bgv-results 6c: the return link (dhashu://verify/digilocker) and the in-app browser closing are the
// same event for the member. Whichever comes first handles it; the other is dropped.
export async function markReturned() { const l = returnListener; returnListener = null; try { await l?.remove(); } catch { /* already gone */ } }
export async function load(session) {
  return session.get('/api/v1/verification/digilocker');
}
export function render(data, safe, compact=false) {
  // speed-verify Part B: never a blank step (the sequence still says "connect DigiLocker").
  if (!data?.enabled) return '<section class="card"><h2>Connect DigiLocker</h2><p>Aadhaar verification is not open yet. We will show it here as soon as it is available.</p></section>';
  const s = data.session;
  const labels = {creating:'Creating your consent link', awaiting_consent:'Complete DigiLocker consent',
    retrieving:'Retrieving your details', pending:'DigiLocker is still processing your consent',
    complete:'Details received from DigiLocker', expired:'Your consent link has expired',
    not_confirmed:'DigiLocker was cancelled or not finished. This does not mean your identity failed. You can try again now.',
    needs_review:'Your result needs review. Contact support.', unavailable:'Aadhaar could not be verified right now. Please try again later.',
    outcome_unknown:'The provider response could not be confirmed. Contact support before starting again.'};
  // The server's own words for this outcome (catalogue messages from signzy/errors.py), never provider text.
  // digilocker-stuck: a Signzy pause that has since been resolved is not the member's problem any more.
  // The old pause text is not shown; a plain line and the normal "Try again" button are.
  const restored = !!(s && s.service_restored && s.can_restart);
  const said = restored ? RESTORED : s && s.state !== 'complete' && s.message ? s.message : '';
  const label = s ? (said || labels[s.state] || '') : '';
  const retryAt = s?.cooling_down && s.state !== 'complete' && s.cooldown_until ? dates.dateTime(s.cooldown_until) : '';
  return `<section class="card"><h2>Connect DigiLocker</h2>
    ${data.provider_issue?.user_message ? `<p class="notice" role="status">${safe(data.provider_issue.user_message)}</p>` : ''}
    ${label && s.state !== 'complete' ? `<p class="verify-state is-${restored?'restored':safe(s.state)}" role="status">${safe(label)}</p>` : ''}
    ${Number.isInteger(data.attempts_left)&&s&&s.state!=='complete'?`<p class="hint">${safe(data.attempts_left)} of ${safe(data.daily_link_limit||5)} DigiLocker tries left today.</p>`:''}
    ${compact?'<p>Aadhaar is required. PAN is required for employment screening; salaried employment checks use PAN.</p><p class="hint">Enter Aadhaar and OTP only on DigiLocker.</p>':'<p>Share Aadhaar details and available PAN records. Enter Aadhaar and OTP only on DigiLocker. If you have Aadhaar but no DigiLocker account, set one up in DigiLocker first. If you do not have Aadhaar, contact support; installing DigiLocker does not issue Aadhaar.</p>'}
    ${!s || s.state==='expired' || s.can_request_photo || s.can_restart ? `<form id="digilocker-start"><label><input type="checkbox" name="consent" required> ${compact?'I agree to share Aadhaar details and available PAN records.':safe(data.consent_text)}</label>${compact?`<details><summary>Sharing details</summary><p>${safe(data.consent_text)}</p></details>`:''}<button class="primary" type="submit">${s?.can_request_photo?'Create a new document-sharing link':s?.can_restart?'Try again':'Create DigiLocker link'}</button></form>` : s.recovery_required ? `<p role="status">This check was interrupted. Your progress is saved. Contact support before starting another request.</p>` : ''}
    ${s?.consent_url?`<button type="button" id="digilocker-open" class="primary">Open DigiLocker to complete OTP and consent</button>
      <p>Complete OTP and sharing in DigiLocker. When you tap Allow or Cancel, DigiLocker brings you back here and this step updates on its own.</p>
      <p class="hint">Not brought back? Confirm below once you have finished. Each link allows one retrieval.</p>
      <form id="digilocker-complete"><label><input type="checkbox" name="completed" required> I completed DigiLocker OTP and consent for this link.</label><button class="primary" type="submit">Retrieve my details</button></form>`:''}
    ${s?.identity?`<dl><dt>Name</dt><dd>${safe(s.identity.name)}</dd><dt>Age</dt><dd>${safe(s.identity.age)} · Verified from Aadhaar</dd><dt>Document address</dt><dd>${safe(s.identity.document_address)}</dd></dl>
      <p class="hint">Your date of birth stays private; only your age is shown. The document address does not confirm your current residence.</p>`:''}
    ${s?.state==='complete'?`<p>Document photo: ${s.reference_photo_available?'reference received securely':'not available from this consent session'}. Liveness and face comparison are separate checks.</p>`:''}
    ${retryAt ? `<p role="status">No further retrieval will be sent for this link. Cooldown ends: ${safe(retryAt)}. You can start again after that time.</p>` : ''}
    ${s?.recovery_required ? `<p class="hint">Our team has been told about this. Write to us if you would like help: <a href="mailto:hello@dhashu.com">hello@dhashu.com</a>.</p>` : ''}
    ${compact?'':'<button type="button" id="digilocker-refresh" class="secondary">Refresh DigiLocker status</button>'}</section>`;
}
export function bind(root, {session, run, data, patch, onReturn}) {
  // Keep an idempotency key across a failed network response while this form remains mounted.
  const form=root.querySelector('#digilocker-start');
  root.querySelector('#digilocker-open')?.addEventListener('click',()=>run(async()=>{
    const url=new URL(data.session.consent_url);
    if (url.protocol!=='https:' || !['api.digitallocker.gov.in','digilocker.meripehchaan.gov.in','digilocker.signzy.tech'].includes(url.hostname)) throw new Error('Invalid DigiLocker link. Refresh and contact support.');
    await markReturned();
    returnListener = await Browser.addListener('browserFinished', () => {
      markReturned();
      run(async () => { await onReturn?.(); });
    });
    expectExternal('digilocker');
    await Browser.open({url:url.href});
  }));
  let id=crypto.randomUUID();
  form?.addEventListener('submit',event=>{
    event.preventDefault();
    run(async()=>await patch(await session.post('/api/v1/verification/digilocker/sessions',{
      request_id:id, consent:form.elements.consent.checked, consent_version:data.consent_version})));
  });
  const complete=root.querySelector('#digilocker-complete');
  complete?.addEventListener('submit',event=>{
    event.preventDefault();
    run(async()=>await patch(await session.post(`/api/v1/verification/digilocker/sessions/${data.session.id}/complete`,{
      consent_completed:complete.elements.completed.checked})));
  });
  root.querySelector('#digilocker-refresh')?.addEventListener('click',()=>run(async()=>await patch(await load(session))));
}
