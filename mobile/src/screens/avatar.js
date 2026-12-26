import {expectExternal} from '../appLock.js';   // quick-fixes item 14: hand-offs that must not re-lock
import * as faceMatch from '../faceMatch.js';
import {Camera} from '@capacitor/camera';
import {captureOptions, cameraPermission} from './identity.js';
import * as cropper from '../ui/photoCrop.js';
import {openAvatarSheet} from './settings.js';
export const generating = data => ['queued','submitting'].includes(data?.state);
export function refreshDelay(data, now = Date.now()) {
 const start = Date.parse(data?.generation_started_at);
 return generating(data) ? Math.max(0, Math.min(30000, 30000 - (now - (Number.isFinite(start) ? start : now)))) : 0;
}
export async function load(session){
 const [avatar]=await Promise.allSettled([session.get('/api/v1/profile/avatar')]);
 // A member who has an avatar only views it here: the live face check is neither read nor shown.
 if(avatar.value?.avatar?.photo)return avatar.value;
 const [face]=await Promise.allSettled([faceMatch.load(session)]);
 // Kept session (session.js keptSession): this panel is unavailable, the member stays signed in.
 if(avatar.status==='rejected'&&avatar.reason?.sessionKept)return {enabled:false,state:'unavailable',message:avatar.reason.message,face:face.status==='fulfilled'?face.value:null,_faceError:face.status==='rejected'};
 if(avatar.status==='rejected')throw avatar.reason;
 if(face.status==='rejected'&&face.reason?.status===401)throw face.reason;
 return {...avatar.value,...(avatar.value.verified_selfie_preview?{_stagedSelfie:avatar.value.verified_selfie_preview,_cameraNote:'Your Signzy selfie is ready. Review it before consenting to avatar generation.'}:{}),face:face.status==='fulfilled'?face.value:null,_faceError:face.status==='rejected'};
}
export function statusText(data){if(data.regenerating)return 'Your current avatar stays on your profile. Review the new options in Settings.';return ({not_started:'Capture your latest selfie to begin.',draft:'Review your selfie and consent to continue.',queued:'Your two avatars are queued.',submitting:'Generating your two avatars…',ready:'Choose your avatar.',accepted:'Your avatar is on your profile.',unknown:'Generation could not be confirmed. Contact support; another run is blocked.',deleted:'Images removed. Your generation allowance is unchanged.',expired:'Your private images have expired.'})[data.state]||data.message||'Check your avatar status.';}

