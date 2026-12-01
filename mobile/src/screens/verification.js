import * as faceMatch from '../faceMatch.js';
import * as digilocker from '../digilocker.js';
import * as avatarScreen from './avatar.js';
import * as verificationPayment from '../verificationPayment.js';
import * as payCard from '../ui/payCard.js';
// payments-verify B4: back from DigiLocker (dhashu://verify/digilocker, after Allow OR Cancel):
// ask the server for the result once, so the step updates on its own. The return link is not
// evidence of anything; the server's retrieval decides (a cancel comes back as not_confirmed).
export async function retrieveOnReturn(session, identity) {
  const s = identity?.session;
  if (!s?.id || s.state !== 'awaiting_consent' || !s.consent_url) return false;
  await session.post(`/api/v1/verification/digilocker/sessions/${encodeURIComponent(s.id)}/complete`, {consent_completed: true});
  return true;
}
// signup-pay (owner, 1 Dec): ONE request for the whole screen (GET /api/v1/verification/summary,
// about 20 ms p95 on the server) instead of 7 mobile round trips. An older server without it
// answers 404 and the screen uses the per-part requests below, exactly as before.
const AVATAR_DOWN={enabled:false,state:'unavailable',message:'Avatar status unavailable. Check for updates to try again.'};
const PAYMENT_DOWN={required:true,enabled:false,can_begin:false,state:'unavailable'};
export function fromSummary(s){
  const part=(key,fallback)=>{const v=s?.[key];if(v===undefined&&fallback!==undefined)return fallback;if(v&&v.error){if(fallback===undefined){const e=new Error(v.error.message||'Not available right now.');e.code=v.error.code;throw e;}return fallback;}return v;};
  return shape(part('checks'),part('digilocker',{enabled:false}),part('plan',{assigned:false}),part('liveness',{enabled:false}),part('face',null),part('avatar',AVATAR_DOWN),part('payment',PAYMENT_DOWN));
}
function shape(checks,identity,plan,liveness,face,avatar,payment){
  return {...checks,digilocker:identity,plan,liveness,face,payment,avatar:avatar?{...avatar,...(avatar.verified_selfie_preview&&avatar.can_capture?{_stagedSelfie:avatar.verified_selfie_preview}:{}),face}:null};
}
export async function load(session, params) {
  if (params?.digilockerReturn) { try { await retrieveOnReturn(session, await digilocker.load(session)); } catch (e) { if (e?.status === 401) throw e; } }
  try { return fromSummary(await session.get('/api/v1/verification/summary')); }
  catch (e) { if (e?.status !== 404) throw e; }
  const [checks,identity,plan,liveness,face,avatar,payment]=await Promise.all([session.get('/api/v1/verification'),digilocker.load(session),session.get('/api/v1/verification/plan'),session.get('/api/v1/verification/liveness'),faceMatch.load(session),session.get('/api/v1/profile/avatar').catch(error=>{if(error?.status===401)throw error;return {enabled:false,state:'unavailable',message:'Avatar status unavailable. Check for updates to try again.'};}),session.get('/api/v1/verification/payment').catch(error=>{if(error?.status===401)throw error;return {required:true,enabled:false,can_begin:false,state:'unavailable'};})]);
  return shape(checks,identity,plan,liveness,face,avatar,payment);
}
const FACE_WORK=['queued_create','creating','queued_get','retrieving'];
const DOCUMENT_WORK=['creating','retrieving'];
const CHECK_WORK=['queued','processing','result_available'];
export function processing(data){return (DOCUMENT_WORK.includes(data?.digilocker?.session?.state)&&!data?.digilocker?.session?.recovery_required)||FACE_WORK.includes(data?.face?.state)||['queued','submitting'].includes(data?.avatar?.state)||(data?.results||[]).some(r=>CHECK_WORK.includes(r.state)&&!r.recovery_required);}
export function canAutoRefresh(data){return !data?.avatar?._stagedSelfie&&!data?._verificationEditing;}
// payments-verify B1/B2: ONE set of status labels everywhere (stepper and every check row),
// plain member sentences, no developer text and one numbering (the stepper's).
export const STATUS={done:['good','Done','check'],progress:['waiting','In progress','progress'],attention:['attention','Needs attention','warning'],locked:['locked','Locked','lock'],todo:['waiting','To do','todo']};
const ICON_SLOT=name=>`<i class="icon-slot" data-icon="${name}" aria-hidden="true"></i>`;
const CHECK_STATUS={verified:'done',reviewed_satisfied:'done',waived:'done',
  queued:'progress',processing:'progress',pending:'progress',result_available:'progress',history_available:'progress',record_available:'progress',
  partially_verified:'progress',outcome_unknown:'progress',unavailable:'progress',
  // ci-fix: a result held for team review shows "Needs attention" on its row, so it stays visibly
  // distinct from an earlier employment record (In progress + its own sentence) and from Done.
  // The sentence still says the member has nothing to do, and the stepper's Background checks
  // step stays In progress (it only flags attention for states the member must act on).
  needs_review:'attention',reviewed_needs_review:'attention',
  employment_mismatch:'attention',not_confirmed:'attention',reviewed_not_satisfied:'attention'};
