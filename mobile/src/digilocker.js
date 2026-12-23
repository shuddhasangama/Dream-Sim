// Consent confirmation is a retrieval trigger, never a client-side verification.
import {expectExternal} from './appLock.js';   // quick-fixes item 14: hand-offs that must not re-lock
import {confirmAction} from './ui/confirmSheet.js';
import * as dates from './dates.js';  // bgv-results: one date format everywhere (en-IN, IST)
import { Browser } from '@capacitor/browser';
import { Capacitor, registerPlugin } from '@capacitor/core';
export const RESTORED = 'The service is available again. You can start a new DigiLocker link.';
export const CANCELLED = 'You cancelled DigiLocker. Try again when ready.';
export const UNFINISHED = "DigiLocker wasn't finished. Try again.";
// Fix 8: back before finishing DigiLocker setup (first-time users create their DigiLocker account first).
export const SETUP = 'Finish setting up DigiLocker and sharing your Aadhaar there, then tap Continue.';
// Help behind the info icon: the Aadhaar OTP goes to an old number. Fixed text; it changes nothing in the flow.
export const OTP_HELP = {title: 'Not getting the OTP? / OTP going to an old number?', confirm: 'Close', cancel: false,
  html: `<p>The OTP is sent to the mobile number <strong>linked to your Aadhaar</strong>, not to the number you use in this app.</p>
    <p>If it's going to an old or inactive number, your DigiLocker account is tied to that old number. To fix it:</p>
    <ol><li>Open the <strong>DigiLocker app</strong> (or digilocker.gov.in).</li>
      <li><strong>Create a new DigiLocker account</strong> using your <strong>current Aadhaar-linked mobile number</strong>.</li>
      <li>Come back here and tap <strong>Verify</strong> again — the OTP will now come to your new number.</li></ol>
    <p>Still stuck? Your Aadhaar-linked mobile may be outdated — update it at any <strong>Aadhaar Seva Kendra</strong> (post office / bank), then try again.</p>`};