// The avatar page for a member who already has one: the picture and the way to change it. No camera, no face check.
function viewing(data,safe,busy){
 return `<section class="intro"><h1>Your avatar</h1><p>Visible on your profile and to matches.</p></section><section class="card avatar-flow">
 <img class="profile-portrait" src="${safe(data.avatar.photo)}" alt="Your selected avatar"><p role="status">${safe(data._requestNote||statusText(data))}</p>
 ${data.can_manage_avatar?`<button type="button" id="avatar-manage" class="primary" ${busy?'disabled':''}>${data.regenerating?'See new options':data.can_regenerate?'Change avatar':'Manage avatar'}</button>`:''}</section>`;
}
export function render({data,safe,busy,embedded=false}){
 if(!data)return '<section class="card">Loading avatar…</section>';
 if(!embedded&&data.avatar?.photo)return viewing(data,safe,busy);
 return `${embedded?'':'<section class="intro"><h1>Your avatar</h1><p>One selfie. Two choices. One generation run.</p></section>'}<section class="card avatar-flow"><p role="status">${safe(data._requestNote||statusText(data))}</p>
 ${!data.enabled?'<p>Avatar generation is being configured.</p>':''}
 ${data.can_capture&&!['queued','submitting','ready','accepted'].includes(data.state)?`${embedded&&data.verified_selfie_preview?'<p class="hint">Your live-capture selfie is ready.</p>':`<button type="button" id="avatar-camera" ${busy?'disabled':''}>${data._stagedSelfie?'Retake selfie':'Capture latest selfie'}</button>`}${data._stagedSelfie?'':'<div class="photo-placeholder" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><circle cx="12" cy="9" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/></svg></div>'}<img id="avatar-selfie" class="profile-portrait" ${data._stagedSelfie?`src="${safe(data._stagedSelfie)}"`:'hidden'} alt="Review your private selfie"><p id="avatar-note" role="status">${safe(data._cameraNote||'')}</p>
 ${data._stagedSelfie?`<label class="checkbox-row"><input id="avatar-consent" type="checkbox" ${data._avatarConsent?'checked':''} ${busy?'disabled':''}> I agree to send this selfie to OpenAI to generate two avatars.</label><details><summary>How your photo is used</summary><p>${safe(data.consent_text)}</p></details>`:''}
 <button type="button" id="avatar-generate" class="primary" ${data._stagedSelfie&&data._avatarConsent?'':'hidden'} ${busy?'disabled':''}>Generate 2 avatars</button><p class="hint">GPT Image 2 · Low quality</p>`:''}
 ${!data._stagedSelfie&&data.can_generate?'<p>Your latest saved selfie is ready. Capture it again to review it before generation.</p>':''}
 <div class="avatar-options">${(data.state==='ready'&&!data.avatar?.photo?data.options||[]:[]).map((src,i)=>`<div><img src="${safe(src)}" alt="Avatar option ${i+1}"><button type="button" data-avatar-accept="${i}">${data.selected===i?'Selected':'Choose avatar '+(i+1)}</button></div>`).join('')}</div>
 ${data.avatar?.photo?`<h2>Your selected avatar</h2><img class="profile-portrait" src="${safe(data.avatar.photo)}" alt="Your selected avatar"><p>Visible on your profile and to matches</p>`:''}
 ${embedded&&!generating(data)?'':`<button type="button" id="avatar-refresh" ${refreshDelay(data)?'hidden':''} class="secondary" ${busy?'disabled':''}>${busy?'Checking…':'Refresh status'}</button>`}
</section>${embedded||data.state==='unavailable'?'':`<details class="card"><summary>Face verification · ${safe(data.face?.state==='matched'?'Matched':'Pending')}</summary>${data._faceError?'<p>Face status unavailable. Refresh to try again.</p>':faceMatch.render(data.face,safe)}</details>`}`;
}
export function captureError(error){
 const text=String(error?.message||error||'').toLowerCase();
 if(text.includes('cancel'))return 'Capture cancelled. No photo was uploaded.';
 if(text.includes('permission')||text.includes('denied')||text.includes('access'))return 'Camera permission is blocked. Enable Camera access for DhaShu in your iPhone settings, then try again.';
 if(text.includes('not implemented')||text.includes('unavailable'))return 'Camera capture is unavailable. Close and reopen the app, then try again.';
 if(text.includes('large'))return 'The photo is too large. Retake your selfie and try again.';
 return 'The camera did not return a usable photo. Try capturing again. Nothing was uploaded.';
}
// ui-ux 17: a newly captured photo goes through a square crop + zoom step before it is
// staged; only the cropped result is uploaded, and the existing size limit still applies.
export function bind(root,{session,run,patch,data,navigateTo,embedded=false},takePhoto=options=>(expectExternal('picker'),Camera.getPhoto(options)),crop=src=>cropper.open(src),permit=cameraPermission){
 root.querySelector('#avatar-manage')?.addEventListener('click',()=>{openAvatarSheet();navigateTo('settings');});
 let staged=data?._stagedSelfie||null;
 const refresh=async()=>{
  try{
   const next=await load(session);
   patch({...next,...(next.can_capture&&staged?{_stagedSelfie:staged,_avatarConsent:!!data._avatarConsent}:{}),_requestNote:'Status updated. '+statusText(next)});
  }catch(error){if(error?.status===401)throw error;patch({...data,_requestNote:'Status could not be refreshed. Check your connection and try again.'});}
 };
 if(!embedded)faceMatch.bind(root,{session,run},data?.face,refresh);
 const button=root.querySelector('#avatar-refresh');
 if(button?.hidden) setTimeout(()=>{if(button.isConnected)button.hidden=false;},refreshDelay(data));
 button?.addEventListener('click',()=>run(refresh));
 function capture(source){
  // Global busy state suppresses app-resume polling and navigation while the
  // native picker is open. Stage the result in screen memory, not a stale DOM.
  run(async()=>{
   try{
    if(!(await permit())){patch({...data,_cameraNote:'Camera access is needed to take your selfie. Nothing was uploaded.'});return;}
    const image=await takePhoto({...captureOptions,source});
    if(!image.dataUrl)throw Error('No usable image');
    const cropped=await crop(image.dataUrl);
    if(!cropped){patch({...data,_stagedSelfie:staged,_cameraNote:'Photo not used. Nothing was uploaded.'});return;}
    if(cropped.length>2_800_000)throw Error('Photo too large');
    staged=cropped;
    patch({...data,_stagedSelfie:cropped,_avatarConsent:false,_requestNote:'',_cameraNote:'Review your selfie, then give consent.'});
   }catch(error){patch({...data,_stagedSelfie:null,_cameraNote:captureError(error)});}
  });
 }
 root.querySelector('#avatar-camera')?.addEventListener('click',()=>capture(captureOptions.source));
 root.querySelector('#avatar-consent')?.addEventListener('change',event=>{
  data._avatarConsent=event.target.checked;
  root.querySelector('#avatar-generate').hidden=!event.target.checked||!staged;
 });
 root.querySelector('#avatar-generate')?.addEventListener('click',()=>{
  if(!staged||!root.querySelector('#avatar-consent')?.checked){root.querySelector('#avatar-note').textContent='Review the selfie and confirm consent first.';return;}
  const image=staged;root.querySelector('#avatar-generate').disabled=true;
  run(async()=>{
   try{
    await session.post('/api/v1/profile/avatar/selfie',{image});
    const next=await session.post('/api/v1/profile/avatar/generate',{consent:true,consent_version:data.consent_version});
    staged=null;patch({...next,face:data.face,_requestNote:statusText(next)});
   }catch(error){
    if(error?.status===401)throw error;
    // A lost response must be reconciled with server state, never replayed.
    try{
     const next=await load(session);
     patch({...next,...(next.can_capture?{_stagedSelfie:image,_avatarConsent:true}:{}),_requestNote:next.can_capture?'Could not start generation. '+(error.message||'Please try again.'):statusText(next)});
    }catch{patch({...data,_stagedSelfie:null,_avatarConsent:false,_requestNote:'Submission could not be confirmed. Refresh status before continuing.'});}
   }
  });
 });
 root.querySelectorAll('[data-avatar-accept]').forEach(b=>b.addEventListener('click',()=>run(async()=>patch(await session.post('/api/v1/profile/avatar/accept',{index:Number(b.dataset.avatarAccept)})))));

}