export const PLAIN={
  history_available:"We found an earlier employment record. Our team reviews it; you don't need to do anything.",
  record_available:"We found a record to look at. Our team reviews it; you don't need to do anything.",
  outcome_unknown:"We're double-checking this with our partner. You don't need to do anything.",
  unavailable:"This check could not run right now. We will try again; you don't need to do anything.",
  needs_review:"Our team is reviewing this result. You don't need to do anything.",
  partially_verified:"Our team is reviewing this result. You don't need to do anything.",
  reviewed_needs_review:"Our team is reviewing this result. You don't need to do anything.",
  pan_pending:"We're fetching your PAN from DigiLocker. This can take a few minutes.",
  employment_mismatch:'The employment record does not match. Contact support so we can help.',
  not_confirmed:'This check could not be confirmed. Contact support so we can help.',
  reviewed_not_satisfied:'Our team needs to talk to you about this check. Contact support.',
};
const badge=(status,safe,running=false)=>{const [tone,label,glyph]=STATUS[status]||STATUS.todo;return `<span class="bgv-badge ${tone}">${running?'<span class="bgv-progress-dot" aria-hidden="true"></span>':''}${ICON_SLOT(glyph)}${safe(label)}</span>`;};
// signup-pay (owner, 1 Dec): DigiLocker returned Aadhaar but the member's DigiLocker has no PAN
// document. One clear screen, one action. Try again reads the same consent session again, so it
// never uses one of the 5 daily DigiLocker tries.
export const PAN_MISSING=`<section class="card pan-missing" id="digilocker-pan-missing" aria-labelledby="pan-missing-title"><h2 id="pan-missing-title">Add your PAN in DigiLocker</h2>
  <p role="status">Your PAN isn't in DigiLocker yet. Open DigiLocker → search 'PAN Verification Record' → get it, then try again.</p>
  <button type="button" class="primary" id="digilocker-pan-retry">Try again</button>
  <p class="hint">Trying again does not use one of your 5 daily DigiLocker tries.</p></section>`;
