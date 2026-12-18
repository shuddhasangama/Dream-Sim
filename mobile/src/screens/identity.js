import {syncChoices} from '../ui/choices.js';
import {skeleton} from '../ui/skeleton.js';   // dec3 item 4: skeletons, never a bare "Loading…"
import {expectExternal} from '../appLock.js';   // quick-fixes item 14: hand-offs that must not re-lock
import { Camera, CameraDirection, CameraResultType, CameraSource } from '@capacitor/camera';
import { Capacitor, registerPlugin } from '@capacitor/core';
import { ensureCamera, openAppSettings } from '../ui/permissions.js';

// e2e-flow 10: on a phone, explain before asking for the camera; denied -> phone Settings.
export const cameraPermission = () => Capacitor.isNativePlatform()
  ? ensureCamera(Camera, {openSettings: () => openAppSettings(registerPlugin('AppSettings'))}) : Promise.resolve(true);

export const captureOptions = {
  source: CameraSource.Camera, direction: CameraDirection.Front,
  resultType: CameraResultType.DataUrl, quality: 80, width: 1200, height: 1200,
  allowEditing: false, saveToGallery: false, correctOrientation: true, webUseInput: true,
};

const labels = {not_captured:'Not captured', captured:'Photo captured — identity verification pending',
  submitted:'Awaiting provider review', verified:'Identity check approved',
  rejected:'Provider could not approve this image', expired:'A new check is needed', deleted:'Image deleted'};

export async function load(session) { return session.get('/api/v1/identity-capture'); }

function agreementMatch(check, safe) {
  const states = {
    past_week: 'This rehearsal week has ended. Go back to your date plan and select “Close this plan and try again” to choose a new date.',
    pending: 'Signzy is comparing your photo. This screen will update automatically.',
    matched: 'Your photos matched. You can finish this agreement.',
    mismatch: 'The photos did not match. Delete the saved image below and take a clear new photo, or email hello@dhashu.com.',
    missing_reference: 'Your DigiLocker portrait is missing or expired. Contact hello@dhashu.com to renew it. Retaking this photo alone will not help.',
    paused: 'Signzy is temporarily unavailable. Refresh status later.',
    review: 'We could not confirm a match. Email hello@dhashu.com for help. Your signature is saved.',
  };
  return `<section aria-label="Signzy face comparison"><h3>Compare with Signzy</h3>
    ${check.sandbox ? '<p>Signzy test environment. This comparison is for this test agreement only.</p>' : ''}
    ${check.state === 'ready' ? `<form id="compare-face">
      <label class="checkbox-row"><input required type="checkbox" name="compare"> ${safe(check.consent_text)}</label>
      <button type="submit" class="primary" disabled>Compare and finish</button></form>`
      : `<p role="status" id="compare-progress">${safe(states[check.state] || states.review)}</p>`}
    </section>`;
}

export function panel(data, safe) {
  if (!data?.enabled) return '<p>Identity-image capture is not enabled yet.</p>';
  const canCapture = ['not_captured','deleted','rejected','expired'].includes(data.status);
  return `<section class="card"><h2>Face photo</h2>
    <p role="status">${safe(data.agreement_match ? 'Photo captured' : data.test_approved ? 'Capture complete — approved for testing' : labels[data.status] || 'Check status')}</p>
    <p>Private photo for your identity check. Capturing a photo does not complete BGV.</p>
    <p>BGV: ${safe(({verified:'Completed',pending:'Pending',processing:'Processing',declared:'Not yet verified',rejected:'Review required'})[data.bgv_status] || 'Status not confirmed')}</p>
    ${data.agreement_scope?`<p>This agreement: ${data.agreement_identity_complete?'Identity step recorded':'Identity step not yet recorded'}. Your signature and this step belong to this agreement only.</p>`:''}
    ${canCapture ? `<p>Face the camera in good light. Keep your full face visible.</p>
      <button id="identity-camera" type="button">Take a face photo</button>
      <img id="identity-preview" class="profile-portrait" hidden alt="Review your identity image before uploading">
      <p id="identity-note" role="status"></p>
      <form id="identity-form"><label class="checkbox-row"><input type="checkbox" name="consent" required disabled> I agree to store this photo for BGV review.</label><details><summary>How your photo is used</summary><p>${safe(data.consent_text)}</p></details>
      <button id="identity-upload" class="primary" type="submit" disabled>Save private image</button></form>` : ''}
    ${data.test_approved ? '<p>You can continue testing now. BGV authentication is still pending.</p>' : ''}
    ${data.agreement_match ? agreementMatch(data.agreement_match, safe) : data.status === 'captured' && !data.test_approved ? '<p>Your image has not been sent automatically. DhaShu must submit it to the verification provider.</p>' : ''}
    ${data.verified ? '<p>Your approved check can be reused for later agreements while it remains valid. Each agreement still needs your own signature.</p>' : ''}
    ${!data.agreement_match && data.verification?.available?`<p>Verification simulator — no image is sent and no real identity approval is granted.</p><button type="button" id="identity-simulate">Test liveness and face-match flow</button>`:''}
    ${data.verification?.latest?`<p role="status">Simulated result: ${safe(data.verification.latest.state.replaceAll('_',' '))} · ${safe(data.verification.latest.reason.replaceAll('_',' '))}. Not a real verification.</p>`:''}
    <button id="identity-refresh" type="button">Refresh status</button>
    ${data.capture_id && data.status !== 'deleted' ? `<details><summary>Delete identity image</summary>
      <p>This removes DhaShu’s stored image and stops reuse of this check. It does not erase existing agreements or recall provider exports.</p>
      <button id="identity-delete" type="button">Delete my identity image</button></details>` : ''}
    </section>`;
}