export const CONFIRM_MS = 20000;   // the screen never waits longer than this for the retrieval answer
export const SLOW_RETRIEVE_MS = 90000;
export const notFinished = (e) => e?.code === 'digilocker_not_finished';
// Ask the server to fetch the result for this link. Idempotent on the server (one call per link at a time; a quick
// repeat is answered without calling DigiLocker). Rejects with 'digilocker_timeout' after CONFIRM_MS.
export function confirm(session, id, ms = CONFIRM_MS) {
  let timer;
  const call = session.post(`/api/v1/verification/digilocker/sessions/${encodeURIComponent(id)}/complete`, {consent_completed: true});
  return Promise.race([call, new Promise((_, reject) => { timer = setTimeout(() => reject(new Error('digilocker_timeout')), ms); })]).finally(() => clearTimeout(timer));
}
// dec3 (P0): which consent link the member opened, so coming back to the app WITHOUT the return link
// (app switcher, the app was closed meanwhile) still fetches the result once. Session id only.
const OPENED = 'dhashu.digilockerOpened';
export function openedSession() { try { return globalThis.localStorage?.getItem(OPENED) || null; } catch { return null; } }
export function clearOpened() { try { globalThis.localStorage?.removeItem(OPENED); } catch { /* private mode */ } }
function markOpened(id) { try { globalThis.localStorage?.setItem(OPENED, String(id)); } catch { /* private mode */ } }
let returnListener = null;
// Android: our ConsentTab loads the page again by itself when its first load fails. Elsewhere the normal in-app
// browser is used: it does not say whether a page failed.
const consentTab = Capacitor.getPlatform() === 'android' ? registerPlugin('ConsentTab') : Browser;
const OPEN_AGAIN_MS = [400, 1200];
export async function openLink(url, tab = consentTab, pause = (ms) => new Promise((done) => setTimeout(done, ms))) {
  for (let i = 0; ; i++) {
    try { return await tab.open({url}); }
    catch (error) {
      if (i >= OPEN_AGAIN_MS.length) throw error;
      await pause(OPEN_AGAIN_MS[i]);
    }
  }
}
// bgv-results 6c: the return link (dhashu://verify/digilocker) and the in-app browser closing are the
// same event for the member. Whichever comes first handles it; the other is dropped.
export async function markReturned() { const l = returnListener; returnListener = null; try { await l?.remove(); } catch { /* already gone */ } }
export async function load(session) {
  return session.get('/api/v1/verification/digilocker');
}
// dec3 (P0): the member already agreed to this consent version for the link they left unfinished:
// one tap starts a fresh link (the agreement text stays one tap away). A first link keeps the checkbox.
// dec3 phone fixes A4: the server's member_state 'retry' + can_restart (a member-scoped failure) is also one tap.
// Fix 8: never an endless "Getting your details…": past SLOW_RETRIEVE_MS the skeleton gives way to a plain line.
function slowWork(s, at = Date.now()) {
  const t = Date.parse(s?.updated_at || '');
  return Number.isFinite(t) && at - t > SLOW_RETRIEVE_MS;
}
const retryOnly = (s, data = {}) => !!s && !s.consent_changed && !!s.can_restart && !s.can_request_photo && (!!s.unfinished || s.state === 'not_confirmed' || (data.member_state === 'retry' && !!data.can_restart));
export function render(data, safe, compact=false) {
  // speed-verify Part B: never a blank step (the sequence still says "connect DigiLocker").
  if (!data?.enabled) return '<section class="card"><h2>Connect DigiLocker</h2><p>Aadhaar verification is not open yet. We will show it here as soon as it is available.</p></section>';
  const s = data.session;
  if (s?.error_code === 'underage') {
    return `<section class="card"><h2>DigiLocker</h2><p role="alert">${safe(data.user_message || s.message || 'You must be 18 or older to use DhaShu.')}</p></section>`;
  }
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
  // next-fixes item 5 (owner, 2 Dec): "Verification is temporarily unavailable. Please try again later." showed twice
  // (the provider pause notice in red AND the session's own message in bold, the same sentence). ONE calm status
  // block now: each distinct sentence once, then when the member can try again and how many tries are left.
  const stateLine = label && s.state !== 'complete' ? label : '';
  const issue = data.provider_issue?.user_message || '';
  // dec3 phone fixes A4 (owner, 3 Dec): when the server gives the member's one line (user_message with member_state),
  // that line is the whole status: a member-scoped failure is calm with Try again, a real pause says it continues by
  // itself, and "not available" / "waiting for our team" never shows for an ordinary failure.
  const own = data.member_state && data.user_message && !['done', 'start', 'action'].includes(data.member_state) && s?.state !== 'complete' ? data.user_message : '';
  const lines = own ? [own] : [...new Set([stateLine, issue].filter(Boolean))];
  const tries = Number.isInteger(data.attempts_left) && s && s.state !== 'complete' ? `${data.attempts_left} of ${data.daily_link_limit || 5} DigiLocker tries left today.` : '';
  // 4 Dec (owner): with a usable link, "Continue in DigiLocker" is the ONE primary button; starting again
  // with a new link moves under it, behind "Link not working?" (the same form, the same agreement).
  // Without a link, the Create / Try again button stays the primary action, exactly as before.
  const link = !!s?.consent_url;
  const setup = link && !!s?.setup_pending;   // Fix 8: same link, same step; Continue checks again
  const start = retryOnly(s, data) ? `<form id="digilocker-start" data-retry="1"><button class="${link?'secondary':'primary'}" type="submit">${link?'Start again with a new link':'Try again'}</button>
      <details class="dl-consent-again"><summary>Tapping ${link?'Start again':'Try again'} repeats your agreement</summary><p>${safe(data.consent_text)}</p></details></form>`
    : !s || s.state==='expired' || s.can_request_photo || s.can_restart ? `<form id="digilocker-start"><label><input type="checkbox" name="consent" required> ${compact?(data.consent_version==='digilocker-screening-v4'?'I agree to share my Aadhaar details and photo and update my profile gender from Aadhaar.':'I agree to share my Aadhaar details and photo.'):safe(data.consent_text)}</label>${compact?`<details><summary>Sharing details</summary><p>${safe(data.consent_text)}</p></details>`:''}<button class="${link?'secondary':'primary'}" type="submit">${s?.can_request_photo?'Create a new document-sharing link':s?.can_restart?'Try again':'Create DigiLocker link'}</button></form>` : s.recovery_required ? `<p role="status">This check was interrupted. Your progress is saved. Contact support before starting another request.</p>` : '';
  const open = setup ? `<button type="button" id="digilocker-continue" class="primary">Continue</button>
      <button type="button" id="digilocker-open" class="secondary">Open DigiLocker again</button>
      <p class="hint">No DigiLocker account yet? Create it in DigiLocker (it can take a few minutes), share your Aadhaar there, then come back and tap Continue. Your place here is kept.</p><p id="digilocker-note" role="status"></p>`
    : link ? `<button type="button" id="digilocker-open" class="primary">Continue in DigiLocker</button>
      <p>Finish OTP and sharing in DigiLocker. If the app doesn’t reopen, return here to continue.</p><p id="digilocker-note" role="status"></p>` : '';
  const actions = link && start.startsWith('<form') ? `${open}
    <details class="dl-restart"><summary>Link not working?</summary>${start}</details>` : `${start}
    ${open}`;
  const calm = lines.length ? `<div class="dl-status is-${restored ? 'restored' : safe(s?.state || 'paused')}" role="status">${lines.map((t) => `<p class="dl-status-text">${safe(t)}</p>`).join('')}${retryAt ? `<p class="dl-status-when">Cooldown ends: ${safe(retryAt)}. You can start again after that time.</p>` : ''}${tries ? `<p class="hint">${safe(tries)}</p>` : ''}</div>`
    : `${retryAt ? `<p role="status">Cooldown ends: ${safe(retryAt)}. You can start again after that time.</p>` : ''}${tries ? `<p class="hint">${safe(tries)}</p>` : ''}`;
  return `<section class="card"><div class="verify-card-head"><h2>Connect DigiLocker</h2><button type="button" id="digilocker-help" class="chevron-btn" aria-haspopup="dialog" aria-label="Help: not getting the OTP"><i class="icon-slot" data-icon="info" aria-hidden="true"></i></button></div>
    ${calm}
    ${compact?'<p>Aadhaar is required for this link.</p><p class="hint">Enter Aadhaar and OTP only on DigiLocker.</p>':'<p>Share your Aadhaar details and photo. Enter Aadhaar and OTP only on DigiLocker. If you have Aadhaar but no DigiLocker account, set one up in DigiLocker first. If you do not have Aadhaar, contact support; installing DigiLocker does not issue Aadhaar.</p>'}
    ${actions}
    ${['creating','retrieving'].includes(s?.state)&&!s.recovery_required?(slowWork(s)?`<p class="dl-receiving-text" role="status">This is taking longer than usual. We keep checking by ourselves; you can leave this screen and come back.</p>`:`<div class="dl-receiving" role="status" aria-live="polite"><p class="dl-receiving-text">${s.state==='creating'?'Preparing your DigiLocker link…':'Getting your details from DigiLocker…'}</p><span class="sk sk-line" style="width:70%"></span><span class="sk sk-line" style="width:55%"></span><span class="sk sk-line" style="width:80%"></span></div>`):''}
    ${s?.identity&&!compact?`<dl><dt>Name</dt><dd>${safe(s.identity.name)}</dd><dt>Age</dt><dd>${safe(s.identity.age)} · Verified from Aadhaar</dd><dt>Document address</dt><dd>${safe(s.identity.document_address)}</dd></dl>
      <p class="hint">Your date of birth stays private; only your age is shown. The document address does not confirm your current residence.</p>`:''}
    ${s?.state==='complete'?`<p>Document photo: ${s.reference_photo_available?'reference received securely':'not available from this consent session'}. Liveness and face comparison are separate checks.</p>`:''}
    ${s?.recovery_required ? `<p class="hint">Our team has been told about this. Write to us if you would like help: <a href="mailto:hello@dhashu.com">hello@dhashu.com</a>.</p>` : ''}
    ${compact?'':'<button type="button" id="digilocker-refresh" class="secondary">Refresh DigiLocker status</button>'}</section>`;
}
export function bind(root, {session, run, data, patch, onReturn}) {
  // Keep an idempotency key across a failed network response while this form remains mounted.
  const form=root.querySelector('#digilocker-start');
  root.querySelector('#digilocker-help')?.addEventListener('click',()=>confirmAction(OTP_HELP));
  root.querySelector('#digilocker-open')?.addEventListener('click',()=>run(async()=>{
    const url=new URL(data.session.consent_url);
    if (url.protocol!=='https:' || !['api.digitallocker.gov.in','digilocker.meripehchaan.gov.in','digilocker.signzy.tech'].includes(url.hostname)) throw new Error('Invalid DigiLocker link. Refresh and contact support.');
    const note=globalThis.document?.querySelector('#digilocker-note');
    if(note)note.innerHTML='<span class="bgv-progress-dot" aria-hidden="true"></span> Opening DigiLocker… usually a few seconds.';
    await markReturned();
    markOpened(data.session.id);
    returnListener = await consentTab.addListener('browserFinished', () => {
      markReturned();
      run(async () => { await onReturn?.(); });
    });
    expectExternal('digilocker');
    try{await openLink(url.href);}
    catch(error){clearOpened();await markReturned();throw error;}   // it never opened: nothing to fetch on the way back
  }));
  // Fix 8: Continue after finishing DigiLocker setup. A "not finished yet" answer just refreshes the step (same
  // link); a slow answer never freezes the screen (the status poll picks the result up).
  root.querySelector('#digilocker-continue')?.addEventListener('click',()=>run(async()=>{
    const note=globalThis.document?.querySelector('#digilocker-note');
    if(note)note.innerHTML='<span class="bgv-progress-dot" aria-hidden="true"></span> Checking with DigiLocker…';
    clearOpened();
    try{await confirm(session,data.session.id);}
    catch(error){
      if(error?.status===401)throw error;
      if(!notFinished(error)&&error?.message!=='digilocker_timeout')throw error;
    }
    await patch(await load(session));
  }));
  let id=crypto.randomUUID();
  form?.addEventListener('submit',event=>{
    event.preventDefault();
    // dec3 (P0): Try again / Start again is the member's tap beside the same agreement (data-retry).
    const consent=form.dataset?.retry==='1'?true:form.elements.consent.checked;
    run(async()=>{clearOpened();await patch(await session.post('/api/v1/verification/digilocker/sessions',{
      request_id:id, consent, consent_version:data.consent_version}));});
  });
  root.querySelector('#digilocker-refresh')?.addEventListener('click',()=>run(async()=>await patch(await load(session))));
}