export function render({data,safe,busy=false}) {
  if(!data)return '<section class="card">Loading verification…</section>';
  const s=data.digilocker?.session, identity=s?.identity, bundle=data.bundle||{};
  const faceReady=data.face?.operation==='liveness_secure' && data.face?.state==='matched';
  const ageMismatch=identity&&Number.isInteger(bundle.declared_age)&&bundle.declared_age!==identity.age;
  const results=(data.results||[]).filter(r=>!data.environment||r.environment===data.environment);
  function check(op,child,key) {
    const r=results.find(r=>r.operation===child)||results.find(r=>r.operation===op);
    const reviewed=data.plan?.checks?.find(c=>c.key===key||c.check_key===key);
    const state=reviewed?.state?.startsWith('reviewed_')?reviewed.state:r?.state;
    const status=r?.recovery_required?'progress':CHECK_STATUS[state]||'todo';
    return {status,running:CHECK_WORK.includes(state)&&!r?.recovery_required,verified_at:r?.verified_at,received_at:r?.received_at,
      plain:PLAIN[state]||'',text:r?.message||(identity&&bundle.consented?'Starting in the background':'Waiting for DigiLocker and consent')};
  }
  const employer=check('current_employer',null,'current_employer'),court=check('individual_search','individual_result','criminal_court'),fir=check('fir_search','fir_result','fir');
  if(!results.some(r=>r.operation==='current_employer')) {
    employer.status=bundle.employment_blocker||(identity&&!bundle.employment_identifier_available&&bundle.pan_state!=='pending')?'attention':identity&&bundle.consented?'progress':'todo';
    employer.text=bundle.employment_blocker || (bundle.pan_state==='pending'?PLAIN.pan_pending:!bundle.employment_identifier_available?'PAN required: add your issued PAN document in DigiLocker and share it':'Starting in the background');
  }
  const dateText=(value)=>{const d=new Date(value);return value&&!Number.isNaN(d.getTime())?d.toLocaleString():null;};
  const dated=(value,info)=>{const verified=dateText(info?.verified_at),received=dateText(info?.received_at);return `${value}${verified?` · Verified ${verified}`:received?` · Received ${received}`:''}`;};
  const row=(name,value,status,running=false,plain='')=>`<div class="bgv-row"><div class="bgv-row-copy"><span class="bgv-label">${safe(name)}</span>${plain?`<div class="bgv-value">${safe(plain)}</div><div class="bgv-value hint">${safe(value)}</div>`:`<div class="bgv-value">${safe(value)}</div>`}</div>${badge(status,safe,running)}</div>`;
  const faceStatus=FACE_WORK.includes(data.face?.state)?'progress':data.face?.state==='matched'?'done':['not_matched','expired'].includes(data.face?.state)?'attention':['unknown','outcome_unknown','unavailable','pending','awaiting_capture'].includes(data.face?.state)?'progress':identity?'todo':'locked';
  const pay=data.payment?.flow==='checkout'?(data.payment.can_begin?'':payCard.render({...data.payment,product:'verification',both_pay:false},safe,{id:'verification-pay',title:'Verification payment',busy})):verificationPayment.render(data.payment,safe,busy);
  const panText=bundle.pan_state==='received'?'PAN received':bundle.pan_state==='pending'?PLAIN.pan_pending:'PAN is needed for the employment check';
  return `<div class="bgv-compact"><header><span class="bgv-label">STAGE 1 · BEFORE YOU MEET</span><h1>Your verification</h1><p>Complete the next available step. Background checks continue while you create your avatar.</p></header>
    ${sequence(data,safe)}
    <div data-step-card="payment">${pay}</div>
    <div data-step-card="digilocker">${identity?`<section class="card bgv-document-complete"><h2>DigiLocker ${badge('done',safe)}</h2><p class="hint">Aadhaar shared · ${safe(panText)}</p></section>${bundle.pan_retry_available?PAN_MISSING:''}`:data.payment?.required&&!data.payment.can_begin?'<p class="hint">Complete the verification payment to connect DigiLocker.</p>':digilocker.render(data.digilocker,safe,true)}</div>
    <details class="card verification-fold" id="verification-face" data-step-card="face" ${(data._verificationFolds?.includes('verification-face')||identity&&!faceReady)?'open':''}><summary>Live face verification ${badge(faceStatus,safe,FACE_WORK.includes(data.face?.state))}</summary>
      ${identity?faceMatch.render(data.face,safe,true):'<p class="hint">Complete DigiLocker identity sharing first.</p>'}
      ${['not_matched','unknown','outcome_unknown','unavailable','expired'].includes(data.face?.state)&&!data.face?.can_retry?`<p class="hint">${data.face?.state==='not_matched'?'This does not mean your identity failed.':PLAIN.outcome_unknown} If you need help, write to <a href="mailto:hello@dhashu.com">hello@dhashu.com</a> and we will help you finish.</p>`:''}
    </details>
    <details class="card verification-fold" id="verification-avatar" data-step-card="avatar" ${(data._verificationFolds?.includes('verification-avatar')||(!data._verificationFolds&&faceReady&&['not_started','draft'].includes(data.avatar?.state)))?'open':''}><summary>Your avatar ${badge(data.avatar?.state==='accepted'?'done':['queued','submitting','ready'].includes(data.avatar?.state)?'progress':faceReady?'todo':'locked',safe,['queued','submitting'].includes(data.avatar?.state))}</summary>
      <div id="verification-avatar-body">${!faceReady&&!['queued','submitting','ready','accepted'].includes(data.avatar?.state)?'<p>Complete live face verification first. Then review your verified selfie and consent to avatar generation.</p>':data.avatar?avatarScreen.render({data:data.avatar,safe,busy,embedded:true}):'<p>Avatar status unavailable.</p>'}</div>
    </details>
    ${!['queued','submitting','ready','accepted'].includes(data.avatar?.state)?'<p class="hint">After live face verification, your verified selfie is ready for two avatar choices. Confirm avatar consent and start generation while employment, court and FIR checks continue.</p>':''}
    <p class="bgv-live-status" role="status">${data._statusError?safe(data._statusError):processing(data)?'<span class="bgv-progress-dot" aria-hidden="true"></span> Checks are running in the background. Status updates automatically.':'Follow each check below.'}</p>
    <section class="card bgv-checklist" data-step-card="checks" aria-label="Verification checklist" aria-live="polite"><h2>Background checks</h2><p class="hint">These run automatically after identity sharing and consent. An earlier employment record does not confirm where you work now.</p>
      ${row('Name',identity?dated('Received securely · revealed to matches later',s?.field_verifications?.name):'From DigiLocker',identity?'done':'todo')}
      ${row('Age',identity?dated(`${identity.age} · Verified from Aadhaar${ageMismatch?` (profile says ${bundle.declared_age})`:''}`,s?.field_verifications?.dob):'From Aadhaar',ageMismatch?'attention':identity?'done':'todo',false,ageMismatch?'Your profile age is different. Our team will check it with you.':'')}
      ${row('Document address',identity?dated('Received from Aadhaar',s?.field_verifications?.document_address):'From Aadhaar',identity?'done':'todo')}
      ${row('Employment record',dated(employer.text,employer),employer.status,employer.running,employer.plain)}
      ${row('Criminal court',dated(court.text,court),court.status,court.running,court.plain)}
      ${row('FIR check',dated(fir.text,fir),fir.status,fir.running,fir.plain)}
      ${row('Identity / live face',dated(data.face?.message||(s?.reference_photo_available?'Document photo ready · Face comparison available':'Waiting for document photo'),{verified_at:data.face?.state==='matched'?data.face?.checked_at:null}),data.face?faceStatus:'todo',FACE_WORK.includes(data.face?.state))}
    </section><p class="hint">${identity?'Your name and age have been updated from DigiLocker. Age is calculated from your Aadhaar date of birth, which we keep private.':'Your name and age will update automatically from confirmed DigiLocker details.'} Your name is revealed later in the matching journey.</p>
    ${identity?`<details class="bgv-details"><summary>View document details</summary><p>${safe(identity.name)}</p><p>Age ${safe(identity.age)} · Verified from Aadhaar</p><p>${safe(identity.document_address)}</p><p class="hint">The document address does not confirm your current residence. Received details are not a comparison against your profile declarations.</p><p>PAN: ${safe(({received:'Received from DigiLocker',pending:PLAIN.pan_pending,not_shared:'Not shared through DigiLocker',unavailable:PLAIN.outcome_unknown,needs_review:'Our team is reviewing it'})[bundle.pan_state]||'Not requested in this consent session')}</p></details>`:''}
    ${identity&&bundle.enabled&&!bundle.consented?`<form id="bgv-bundle-form" class="card"><h2>Continue background checks</h2><label class="bgv-consent"><input type="checkbox" name="consent" required> ${safe(bundle.consent_text)}</label><button type="submit" class="primary">Start relevant checks</button><p class="hint">Employment screening requires your issued PAN document from DigiLocker. Aadhaar alone does not supply PAN; an employer name is not required.</p></form>`:''}
    ${identity&&s.can_request_photo?`<details class="bgv-details"><summary>Share a fresh DigiLocker session including PAN</summary>${digilocker.render(data.digilocker,safe,true)}</details>`:''}
    ${results.filter(r=>r.can_check_again&&r.state==='pending').map(r=>`<button type="button" class="secondary" data-bgv-poll="${safe(r.id)}">Retrieve ${r.operation==='fir_result'?'FIR':'Court'} result</button>`).join('')}
    ${!processing(data)||data._statusError?`<button type="button" id="bgv-refresh" class="secondary" ${busy?'disabled':''}>Check for updates</button>`:''}
    <p class="hint">Each check has its own result. A completed search with no records means that search returned nothing; it is not a full criminal clearance.</p>
    <section class="card"><h2>Final approval</h2><p>When every check is done, our team gives final approval. You don't need to do anything; we will let you know.</p></section>
    ${!data.enabled?'<p>Verification checks are not enabled yet.</p>':''}</div>`;
}
export function bind(root,ctx) {
  const {session,run,patch}=ctx;
  if(ctx.busy)root.querySelectorAll?.('button,input,select,textarea').forEach(el=>{el.disabled=true;});
  const refresh=async()=>{
    const next=await load(session);
    const folds=[...root.querySelectorAll?.('.verification-fold[open]')||[]].map(e=>e.id);
    if(ctx.data?.face?.state!=='matched'&&next.face?.state==='matched'&&next.avatar?.can_capture&&!folds.includes('verification-avatar'))folds.push('verification-avatar');
    patch({...next,...(next.avatar?.can_capture&&ctx.data?.avatar?._stagedSelfie?{avatar:{...next.avatar,_stagedSelfie:ctx.data.avatar._stagedSelfie,_avatarConsent:ctx.data.avatar._avatarConsent}}:{}),_verificationFolds:folds});
  };
  verificationPayment.bind(root,{session,run},ctx.data?.payment,refresh);
  // signup-pay: both actions run through run(), so a failure shows the catalogue error (never
  // nothing), and a missing helper fails loudly here (tests/signupCtx.test.js checks every ctx).
  const need=name=>{if(!ctx[name])throw new Error('This action is not available here. Go back and try again.');return ctx[name];};
  // navigateTo runs its own action (it refuses while another runs), so it is not wrapped in run();
  // a throw or rejection is shown through run() instead.
  const shown=e=>run(async()=>{throw e;});
  payCard.bind(root,{open:()=>{try{Promise.resolve(need('navigateTo')('pay',{product:'verification',returnTo:'verify'})).catch(shown);}catch(e){shown(e);}},
    openPolicy:()=>run(async()=>{await need('payments').openPolicy();}),openLink:url=>run(async()=>{await need('payments').openLink(url);})});
  // owner request: tap a stepper step to scroll to and open its card; a locked step says why.
  root.querySelectorAll?.('[data-step-go]').forEach(b=>b.addEventListener('click',()=>{
    const key=b.dataset.stepGo, step=steps(ctx.data||{}).find(x=>x.key===key), note=root.querySelector('#verify-step-note');
    if(step?.status==='locked'){if(note)note.textContent=`${step.name} is locked. ${step.text}`;return;}
    const target=root.querySelector(`[data-step-card="${key}"]`);
    if(!target||!target.textContent.trim()){if(note)note.textContent=`${step?.name||'This step'}: ${step?.text||''}`;return;}
    if(note)note.textContent='';
    if(target.tagName==='DETAILS')target.open=true;
    target.scrollIntoView?.({behavior:'smooth',block:'start'});
    target.setAttribute('tabindex','-1');target.focus?.({preventScroll:true});
  }));
  root.querySelectorAll?.('.verification-fold').forEach(section=>section.addEventListener('toggle',()=>{ctx.data._verificationFolds=[...root.querySelectorAll('.verification-fold[open]')].map(e=>e.id);}));
  const avatarRoot=root.querySelector('#verification-avatar-body');
  if(avatarRoot&&ctx.data?.avatar)avatarScreen.bind(avatarRoot,{session,run,embedded:true,data:ctx.data.avatar,patch:avatar=>{
    patch({...ctx.data,avatar:{...avatar,face:ctx.data.face},_verificationFolds:[...root.querySelectorAll('.verification-fold[open]')].map(e=>e.id)});
  }});
  faceMatch.bind(root,{session,run},ctx.data?.face,refresh);
  digilocker.bind(root,{session,run,data:ctx.data?.digilocker,patch:async()=>refresh()});
  root.querySelector('#bgv-refresh')?.addEventListener('click',()=>run(refresh));
  root.querySelector('#digilocker-pan-retry')?.addEventListener('click',()=>run(async()=>{await session.post('/api/v1/verification/digilocker/pan-retry',{});await refresh();}));
  root.querySelectorAll?.('[data-bgv-poll]').forEach(button=>button.addEventListener('click',()=>run(async()=>{await session.post(`/api/v1/verification/${button.dataset.bgvPoll}/check-again`,{});await refresh();})));
  root.querySelectorAll?.('form input,form select,form textarea').forEach(input=>input.addEventListener('input',()=>{ctx.data._verificationEditing=true;}));
  const form=root.querySelector('#bgv-bundle-form');
  form?.addEventListener('submit',event=>{
    event.preventDefault();
    const body={session_id:ctx.data.bundle.session_id,consent:form.elements.consent.checked,consent_version:ctx.data.bundle.consent_version};
    run(async()=>{await session.post('/api/v1/verification/bundle',body);await refresh();});
  });
}

