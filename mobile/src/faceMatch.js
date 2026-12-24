import {expectExternal} from './appLock.js';   // quick-fixes item 14: hand-offs that must not re-lock
import {dateTime} from './dates.js';  // bgv-results: one date format everywhere (en-IN, IST)
import {Browser} from '@capacitor/browser';
let returnListener=null;
// bgv-results 6c: back from the live face check by the return link (dhashu://verify/face) or by closing
// the in-app browser: whichever comes first is handled once; the other is dropped.
export async function markReturned(){const l=returnListener;returnListener=null;try{await l?.remove();}catch{/* already gone */}}
export async function completeOnReturn(session,face,pause){
 if(face?.operation!=='liveness_secure'||!face.session_id||!face.can_complete||['queued_get','retrieving'].includes(face.state))return false;
 const next=await session.post('/api/v1/profile/liveness/complete',{session_id:face.session_id});await waitForStatus(session,next,pause);return true;
}
export async function load(session){
 try{return await session.get('/api/v1/profile/liveness');}
 catch(error){if(![404,503].includes(error?.status))throw error;return session.get('/api/v1/profile/face-match');}
}
export function render(data,safe,compact=false){
 if(!data)return '';
 // dec3 phone fixes A4/A5 (owner, 3 Dec): the server's ONE calm line (user_message); while matching, an honest wait
 // ("Usually under a minute") with a progress dot; a member-scoped failure or a check that ran past its time offers
 // Try again, which starts a FRESH session (never "waiting for our team" for an ordinary failure). A real Signzy pause
 // says it continues by itself and offers no button.
 if(data.operation==='liveness_secure')return `<section class="card face-comparison">${compact?'':'<h2>Live face check</h2>'}<p role="status" class="face-line${data.member_state==='working'&&!data.timed_out?' is-working':''}">${data.member_state==='working'&&!data.timed_out?'<span class="bgv-progress-dot" aria-hidden="true"></span> ':''}${safe(data.user_message||data.message)}</p>
 ${tryAgain(data)?'<button type="button" id="face-try-again" class="primary">Try again</button>':''}
 ${data.match_percentage!=null?`<p>Face match: ${safe(data.match_percentage)}% · Liveness: ${safe(data.liveness)}</p>`:''}
 ${data.enabled&&['not_started','reset'].includes(data.state)&&(!compact||data.reference_ready)?`${!data.reference_ready?'<p>Complete DigiLocker photo sharing first.</p>':''}<label class="checkbox-row"><input type="checkbox" id="face-match-consent"> I agree to live capture and comparison with my Aadhaar photo.</label><details class="before-camera"><summary>Before the camera opens</summary><ul><li>Find good light and face it; remove sunglasses or a mask.</li><li>Hold the phone at eye level and follow the on-screen prompts. It takes under a minute.</li><li>Your video is used only for this check and is not shown to anyone.</li></ul><p>${safe(data.consent_text)}</p></details><button type="button" id="face-match-start" ${data.can_request?'':'disabled'}>${compact?'Start face check':'Start face verification'}</button>`:''}
 ${data.capture_url?'<button type="button" id="face-hosted-open">Open Signzy capture</button>':''}
 ${data.can_complete&&!['queued_get','retrieving'].includes(data.state)?'<button type="button" id="face-hosted-complete">I’ve finished · Retrieve result</button>':''}
 ${retryBlock(data,safe)}
 <p id="face-match-note" role="status"></p>${compact?'':'<button type="button" id="face-match-refresh" class="secondary">Refresh face status</button>'}</section>`;
 return `<section class="card face-comparison">${compact?'':'<h2>Selfie → Aadhaar</h2>'}<p role="status">${safe(data.message)}</p>
 ${data.match_percentage!=null?`<p>Signzy match score: ${safe(data.match_percentage)}%</p>`:''}
 <p class="hint">Sandbox face comparison · Liveness not checked. This does not approve your account or block the other test journeys.</p>
 ${data.enabled&&data.state==='not_started'&&(!compact||data.reference_ready)?`${!data.reference_ready?'<p>Complete DigiLocker with photo sharing first.</p>':''}${!data.selfie_ready?'<p>Capture and submit your latest selfie from Home → Your AI avatar.</p>':''}
 <label class="checkbox-row"><input type="checkbox" id="face-match-consent"> ${safe(data.consent_text)}</label><p id="face-match-note" role="status"></p><button type="button" id="face-match-start" ${data.can_request?'':'disabled'}>Compare selfie with Aadhaar</button>
 ${data.selfie_ready&&data.reference_ready&&!data.can_request?'<p>Submit your avatar generation to lock the current selfie before comparison.</p>':''}`:''}
 ${!data.enabled?'<p>Face comparison is being configured.</p>':''}${compact?'':'<button type="button" id="face-match-refresh" class="secondary">Refresh face status</button>'}</section>`;
}
export const tryAgain=(d)=>!!d&&d.operation==='liveness_secure'&&!d.provider_paused&&!!d.can_restart&&d.state!=='not_matched'&&(d.member_state==='retry'||!!d.timed_out);
// payments-verify B5: after "did not match", up to 3 new captures a day, with the tips first.
export function retryBlock(data,safe){
 if(data?.state!=='not_matched')return '';
 if(data.can_retry)return `<div class="face-retry"><p><strong>Before you try again</strong></p><ul>${(data.tips||[]).map(t=>`<li>${safe(t)}</li>`).join('')}</ul>
  <p class="hint">${safe(data.retries_left)} of ${safe(data.retry_limit||3)} tries left today.</p>
  <label class="checkbox-row"><input type="checkbox" id="face-retry-tips"> I have read the tips.</label>
  <label class="checkbox-row"><input type="checkbox" id="face-retry-consent"> I agree to a new live capture and comparison with my Aadhaar photo.</label>
  <button type="button" id="face-retry" class="primary">Try the face check again</button></div>`;
 if(data.retries_left===0&&data.retry_after){const when=new Date(data.retry_after);return `<p class="face-retry" role="status"><strong>Try again tomorrow.</strong> You have used today's face checks. You can try again after ${safe(Number.isNaN(when.getTime())?'tomorrow':dateTime(when))}.</p>`;}
 return '';
}
// dec3 phone fixes A5: an honest line the moment the member taps (the camera link takes a few seconds).
export function preparing(root){const note=root.querySelector?.('#face-match-note');if(note)note.innerHTML='<span class="bgv-progress-dot" aria-hidden="true"></span> Preparing your camera… usually a few seconds.';}
export async function waitForStatus(session,current,pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))){
 let next=current;
 for(let i=0;i<12&&['queued_create','creating','queued_get','retrieving'].includes(next.state);i++){
  await pause(700);next=await session.get('/api/v1/profile/liveness');
 }
 return next;
}
// Only the provider host for the server-selected environment can open the camera.
export function captureUrl(face) {
 const url = new URL(face.capture_url);
 const host = face.sandbox === false ? 'liveliness.signzy.app' : 'liveliness-preproduction.signzy.app';
 if (url.protocol !== 'https:' || url.hostname !== host || url.port || url.username || url.password || url.hash)
  throw Error('Invalid Signzy capture link.');
 return url.href;
}
export function bind(root,{session,run},data,refresh,browser=Browser,pause,base='/api/v1/profile/liveness'){
 if(data?.operation==='liveness_secure'){
  const wait=async face=>base==='/api/v1/profile/liveness'?waitForStatus(session,face,pause):face;
  const complete=async flow=>{const next=await session.post(base+'/complete',{session_id:flow});await wait(next);await refresh();};
  const open=async face=>{
   if(!face.capture_url)return;
   const url=captureUrl(face);
   if(returnListener){await returnListener.remove();returnListener=null;}
   returnListener=await browser.addListener('browserFinished',()=>{
    const listener=returnListener;returnListener=null;listener?.remove();
    if(listener)run(()=>complete(face.session_id));
   });
   expectExternal('facecheck');
   await browser.open({url});
  };
  // dec3 phone fixes A5 (owner, 3 Dec): the live face check was slow to open. Root cause: once the capture link was
  // ready the app reloaded the whole Verification screen (several requests) BEFORE opening the camera. The camera
  // opens as soon as the link is ready; the screen refreshes behind it. With no link yet, the screen refreshes now.
  const openReady=async ready=>{if(ready?.capture_url){const behind=Promise.resolve().then(refresh).catch(()=>{});await open(ready);await behind;}else await refresh();};
  root.querySelector('#face-retry')?.addEventListener('click',()=>{
   const note=root.querySelector('#face-match-note');
   if(!root.querySelector('#face-retry-tips')?.checked||!root.querySelector('#face-retry-consent')?.checked){if(note)note.textContent='Read the tips and confirm consent first.';return;}
   preparing(root);
   run(async()=>{const next=await session.post(base+'/retry',{consent:true,consent_version:data.consent_version,tips_read:true});await openReady(await wait(next));});
  });
  root.querySelector('#face-match-refresh')?.addEventListener('click',()=>run(async()=>{await wait(data);await refresh();}));
  root.querySelector('#face-match-start')?.addEventListener('click',()=>{
   if(!root.querySelector('#face-match-consent')?.checked){root.querySelector('#face-match-note').textContent='Confirm Signzy consent first.';return;}
   preparing(root);
   run(async()=>{const next=await session.post(base,{consent:true,consent_version:data.consent_version});await openReady(await wait(next));});
  });
  root.querySelector('#face-hosted-open')?.addEventListener('click',()=>run(()=>open(data)));
  root.querySelector('#face-try-again')?.addEventListener('click',()=>{preparing(root);run(async()=>{const next=await session.post(base,{consent:true,consent_version:data.consent_version});await openReady(await wait(next));});});
  root.querySelector('#face-hosted-complete')?.addEventListener('click',()=>run(()=>complete(data.session_id)));
  return;
 }
 root.querySelector('#face-match-refresh')?.addEventListener('click',()=>run(refresh));
 root.querySelector('#face-match-start')?.addEventListener('click',()=>{
  if(!root.querySelector('#face-match-consent').checked){root.querySelector('#face-match-note').textContent='Confirm Signzy consent first.';return;}
  run(async()=>{try{await session.post('/api/v1/profile/face-match',{consent:true,consent_version:data.consent_version});}finally{await refresh();}});
 });
}