export function render({data,safe}) {
  return '<section class="intro"><h1>Identity check</h1></section>' + (data ? panel(data,safe) : skeleton('default'));
}

// A camera callback can arrive on either side of resume. Replace the draft
// on navigation, sign-out or a changed capture, invalidating late callbacks.
export function createDraft() {
  let visit, member, draft;
  return {
    visit(next, user) {
      if (!next || next !== visit || member !== user) draft = null;
      visit = next;
      member = user;
    },
    pending: () => !!(draft?.taking || draft?.image),
    clear() { draft = null; },
    forCapture(data) {
      const key = JSON.stringify([data.capture_id, data.status, data.consent_version]);
      if (draft?.key !== key) {
        const state = {key, current: () => draft === state};
        draft = state;
      }
      return draft;
    },
  };
}

async function reviewable(url) {
  if (!/^data:image\/(jpeg|png|webp);base64,/.test(url || '') || url.length > 2_800_000) return false;
  const image = new Image();
  return new Promise(resolve => {
    image.onload = () => resolve(Math.min(image.naturalWidth, image.naturalHeight) >= 160);
    image.onerror = () => resolve(false);
    image.src = url;
  });
}

function bindCapture(root, {session, run, busy, identityDraft = createDraft()}, data, reload, takePhoto, permit) {
  const form = root.querySelector('#identity-form');
  if (!form) { identityDraft.clear(); return; }
  const draft = identityDraft.forCapture(data);
  const button = root.querySelector('#identity-camera');
  const preview = root.querySelector('#identity-preview');
  const consent = form.elements.consent;
  const save = root.querySelector('#identity-upload');
  // Rebind to the newest screen on each render. Never insert a photo into
  // the privacy cover, another agreement, or a different member's screen.
  draft.paint = () => {
    if (!form.isConnected || !draft.current()) return;
    const locked = busy || draft.taking || draft.saving;
    button.disabled = !!locked;
    button.textContent = draft.image ? 'Retake photo' : 'Take a face photo';
    if (draft.image && preview.src !== draft.image) preview.src = draft.image;
    if (!draft.image) preview.removeAttribute('src');
    preview.hidden = !draft.image;
    consent.checked = !!draft.consent;
    consent.disabled = !draft.image || !!locked;
    save.disabled = consent.disabled || !draft.consent;
    root.querySelector('#identity-note').textContent = draft.note || '';
    syncChoices(form);
  };
  draft.paint();
  consent.addEventListener('change', () => {
    draft.consent = consent.checked && !!draft.image;
    draft.paint();
  });
  button.addEventListener('click', async () => {
    if (draft.taking || draft.saving || !draft.current()) return;
    draft.taking = true;
    draft.note = 'Waiting for the camera…';
    draft.paint();
    try {
      if (!(await permit())) { draft.note = 'Camera access is needed. Nothing was uploaded.'; return; }
      if (!draft.current()) return;
      const image = await takePhoto();
      if (!draft.current()) return;
      if (!(await reviewable(image?.dataUrl))) {
        draft.note = 'Could not display this photo. Please retake it. Nothing was uploaded.';
        return;
      }
      if (!draft.current()) return;
      draft.image = image.dataUrl;
      draft.consent = false;
      draft.note = 'Review your photo, then consent and save. Nothing has been uploaded yet.';
    } catch {
      draft.note = 'No new photo received. Please try again. Nothing was uploaded.';
    } finally {
      draft.taking = false;
      draft.paint();
    }
  });
  form.addEventListener('submit', e => {
    e.preventDefault();
    if (!draft.current() || !draft.image || !draft.consent || !consent.checked || save.disabled) return;
    run(async () => {
      draft.saving = true;
      draft.paint();
      try {
        await session.post('/api/v1/identity-capture', {image:draft.image, consent:true, consent_version:data.consent_version});
        if (!draft.current()) return;
        draft.image = null;
        draft.consent = false;
        draft.note = 'Photo saved. Refresh status to check progress.';
        await reload();
      } catch (error) {
        if (draft.image) draft.note = 'Upload not confirmed. Refresh status before trying again.';
        throw error;
      } finally {
        draft.saving = false;
        draft.paint();
      }
    });
  });
}

export function bindPanel(root, ctx, data, reload, takePhoto = () => (expectExternal('picker'), Camera.getPhoto(captureOptions)), permit = cameraPermission) {
  const {session, run} = ctx;
  let verificationRequestId=null;
  root.querySelector('#identity-simulate')?.addEventListener('click',()=>run(async()=>{
    verificationRequestId ||= crypto.randomUUID();
    await session.post('/api/v1/identity-capture/verification/simulate',{request_id:verificationRequestId});
    await reload();
  }));
  bindCapture(root, ctx, data, reload, takePhoto, permit);
  root.querySelector('#identity-refresh')?.addEventListener('click',()=>run(reload));
  root.querySelector('#identity-delete')?.addEventListener('click',()=>run(async()=>{
    await session.delete('/api/v1/identity-capture');await reload();
  }));
}

export function bind(root,ctx) { bindPanel(root,ctx,ctx.data,async()=>ctx.patch(await load(ctx.session))); }