// payments-verify B1: one clear stepper, in this order, each step with ONE status from STATUS,
// one plain sentence and at most one action (the action lives in the step's own card below).
export function steps(data){
 const s=data.digilocker?.session, identity=!!s?.identity;
 const paid=!data.payment?.required||data.payment.can_begin;
 const face=data.face?.state, live=data.face?.operation==='liveness_secure'&&face==='matched';
 const avatar=data.avatar?.state, avatarDone=avatar==='accepted', avatarRunning=['queued','submitting','ready'].includes(avatar);
 const results=data.results||[];
 const doneState=r=>['verified','reviewed_satisfied','waived'].includes(r.state);
 const checksDone=identity&&data.bundle?.consented&&['current_employer',['individual_search','individual_result'],['fir_search','fir_result']].every(op=>results.some(r=>(Array.isArray(op)?op.includes(r.operation):r.operation===op)&&doneState(r)));
 const checkAttention=results.some(r=>['employment_mismatch','not_confirmed','reviewed_not_satisfied'].includes(r.state));
 const payState=data.payment?.state;
 const dlState=s?.state;
 return [
  {key:'payment',name:'Payment',status:paid?'done':['pending','checkout'].includes(payState)?'progress':payState==='failed'?'attention':'todo',
   text:paid?'Your verification payment is confirmed.':payState==='pending'?'We are confirming your payment.':payState==='failed'?'Your payment did not go through. Try again below.':'Pay once to start your verification.'},
  {key:'digilocker',name:'DigiLocker (Aadhaar + PAN)',status:!paid?'locked':identity?'done':s?.recovery_required?'progress':['creating','retrieving','awaiting_consent','pending'].includes(dlState)?'progress':['not_confirmed','expired','unavailable','needs_review'].includes(dlState)?'attention':'todo',
   text:!paid?'Opens after the payment.':identity?'Aadhaar details received.':s?.recovery_required?PLAIN.outcome_unknown:dlState==='not_confirmed'?'DigiLocker was cancelled or not finished. Try again below.':dlState==='expired'?'Your link expired. Create a new one below.':dlState==='unavailable'?'DigiLocker could not verify Aadhaar right now. Try again below when it says so.':['creating','retrieving'].includes(dlState)?'Getting your details from DigiLocker…':dlState==='awaiting_consent'?'Finish sharing in DigiLocker, then come back to the app.':'Share Aadhaar and your PAN from DigiLocker.'},
  {key:'face',name:'Live face check',status:!identity?'locked':live?'done':face==='not_matched'?'attention':['queued_create','creating','awaiting_capture','queued_get','retrieving','pending','unknown','outcome_unknown'].includes(face)?'progress':'todo',
   text:!identity?'Opens after DigiLocker.':live?'Your live face check passed.':face==='not_matched'?(data.face?.can_retry?'It did not match this time. Read the tips and try again below.':'It did not match. Try again tomorrow, or contact support.'):['unknown','outcome_unknown'].includes(face)?PLAIN.outcome_unknown:'A short selfie video, compared with your Aadhaar photo.'},
  {key:'avatar',name:'Avatar',status:!live?'locked':avatarDone?'done':avatarRunning?'progress':'todo',
   text:!live?'Opens after the live face check.':avatarDone?'Your avatar is ready.':avatarRunning?'Your avatar is being made.':'Review your verified selfie and create your avatar.'},
  {key:'checks',name:'Background checks',status:!(identity&&data.bundle?.consented)?'locked':checksDone?'done':checkAttention?'attention':'progress',
   text:!(identity&&data.bundle?.consented)?'Employment, court and FIR checks start automatically after DigiLocker and your consent.':checksDone?'All checks are complete.':checkAttention?'One check needs you. See it below.':"Employment, court and FIR checks are running. You don't need to do anything."},
 ];
}
export function sequence(data,safe){
 const list=steps(data);
 const done=list.filter(x=>x.status==='done').length;
 const next=list.find(x=>x.status!=='done'&&x.status!=='locked');
 return `<section class="card verification-sequence verify-stepper" aria-labelledby="verify-steps-title"><h2 id="verify-steps-title">Your steps</h2>
  <div class="verify-progress" role="progressbar" aria-valuemin="0" aria-valuemax="${list.length}" aria-valuenow="${done}" aria-label="Verification progress"><span style="width:${Math.round(done*100/list.length)}%"></span></div>
  <p class="hint">${done} of ${list.length} steps done</p>
  ${next?`<p role="status" class="verify-next"><strong>Next:</strong> ${safe(next.text)}</p>`:'<p role="status" class="verify-next">Every step is done. Our team gives final approval next.</p>'}
  <ol class="verify-steps">${list.map((x,i)=>{const [tone,label,glyph]=STATUS[x.status];return `<li class="verify-step is-${x.status}" data-step="${x.key}"><button type="button" class="verify-step-btn" data-step-go="${x.key}" ${x===next?'aria-current="step"':''} ${x.status==='locked'?'aria-disabled="true"':''}><span class="verify-step-num" aria-hidden="true">${x.status==='done'?ICON_SLOT('check'):i+1}</span><span class="verify-step-body"><span class="verify-step-name">${safe(x.name)} <span class="bgv-badge ${tone}">${ICON_SLOT(glyph)}${safe(label)}</span></span><span class="verify-step-text">${safe(x.text)}</span></span></button></li>`;}).join('')}</ol>
  <p class="hint" id="verify-step-note" role="status" aria-live="polite"></p>
 </section>`;
}
