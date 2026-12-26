import {pageExplainer} from '../explainers.js';   // dec3 item 1a
import * as faceMatch from '../faceMatch.js';
import * as digilocker from '../digilocker.js';
import * as avatarScreen from './avatar.js';
import * as verificationPayment from '../verificationPayment.js';
import * as payCard from '../ui/payCard.js';
import {dateTime} from '../dates.js';
import {checksOff} from '../cleared.js';
import {createHaptics} from '../ui/haptics.js';
// payments-verify B4: back from DigiLocker (dhashu://verify/digilocker, after Allow OR Cancel):
// ask the server for the result once, so the step updates on its own. The return link is not
// evidence of anything; the server's retrieval decides (a cancel comes back as not_confirmed).
// Fix 8: a first-time member often comes back before finishing DigiLocker setup. The server then keeps the same
// link and step (setup_pending) and answers digilocker_not_finished; the step shows "Finish setting up DigiLocker,
// then tap Continue". The wait is time-boxed: the screen never waits on it for long (the server finishes the
// retrieval by itself and the status poll shows it).
export async function retrieveOnReturn(session, identity) {
  const s = identity?.session;
  digilocker.clearOpened();                                       // dec3: handled once, whatever happens next
  if (!s?.id || s.state !== 'awaiting_consent' || !s.consent_url) return false;
  try { await digilocker.confirm(session, s.id); }
  catch (e) { if (e?.status === 401) throw e; if (!digilocker.notFinished(e) && e?.message !== 'digilocker_timeout') throw e; }
  return true;
}
// signup-pay (owner, 1 Dec): ONE request for the whole screen (GET /api/v1/verification/summary,
// about 20 ms p95 on the server) instead of 7 mobile round trips. An older server without it
// answers 404 and the screen uses the per-part requests below, exactly as before.
const AVATAR_DOWN={enabled:false,state:'unavailable',message:'Avatar status unavailable. Check for updates to try again.'};
const PAYMENT_DOWN={required:true,enabled:false,can_begin:false,state:'unavailable'};
export function fromSummary(s){
  const part=(key,fallback)=>{const v=s?.[key];if(v===undefined&&fallback!==undefined)return fallback;if(v&&v.error){if(fallback===undefined){const e=new Error(v.error.message||'Not available right now.');e.code=v.error.code;throw e;}return fallback;}return v;};
  const signup=part('signup',null);   // Fix 1: Vision / Stats / Chemistry not saved yet (older servers: none)
  const out=shape(part('checks'),part('digilocker',{enabled:false}),part('plan',{assigned:false}),part('liveness',{enabled:false}),part('face',null),part('avatar',AVATAR_DOWN),part('payment',PAYMENT_DOWN),part('status',null));
  return signup?.unfinished?{...out,signup}:out;
}
// Fix 1: the profile step still to save, or null. Shown instead of "waiting for our team".
export const unfinished=data=>data?.signup?.unfinished&&Number.isInteger(data.signup.unfinished.step)?data.signup.unfinished:null;
const FINISH_KEYS=['vision','stats','chemistry'];
// quick-fixes bugs 5 + 6: `status` is the server's one source of truth for the steps (bgv_repair.member_status):
// the member's final decision plus each background check's state, the same states the admin sees.
function shape(checks,identity,plan,liveness,face,avatar,payment,status=null){
  return {...checks,digilocker:identity,plan,liveness,face,payment,...(status&&!status.error?{status,verified:!!status.verified,verified_at:status.verified_at||null}:{}),avatar:avatar?{...avatar,...(avatar.verified_selfie_preview&&avatar.can_capture?{_stagedSelfie:avatar.verified_selfie_preview}:{}),face}:null};
}
// Race the photo readiness check against full reconciliation on a warm return.
const summaries=new WeakMap();
export async function load(session, params) {
  const previous=params?.previous;
  if(!params?.digilockerReturn || !previous?.digilocker?.session?.id ||
     !previous.payment || steps(previous)[0]?.status!=='done' || previous.verification_paused)
    return loadFull(session,params);
  const full=loadFull(session,params);
  const photo=async()=>{
    for(const delay of [200,500,1000,1500]){
      await new Promise(resolve=>setTimeout(resolve,delay));
      if(finished)return full;
      const face=await faceMatch.load(session);
      if(finished)return full;
      if(!face?.enabled||face.operation!=='liveness_secure'||!face.reference_ready||!face.can_request)continue;
      const identity=await digilocker.load(session);
      if(finished||identity?.session?.id!==previous.digilocker.session.id||!identity.session.identity)return full;
      const ready={...previous,digilocker:identity,face,_returning:null,_returnedFrom:'digilocker',
        _verificationFolds:['verification-face']};
      summaries.set(ready,full);
      return ready;
    }
    return full;
  };
  let finished=false;
  try{return await Promise.race([full,photo().catch(()=>full)]);}
  finally{finished=true;}
}
async function loadFull(session, params) {
  // dec3 (P0): back in the app without the return link (app switcher, or the app was closed while the
  // member was in DigiLocker): the link they opened is fetched once, exactly like a return link. If
  // they did not finish, the server answers "not finished" and the step offers Try again.
  const opened = !params?.digilockerReturn ? digilocker.openedSession() : null;
  if (params?.digilockerReturn || opened) {
    try {
      const identity = await digilocker.load(session);
      if (!opened || identity?.session?.id === opened) await retrieveOnReturn(session, identity); else digilocker.clearOpened();
    } catch (e) { if (e?.status === 401) throw e; }
  }
  // bgv-results 6c: back from the live face check (return link or browser closed): fetch the result once.
  if (params?.faceReturn) { try { await faceMatch.completeOnReturn(session, await faceMatch.load(session)); } catch (e) { if (e?.status === 401) throw e; } }
  const returned = params?.digilockerReturn || opened ? 'digilocker' : params?.faceReturn ? 'face' : undefined;
  const mark = (data) => (returned ? {...data, _returnedFrom: returned} : data);
  try { return mark(fromSummary(await session.get('/api/v1/verification/summary'))); }
  catch (e) { if (e?.status !== 404) throw e; }
  const [checks,identity,plan,liveness,face,avatar,payment]=await Promise.all([session.get('/api/v1/verification'),digilocker.load(session),session.get('/api/v1/verification/plan'),session.get('/api/v1/verification/liveness'),faceMatch.load(session),session.get('/api/v1/profile/avatar').catch(error=>{if(error?.status===401)throw error;return {enabled:false,state:'unavailable',message:'Avatar status unavailable. Check for updates to try again.'};}),session.get('/api/v1/verification/payment').catch(error=>{if(error?.status===401)throw error;return {required:true,enabled:false,can_begin:false,state:'unavailable'};})]);
  return mark(shape(checks,identity,plan,liveness,face,avatar,payment));
}
const FACE_WORK=['queued_create','creating','queued_get','retrieving'];
const DOCUMENT_WORK=['creating','retrieving'];
const CHECK_WORK=['queued','processing','result_available'];
export function processing(data) {
  if (data?.verification_paused) return false;
  const status = data?.status;
  const checks = status?.checks_done || status?.verified ? false :
    (status?.checks_running ?? (data?.results || []).some(r => CHECK_WORK.includes(r.state) && !r.recovery_required));
  return (DOCUMENT_WORK.includes(data?.digilocker?.session?.state) && !data.digilocker.session.recovery_required)
    || FACE_WORK.includes(data?.face?.state) || ['queued','submitting'].includes(data?.avatar?.state) || checks;
}
// dec3 (P0): "Verified" too early. The server may approve the member while the avatar is still being
// made (or waiting for the member's pick); the app said "You are verified" and jumped Home, interrupting
// the avatar step. While this is true nothing claims Verified and nothing leaves for Home.
// Background checks are not part of it (they never hold the member back).
export const AVATAR_HOLD=['queued','submitting','ready'];
export function avatarPending(a){
  // A NEW avatar being made from Settings (a.regenerating) never holds Home: the member already has one.
  return !!a&&!a.regenerating&&(AVATAR_HOLD.includes(a.state)||!!a._stagedSelfie);
}
export function holdsHome(data){
  if(data?.verification_paused)return false;
  return avatarPending(data?.avatar)
    ||FACE_WORK.includes(data?.face?.state)
    ||(DOCUMENT_WORK.includes(data?.digilocker?.session?.state)&&!data?.digilocker?.session?.recovery_required);
}
// Verified on the server AND nothing the member is part of is still running.
export const settledVerified=data=>!!data?.verified&&!holdsHome(data);
export function canAutoRefresh(data){return !data?.avatar?._stagedSelfie&&!data?._verificationEditing;}
// bgv-results 6b (owner, 2 Dec redesign; deliberately changed from Done / In progress / Needs
// attention / Locked / To do): six plain states, each the word + our own icon (never colour alone).
//   done     Done                  check mark draws in
//   turn     Your turn             terracotta, gentle pulse (only the step the member must do now)
//   working  Working…              spinner: our partner is checking, usually a few minutes
//   team     Waiting for our team  clock: a person reviews it; we will notify you
//   attention Needs attention      amber, with the exact action
//   locked   Not started           grey (opens after the previous step)
// progress / todo stay as aliases for older callers.
export const STATUS={done:['good','Done','check'],turn:['turn','Your turn','todo'],working:['working','Working…','progress'],
  team:['team','Waiting for our team','clock'],attention:['attention','Needs attention','warning'],locked:['locked','Not started','lock']};
STATUS.progress=STATUS.working;STATUS.todo=STATUS.locked;
const ICON_SLOT=name=>`<i class="icon-slot" data-icon="${name}" aria-hidden="true"></i>`;
const CHECK_STATUS={verified:'done',reviewed_satisfied:'done',waived:'done',
  queued:'working',processing:'working',pending:'working',result_available:'working',
  // A person on our team decides these; the member has nothing to do (owner, 2 Dec: "Waiting for
  // our team", not "contact support", unless the member must act).
  history_available:'team',record_available:'team',partially_verified:'team',outcome_unknown:'team',unavailable:'team',
  needs_review:'team',reviewed_needs_review:'team',employment_mismatch:'team',not_confirmed:'team',
  reviewed_not_satisfied:'attention'};
export const PLAIN={
  history_available:"We found an earlier employment record. Our team reviews it; you don't need to do anything.",
  record_available:"We found a record to look at. Our team reviews it; you don't need to do anything.",
  outcome_unknown:"We're double-checking this with our partner. You don't need to do anything.",
  unavailable:"This check could not run right now. We will try again; you don't need to do anything.",
  needs_review:"Our team is reviewing this result. You don't need to do anything.",
  partially_verified:"Our team is reviewing this result. You don't need to do anything.",
  reviewed_needs_review:"Our team is reviewing this result. You don't need to do anything.",
  pan_pending:"We're fetching your PAN from DigiLocker. This can take a few minutes.",
  employment_mismatch:"The employment record is different from what you told us. Our team reviews it and will contact you if needed.",
  not_confirmed:"No employment record was found. Our team reviews it; you don't need to do anything.",
  reviewed_not_satisfied:'Our team needs to talk to you about this check. Contact support.',
};
// next-fixes item 2: court and FIR results are collected by our worker (it keeps asking for up to 30 minutes), so the
// calm line says "a few minutes" and the member never has a retrieve button.
const WORKING_NOTE='Checking with our partner, usually a few minutes.';
// next-fixes item 4: the step's own sentence when a person decides next. It used to BE TEAM_NOTE, so the summary card
// showed "Waiting for our team. We will notify you." twice (headline text and note) and again on the Next line.
const TEAM_STEP='Our team is looking at a result.';
const badge=(status,safe,running=false,text)=>{const [tone,label,glyph]=STATUS[status]||STATUS.locked;return `<span class="bgv-badge ${tone}">${running||status==='working'?'<span class="bgv-progress-dot" aria-hidden="true"></span>':''}${ICON_SLOT(glyph)}${safe(text||label)}</span>`;};
// verify-screen-reorg: the roll-up on the "Background checks" fold title. Worst state wins; its own labels (the shared STATUS table is unchanged).
export const ROLLUP_LABEL={attention:'Needs attention',working:'In progress',team:'Waiting for our team',locked:'Not started',done:'Done'};
const ROLLUP_ORDER=['attention','working','team','locked'];
// rows: [{status, optional}] for the checks the member can see. An optional check does not hold the roll-up back unless it needs attention.
export function rollUp(rows){const counted=(rows||[]).filter(r=>!r.optional||r.status==='attention');return ROLLUP_ORDER.find(x=>counted.some(r=>r.status===x))||'done';}
// signup-pay (owner, 1 Dec): DigiLocker returned Aadhaar but the member's DigiLocker has no PAN
// document. One clear screen, one action. Try again reads the same consent session again, so it
// never uses one of the 5 daily DigiLocker tries.
export const PAN_MISSING=`<section class="card pan-missing" id="digilocker-pan-missing" aria-labelledby="pan-missing-title"><h2 id="pan-missing-title">Add your PAN in DigiLocker</h2>
  <p role="status">Your PAN isn't in DigiLocker yet. Open DigiLocker → search 'PAN Verification Record' → get it, then try again.</p>
  <button type="button" class="primary" id="digilocker-pan-retry">Try again</button>
  <p class="hint">Trying again does not use one of your 5 daily DigiLocker tries.</p></section>`;
// One primary button on the whole screen: the current step keeps its primary action; every other
// card's primary becomes secondary (bgv-results 6b).
// Employment screening is switched on only when the server says so (GET /api/v1/verification
// employment_check_enabled, from DHASHU_EMPLOYMENT_CHECK_ENABLED). Otherwise no employment row, PAN prompt or wording.
export const employmentOn=data=>data?.employment_check_enabled===true;
const checkNames=data=>employmentOn(data)?'Employment, court and FIR':'Court and FIR';
const demote=html=>html.replace(/class="([^"]*?)\bprimary\b([^"]*)"/g,'class="$1secondary$2"');
// What is happening right now, in plain words (live region in the header).
export function liveLine(data){
  const s=data?.digilocker?.session, face=data?.face?.state, avatar=data?.avatar?.state;
  if(data?._returnedFrom==='digilocker'&&s?.state==='not_confirmed')return digilocker.CANCELLED;
  if(data?._returning==='digilocker')return 'Receiving your details…';
  if(data?._returning==='face')return 'Checking your live face result…';
  if(DOCUMENT_WORK.includes(s?.state)&&!s?.recovery_required)return 'Receiving your Aadhaar details…';
  if(FACE_WORK.includes(face))return 'Matching your face with Aadhaar…';
  if(['queued','submitting'].includes(avatar))return 'Creating your avatar…';
  if(data?.status?.checks_done||data?.verified)return '';
  if(data?.status?.checks_running)return 'Checks are running in the background.';
  if(data?.status?.checks_running===false)return '';
  const results=(data?.results||[]).filter(r=>!data.environment||r.environment===data.environment);
  const part=(label,ops)=>{const r=results.filter(x=>ops.includes(x.operation)).sort((a,b)=>ops.indexOf(b.operation)-ops.indexOf(a.operation))[0];if(!r)return null;
    return CHECK_WORK.includes(r.state)&&!r.recovery_required?`${label}: searching…`:CHECK_STATUS[r.state]==='done'?`${label}: done`:null;};
  const parts=[part('Court record check',['individual_search','individual_result']),part('FIR check',['fir_search','fir_result']),employmentOn(data)?part('Employment',['current_employer']):null].filter(Boolean);
  return parts.some(p=>p.endsWith('searching…'))?parts.join(' · '):'';
}
export function render({data,safe,busy=false,journey,onboarding=false}) {
  if(checksOff(journey?.user))return `<section class="intro"><span class="eyebrow">VERIFICATION</span><h1 id="verify-title" tabindex="-1">Nothing to do right now</h1></section>
    <section class="card"><p>DhaShu is not asking members to verify at the moment, so every part of the app is open to you. If that changes, we will ask you here first.</p></section>`;
  if(!data)return skeleton();
  const missing=unfinished(data);
  if(missing){
    const name=missing.name||['Vision','Stats','Chemistry'][missing.step]||'your profile';
    return `<section class="intro"><span class="eyebrow">VERIFICATION</span><h1 id="verify-title" tabindex="-1">Finish your profile first</h1></section>
    <section class="card verify-unfinished" data-step-card="profile"><p role="status"><strong>${safe(missing.message||`Finish ${name} first.`)}</strong></p>
      <p class="hint">Payment, DigiLocker and your checks open once Vision, Stats and Chemistry are saved. Nothing is waiting on our team yet.</p>
      <button type="button" class="primary" id="verify-finish-step" data-finish-step="${safe(FINISH_KEYS[missing.step]||'vision')}">Go to ${safe(name)}</button></section>`;
  }
  if(data.verification_paused){
    const title=data.verified?'Your verification':data.signup_submitted?'Profile submitted':'Verification paused';
    const note=data.verified?'You remain verified. New checks are temporarily paused.':'Your saved answers are safe. Matching opens after verification resumes and you are approved.';
    const a=data.avatar;
    const setup=a?.enabled&&!a.avatar?.photo&&(a.can_capture||AVATAR_HOLD.includes(a.state));
    const avatar=setup?`<section id="verification-avatar-body"><h2>Your avatar</h2>${avatarScreen.render({data:a,safe,busy,embedded:true})}</section>`:'';
    return `<section class="intro"><h1>${title}</h1></section><section class="card"><p role="status">${note}</p><p>Verification payments are paused.</p></section>${avatar}`;
  }
  const s=data.digilocker?.session, identity=s?.identity, bundle=data.bundle||{}, employment=employmentOn(data);
  const faceReady=data.face?.operation==='liveness_secure' && data.face?.state==='matched';
  const ageMismatch=identity&&Number.isInteger(bundle.declared_age)&&bundle.declared_age!==identity.age;
  const results=(data.results||[]).filter(r=>!data.environment||r.environment===data.environment);
  function check(op,child,key) {
    const r=results.find(r=>r.operation===child)||results.find(r=>r.operation===op);
    const reviewed=data.plan?.checks?.find(c=>c.key===key||c.check_key===key);
    const state=reviewed?.state?.startsWith('reviewed_')?reviewed.state:r?.state;
    const status=r?.recovery_required?'team':CHECK_STATUS[state]||'locked';
    return {status,running:CHECK_WORK.includes(state)&&!r?.recovery_required,verified_at:r?.verified_at,received_at:r?.received_at,
      plain:PLAIN[state]||'',text:r?.message||(identity&&bundle.consented?'Starting in the background':'Waiting for DigiLocker and consent')};
  }
  const employer=check('current_employer',null,'current_employer'),court=check('individual_search','individual_result','criminal_court'),fir=check('fir_search','fir_result','fir');
  const SHARED={done:'done',running:'working',team:'team',attention:'attention',waiting:'locked'};
  const rDone=key=>results.some(r=>({court:['individual_result','individual_search'],fir:['fir_result','fir_search'],employment:['current_employer']})[key]?.includes(r.operation)&&CHECK_STATUS[r.state]==='done');
  const shared=(info,key)=>{const c=data.status?.checks?.find(x=>x.check===key);if(!c&&!data.verified)return;info.status=data.verified?'done':SHARED[c.state]||info.status;info.running=info.status==='working';
    if(info.status==='done'){if(!rDone(key))info.text='Completed';info.plain=c?.reviewed?'Reviewed by our team.':'';}};
  shared(court,'court');shared(fir,'fir');
  if(!results.some(r=>r.operation==='current_employer')) {
    employer.status=bundle.employment_blocker||(identity&&!bundle.employment_identifier_available&&bundle.pan_state!=='pending')?'attention':identity&&bundle.consented?'working':'locked';
    employer.text=bundle.employment_blocker || (bundle.pan_state==='pending'?PLAIN.pan_pending:!bundle.employment_identifier_available?'PAN required: add your issued PAN document in DigiLocker and share it':'Starting in the background');
  }
  shared(employer,'employment');
  if(data.status?.checks?.find(x=>x.check==='employment')?.required===false&&employer.status==='done'&&!data.verified)employer.plain='Not required for you.';
  const dated=(value,info)=>{const verified=dateTime(info?.verified_at),received=dateTime(info?.received_at);return `${value}${verified?` · Verified ${verified}`:received?` · Received ${received}`:''}`;};
  // quick-fixes item 15: which background checks show comes from the owner's Verification rules (the status part):
  // Off checks are hidden; optional ones say they never delay the member.
  const rule=key=>data.status&&!data.status.error&&Array.isArray(data.status.checks)?data.status.checks.find(c=>c.check===key):undefined;
  const ruled=key=>!(data.status&&!data.status.error&&Array.isArray(data.status.checks)&&data.status.checks.length)||!!rule(key);
  const extra=(key,plain)=>rule(key)?.optional?['Extra check, doesn\'t delay you.',plain].filter(Boolean).join(' '):plain;
  const docStatus=({done:'done',running:'working',team:'team',attention:'attention',waiting:'locked'})[rule('documents')?.state]||'locked';
  const finalRule=data.status?.final_approval||{};
  const row=(name,value,status,running=false,plain='')=>`<div class="bgv-row" data-keep="row-${safe(name)}"><div class="bgv-row-copy"><span class="bgv-label">${safe(name)}</span>${plain?`<div class="bgv-value">${safe(plain)}</div><div class="bgv-value hint">${safe(value)}</div>`:`<div class="bgv-value">${safe(value)}</div>`}</div>${badge(status,safe,running)}</div>`;
  const list=steps(data), here=current(list);
  const keep=(key,html)=>here?.key===key?html:demote(html);
  const pay=data.payment?.flow==='checkout'?(data.payment.can_begin?'':payCard.render({...data.payment,product:'verification',both_pay:false},safe,{id:'verification-pay',title:'Verification payment',busy})):verificationPayment.render(data.payment,safe,busy);
  const foldOpen=(id,auto)=>(data._verificationFolds?data._verificationFolds.includes(id):auto)?'open':'';
  const summary=(title,status,running,label)=>`<summary class="verify-fold-summary"><span class="verify-fold-title">${safe(title)}<span class="visually-hidden">, </span></span>${badge(status,safe,running,label)}<span class="verify-chevron" aria-hidden="true">${ICON_SLOT('expand')}</span></summary>`;
  const stepOf=key=>list.find(x=>x.key===key);
  // verify-screen-reorg: ONE status for the three background checks, on the fold title only. Worst state wins
  // (rollUp). A check the owner switched Off is not in `rows`; an optional one never holds the roll-up back.
  const checkRow=(key,name,info,value)=>ruled(key)?{status:info.status,html:row(name,value,info.status,info.running,extra(key,info.plain))}:null;
  const checkRows=[checkRow('court','Criminal court',court,dated(court.text,court)),checkRow('fir','FIR check',fir,dated(fir.text,fir)),employment?checkRow('employment','Employment record',employer,dated(employer.text,employer)):null,
    rule('documents')?{status:docStatus,html:row('DigiLocker details match',identity?'Name and date of birth on your DigiLocker documents':'From DigiLocker',docStatus,false,extra('documents',''))}:null].filter(Boolean);
  const detailsFold=identity?`<details class="bgv-details verify-details verification-fold has-chevron" id="verification-details" ${foldOpen('verification-details',false)}>
    <summary class="verify-fold-summary"><span class="verify-fold-title">View document details<small>Name, age${identity.gender?', gender':''} and address</small></span><span class="verify-chevron" aria-hidden="true">${ICON_SLOT('expand')}</span></summary>
    ${row('Name',identity.name,'done')}
    ${row('Age',dated(`${identity.age} · Verified from Aadhaar${ageMismatch?` (profile says ${bundle.declared_age})`:''}`,s.field_verifications?.dob),ageMismatch?'attention':'done')}
    ${identity.gender?row('Gender',identity.gender+' · Updated from Aadhaar','done'):''}
    ${row('Document address',identity.document_address,'done')}
    <p class="hint">The document address does not confirm your current residence. Your date of birth stays private.</p>
    ${employment?`<p>PAN: ${safe(({received:'Received from DigiLocker',pending:PLAIN.pan_pending,not_shared:'Not shared through DigiLocker',unavailable:PLAIN.outcome_unknown,needs_review:'Our team is reviewing it'})[bundle.pan_state]||'Not requested in this consent session')}</p>`:''}
    ${s.received_at||s.updated_at?`<p class="hint">Received ${safe(dateTime(s.received_at||s.updated_at))}</p>`:''}
  </details>`:'';
  const digiBody=identity?`${detailsFold}
    ${s.can_request_photo?`<details class="bgv-details"><summary>Share a fresh Aadhaar photo through DigiLocker</summary>${demote(digilocker.render(data.digilocker,safe,true))}</details>`:''}
    ${employment&&bundle.pan_retry_available?keep('digilocker',PAN_MISSING):''}`
    :stepOf('digilocker').status==='locked'?'':keep('digilocker',digilocker.render(data.digilocker,safe,true));
  const faceBody=identity?`${keep('face',faceMatch.render(data.face,safe,true))}
    ${['not_matched','unknown','outcome_unknown','unavailable','expired'].includes(data.face?.state)&&!data.face?.can_retry&&!data.face?.can_restart?`<p class="hint">${data.face?.state==='not_matched'?'This does not mean your identity failed.':PLAIN.outcome_unknown}</p>`:''}`:'';
  const avatarBody=stepOf('avatar').status==='locked'?'':`<div id="verification-avatar-body">${data.avatar?keep('avatar',avatarScreen.render({data:data.avatar,safe,busy,embedded:true})):'<p>Avatar status unavailable.</p>'}</div>`;
  const consent=identity&&bundle.enabled&&!bundle.consented&&!data.verified;
  const hasResults=checkRows.some(r=>['done','team','attention'].includes(r.status));
  const retry=data._statusError||data.payment?.state==='unavailable'||(faceReady&&data.avatar?.state==='unavailable')||list.some(step=>step.status==='attention');
  const checksBody=consent?`<form id="bgv-bundle-form"><p>${checkNames(data)} checks</p><label class="bgv-consent"><input type="checkbox" name="consent" required> ${safe(bundle.consent_text)}</label><button type="submit" class="primary">Start relevant checks</button>${employment?'<p class="hint">Employment screening requires your issued PAN document from DigiLocker. Aadhaar alone does not supply PAN.</p>':''}</form>`:
    `<section aria-label="Verification checklist" aria-live="polite">
      ${stepOf('checks').status==='working'?`<p class="hint">${WORKING_NOTE}</p>`:stepOf('checks').status==='team'?'<p class="hint">We will notify you.</p>':''}
      ${checkRows.map(r=>r.html).join('\n')}
      ${stepOf('checks').status==='working'&&!avatarScreen.generating(data.avatar)&&!retry?`<button type="button" id="bgv-check-refresh" class="secondary" ${busy?'disabled':''}>Check for updates</button>`:''}
    </section>
    ${hasResults?`<details class="bgv-details verify-details verification-fold has-chevron" id="verification-hints" ${foldOpen('verification-hints',false)}>
      <summary class="verify-fold-summary"><span class="verify-fold-title">How to read these results</span><span class="verify-chevron" aria-hidden="true">${ICON_SLOT('expand')}</span></summary>
      <p class="hint">Your name is revealed later in the matching journey.</p>
      ${employment?'<p class="hint">An earlier employment record does not confirm where you work now.</p>':''}
      <p class="hint">Each check has its own result. A completed search with no records means that search returned nothing. It is not a full criminal clearance.</p>
    </details>`:''}`;
  const bodies={payment:paymentFree(data)?'':pay,digilocker:digiBody,face:faceBody,avatar:avatarBody,checks:checksBody};
  const paymentSkipped=paymentFree(data);
  const stepCards=list.map(step=>{
    const {key,status}=step;
    const title=key==='avatar'?'Your avatar':step.name;
    const preparing=key==='face'&&data._returning==='digilocker'&&stepOf('payment').status==='done';
    const waitingForFace=key==='face'&&stepOf('digilocker').status==='done'&&status!=='done'&&(
      status==='working'||status==='team'||data.face?.state==='pending'||!data.face||
      (['not_started','reset'].includes(data.face.state)&&(!data.face.reference_ready||!data.face.can_request)));
    const refreshFace=preparing||waitingForFace
      ? `<button type="button" id="verify-face-refresh" aria-label="Refresh live face check" ${busy?'disabled':''}>${ICON_SLOT('refresh')}</button>` : '';
    if(preparing){
      return `${refreshFace}<details open class="verification-fold has-chevron" id="verification-face" data-step-card="face">
        ${summary(title,'working',false,'Preparing')}<p role="status">Preparing your face check. Waiting for your DigiLocker photo…</p></details>`;
    }
    if(status==='locked'&&(key!=='checks'||!identity||stepOf('payment').status!=='done')){
      return `<button type="button" class="verify-lock" data-step-go="${key}" aria-disabled="true" aria-label="${safe(title+' · '+step.text)}"><span>${safe(title)}</span>${ICON_SLOT('lock')}</button>`;
    }
    const id='verification-'+key;
    const label=key==='payment'&&paymentSkipped?'Not required':status==='working'?'In progress':undefined;
    const auto=(here?.key===key&&key!=='checks')||status==='attention'||(key==='checks'&&consent)||(key==='digilocker'&&identity&&here?.key==='face');
    return `${refreshFace}<details class="verification-fold has-chevron${status==='done'?' verify-done':''}" id="${id}" data-step-card="${key}" ${foldOpen(id,auto)}>
      ${summary(title,status,false,label)}
      ${bodies[key]||`<p class="hint">${safe(step.text)}</p>`}
    </details>`;
  });
  const complete=list.every(step=>step.status==='done');
  const approved=settledVerified(data);
  const waiting=!data.verified&&complete&&finalRule.enabled&&finalRule.waiting&&!finalRule.approved;
  const running=stepOf('payment').status==='done'&&processing(data);
  const live=stepOf('payment').status==='done'&&(identity&&!consent||DOCUMENT_WORK.includes(s?.state)||data._returnedFrom||data._returning)?liveLine(data):'';
  const checksInProgress=stepOf('checks').status==='working';
  return `<div class="bgv-compact verify-flow">
    <h1 class="visually-hidden" id="verify-title">Your verification</h1>
    ${pageExplainer('verify',safe)}
    ${ageMismatch?`<div class="verify-age-alert" role="status" data-keep="age-alert">${badge('attention',safe)}<span>Your profile age is different. Your profile now uses your Aadhaar age.</span></div>`:''}
    ${sequence(data,safe,list,stepCards)}
    <div class="verify-live${checksInProgress&&!data._statusError?' visually-hidden':''}" id="verify-live"  role="status" aria-live="polite">${data._statusError?safe(data._statusError):live||running?`<span class="bgv-progress-dot" aria-hidden="true"></span>${safe(live||'Status updates automatically.')}`:''}</div>
    ${!approved&&!avatarScreen.generating(data.avatar)&&(retry||running&&!checksInProgress)?`<button type="button" id="bgv-refresh" class="secondary" ${busy?'disabled':''}>Check for updates</button>`:''}
    ${data.verified&&avatarPending(data.avatar)?'<p class="hint">Finish your avatar first. Home opens right after.</p>':''}
    ${approved||waiting?`<section class="card verify-final ${approved?'is-done':''}" data-step-card="verified"><div class="verify-card-head"><h2>Final approval</h2>${approved?`<span class="bgv-badge good verify-verified-chip">${ICON_SLOT('check')}Approved</span>`:badge('team',safe)}</div>
    ${approved?`${data.verified_at?`<p>Approved on ${safe(dateTime(data.verified_at))}.</p>`:''}${onboarding?'':'<button type="button" class="primary" id="verify-go-home">Go to Home</button>'}`:'<p>We’ll let you know when our team finishes the review.</p>'}</section>`:''}
    ${!data.enabled?'<p>Verification checks are not enabled yet.</p>':''}</div>`;
}
function current(list){return list.find(x=>['turn','attention'].includes(x.status))||list.find(x=>['working','team'].includes(x.status))||null;}
export function skeleton(){
  return `<div class="bgv-compact verify-flow" data-skeleton aria-busy="true"><span class="visually-hidden" role="status">Loading your verification…</span>
    <header class="verify-here"><span class="sk sk-line" style="width:40%"></span><span class="sk sk-title" style="width:70%"></span><span class="sk sk-line" style="width:90%"></span></header>
    <section class="card verify-stepper"><ol class="verify-steps">${[1,2,3,4,5].map(()=>'<li class="verify-step"><span class="sk sk-dot"></span><span class="sk sk-line" style="width:60%"></span></li>').join('')}</ol></section>
    <section class="card"><span class="sk sk-line" style="width:50%"></span><span class="sk sk-line" style="width:80%"></span></section></div>`;
}
// bgv-results 6b: success moment when a step turns Done (check draws in via CSS + one light haptic),
// and a live poll every 5 s while something is running (stops when idle or hidden).
let lastDone=null, lastHere=null, pollTimer=null, lastPollSig=null, samePolls=0;
const haptics=createHaptics({native:!!globalThis.Capacitor?.isNativePlatform?.()});
// next-fixes item 10: 5 s while the status is moving, backing off to 10, 20 and then 30 s while each answer is the
// same as the last (a court search can take minutes); paused while the app is hidden; any change starts at 5 s again.
export const POLL_GAPS=[5000,10000,20000,30000];
export function pollGap(same){return POLL_GAPS[Math.min(Math.max(same,0),POLL_GAPS.length-1)];}
export function schedulePoll(data,win=globalThis){
  if(pollTimer){win.clearTimeout?.(pollTimer);pollTimer=null;}
  if(!processing(data)||win.document?.hidden){lastPollSig=null;samePolls=0;return false;}
  const sig=JSON.stringify(data,(k,v)=>(k.startsWith('_')?undefined:v));   // the server's answer, not local UI state
  samePolls=sig===lastPollSig?samePolls+1:0; lastPollSig=sig;
  pollTimer=win.setTimeout?.(()=>{pollTimer=null;win.dispatchEvent?.(new CustomEvent('dhashu:verify-poll'));},pollGap(samePolls));
  return true;
}
export function celebrate(root,data){
  const done=new Set(steps(data||{}).filter(x=>x.status==='done').map(x=>x.key));
  const fresh=lastDone?[...done].filter(k=>!lastDone.has(k)):[];
  lastDone=done;
  for(const key of fresh)root.querySelector?.(`.verify-step[data-step="${key}"]`)?.classList.add('just-done');
  // item 7 extra: a step that turns Done during a background refresh is not the member's own action: no haptic
  // (the check still draws in).
  return fresh;
}
export function advanceTo(root,key){
  const card=root.querySelector?.(`[data-step-card="${key}"]`);
  if(!card)return false;
  if(card.tagName==='DETAILS')card.open=true;
  card.classList?.add('just-arrived');
  const still=globalThis.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
  card.scrollIntoView?.({behavior:still?'auto':'smooth',block:'start'});
  card.setAttribute?.('tabindex','-1');card.focus?.({preventScroll:true});
  return true;
}
// dec3 phone fixes C: arriving from "Go to identity & background checks": bring the member's own step into view, open.
export function goToTurn(root,data){if(data?.verification_paused)return false;const here=current(steps(data||{}));return here&&['turn','attention'].includes(here.status)?advanceTo(root,here.key):false;}
export function bind(root,ctx) {
  const finish=root.querySelector('#verify-finish-step');
  if(finish){   // Fix 1: open the unsaved step (sign-up's navigateTo opens its own step)
    finish.addEventListener('click',()=>{try{Promise.resolve(ctx.navigateTo?.(finish.dataset.finishStep)).catch(e=>ctx.run?.(async()=>{throw e;}));}catch(e){ctx.run?.(async()=>{throw e;});}});
    return;
  }
  if(ctx.data?.verification_paused){
    const panel=root.querySelector('#verification-avatar-body');
    if(panel)avatarScreen.bind(panel,{session:ctx.session,run:ctx.run,embedded:true,data:ctx.data.avatar,
      patch:avatar=>ctx.patch({...ctx.data,avatar})});
    return;
  }
  const {session,run,patch}=ctx;
  const follow=summaries.get(ctx.data);
  if(follow&&!ctx.busy){
    const card=root.querySelector('#verification-face');
    follow.then(fresh=>{
      if(!card?.isConnected||card.querySelector('input:checked')||ctx.data._verificationEditing)return;
      patch({...fresh,_verificationFolds:ctx.data._verificationFolds});
      ctx.rerender?.();
    }).catch(()=>{}); // Normal polling and manual refresh remain available.
  }
  if(ctx.busy)root.querySelectorAll?.('button,input,select,textarea').forEach(el=>{el.disabled=true;});
  const refresh=async(openFace=false)=>{
    const next=await load(session);
    const folds=[...root.querySelectorAll?.('.verification-fold[open]')||[]].map(e=>e.id);
    if(openFace&&next.face?.state!=='matched'&&!folds.includes('verification-face'))folds.push('verification-face');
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
  // A member's tap is the ONLY thing that scrolls this screen (bgv-results "Scroll jump").
  root.querySelectorAll?.('[data-step-go]').forEach(b=>b.addEventListener('click',()=>{
    const key=b.dataset.stepGo, step=steps(ctx.data||{}).find(x=>x.key===key), note=root.querySelector('#verify-step-note');
    const say=text=>{if(note)note.textContent=text;if(ctx.data)ctx.data._verifyStepNote=text;};   // 4 Dec (item 8): kept across re-render
    if(step?.status==='locked'){say(`${step.name} is locked. ${step.text}`);return;}
    const target=root.querySelector(`[data-step-card="${key}"]`);
    if(!target||!target.textContent.trim()){say(`${step?.name||'This step'}: ${step?.text||''}`);return;}
    say('');
    if(target.tagName==='DETAILS')target.open=true;
    target.scrollIntoView?.({behavior:matchMedia?.('(prefers-reduced-motion: reduce)')?.matches?'auto':'smooth',block:'start'});
    target.setAttribute('tabindex','-1');target.focus?.({preventScroll:true});
  }));
  root.querySelectorAll?.('.verification-fold').forEach(section=>section.addEventListener('toggle',()=>{if(ctx.data)ctx.data._verificationFolds=[...root.querySelectorAll('.verification-fold[open]')].map(e=>e.id);}));
  root.querySelectorAll?.('details[data-step-card] > summary').forEach(summary=>summary.addEventListener('click',()=>{
    const note=root.querySelector('#verify-step-note');
    if(note)note.textContent='';
    if(ctx.data)ctx.data._verifyStepNote='';
  }));
  const avatarRoot=root.querySelector('#verification-avatar-body');
  if(avatarRoot&&ctx.data?.avatar)avatarScreen.bind(avatarRoot,{session,run,embedded:true,data:ctx.data.avatar,patch:avatar=>{
    patch({...ctx.data,avatar:{...avatar,face:ctx.data.face},_verificationFolds:[...root.querySelectorAll('.verification-fold[open]')].map(e=>e.id)});
  }});
  faceMatch.bind(root,{session,run},ctx.data?.face,refresh);
  // bgv-results 6c: DigiLocker closed in the in-app browser (back / X): refresh like the return link does.
  digilocker.bind(root,{session,run,data:ctx.data?.digilocker,patch:async()=>refresh(),onReturn:async()=>{
    patch({...ctx.data,_returning:'digilocker'});ctx.rerender?.();
    patch(await load(session,{digilockerReturn:true,previous:ctx.data}));
  }});
  root.querySelector('#bgv-check-refresh')?.addEventListener('click',()=>run(refresh));
  root.querySelector('#bgv-refresh')?.addEventListener('click',()=>run(refresh));
  root.querySelector('#verify-face-refresh')?.addEventListener('click',()=>run(()=>refresh(true)));
  root.querySelector('#verify-go-home')?.addEventListener('click',()=>{try{Promise.resolve(need('navigateTo')('dashboard')).catch(shown);}catch(e){shown(e);}});
  root.querySelector('#digilocker-pan-retry')?.addEventListener('click',()=>run(async()=>{await session.post('/api/v1/verification/digilocker/pan-retry',{});await refresh();}));
  root.querySelectorAll?.('form input,form select,form textarea').forEach(input=>input.addEventListener('input',()=>{ctx.data._verificationEditing=true;}));
  const form=root.querySelector('#bgv-bundle-form');
  form?.addEventListener('submit',event=>{
    event.preventDefault();
    const body={session_id:ctx.data.bundle.session_id,consent:form.elements.consent.checked,consent_version:ctx.data.bundle.consent_version};
    run(async()=>{await session.post('/api/v1/verification/bundle',body);await refresh();});
  });
  if(ctx.data&&!ctx.busy){
    const fresh=celebrate(root,ctx.data);
    // dec3 (P0): DigiLocker details arrived because the member came back from DigiLocker: move on to
    // the live face check by itself (open it, bring it into view, focus it). Never on a background poll.
    if(fresh.includes('digilocker')&&ctx.data._returnedFrom==='digilocker')advanceTo(root,'face');
    // verify-screen-reorg: only the current step has an open card. The hosts rebuild the open list from the screen on every
    // poll, so a step that becomes current (or Done) is opened (or closed) here, once, when the current step changes.
    const here=current(steps(ctx.data));
    if(here?.key!==lastHere){
      const fold=key=>key?root.querySelector?.(`details[data-step-card="${key}"]`):null;
      const was=fold(lastHere), now=fold(here?.key);
      if(was&&was.classList?.contains('verify-done')&&was.open&&!(lastHere==='digilocker'&&here?.key==='face'))was.open=false;
      if(now&&(here.key!=='checks'||['attention','turn'].includes(here.status))&&!now.classList?.contains('verify-done')&&!now.open)now.open=true;
      lastHere=here?.key??null;
    }
    schedulePoll(ctx.data);
  }
}

// payments-verify B1 + bgv-results 6b: one clear stepper, in this order, each step with ONE status
// from STATUS, one plain sentence and at most one action (the action lives in the step's own card).
const paymentFree=data=>data.payment?.required===false||data.payment?.state==='not_required';
export function steps(data){
 const s=data.digilocker?.session, identity=!!s?.identity;
 const paid=paymentFree(data)||!data.payment?.required||data.payment.can_begin;
 const face=data.face?.state, live=data.face?.operation==='liveness_secure'&&face==='matched';
 const avatar=data.avatar?.state, avatarDone=!!data.avatar?.regenerating||avatar==='accepted', avatarRunning=!avatarDone&&['queued','submitting'].includes(avatar);
 const results=(data.results||[]).filter(r=>!data.environment||r.environment===data.environment);
 const doneState=r=>['verified','reviewed_satisfied','waived'].includes(r.state);
 const status=data.status&&!data.status.error?data.status:null;
 const checkOps=[...(employmentOn(data)?['current_employer']:[]),['individual_search','individual_result'],['fir_search','fir_result']];
 const checksDone=status?!!status.checks_done:identity&&data.bundle?.consented&&checkOps.every(op=>results.some(r=>(Array.isArray(op)?op.includes(r.operation):r.operation===op)&&doneState(r)));
 const checkStates=status?.checks?.filter(c=>employmentOn(data)||c.check!=='employment').map(c=>({
   status:({done:'done',running:'working',team:'team',attention:'attention'})[c.state]||'locked',optional:c.optional
 }))||[];
 const fallback=checkOps.map(ops=>{
   const result=[ops].flat().reverse().map(op=>results.find(r=>r.operation===op)).find(Boolean);
   return {status:result?.recovery_required?'team':CHECK_STATUS[result?.state]||'locked'};
 });
 const checkStatus=!paid||!identity?'locked':data.bundle?.enabled&&!data.bundle.consented?'turn':
   checksDone?'done':checkStates.length?rollUp(checkStates):status?.checks_running?'working':rollUp(fallback);
 const payState=data.payment?.state;
 const dlState=s?.state;
 const list=[
  {key:'payment',name:'Payment',status:paid?'done':['pending','checkout'].includes(payState)?'working':['failed','cancelled'].includes(payState)?'attention':'turn',
   text:paymentFree(data)?'Payment is not required.':paid?'Your verification payment is confirmed.':payState==='pending'?'We are confirming your payment.':payState==='failed'?'Your payment did not go through. Try again below.':payState==='cancelled'?'You cancelled the payment. Try again when ready.':'Pay once to start your verification.'},
  {key:'digilocker',name:'DigiLocker (Aadhaar)',status:!paid?'locked':identity?'done':s?.recovery_required?'team':['creating','retrieving','pending'].includes(dlState)?'working':['not_confirmed','expired','unavailable','needs_review'].includes(dlState)?'attention':'turn',
   text:!paid?'Opens after the payment.':identity?'Aadhaar details received.':dlState==='awaiting_consent'&&s?.setup_pending?digilocker.SETUP:s?.recovery_required?PLAIN.outcome_unknown:dlState==='not_confirmed'?(data._returnedFrom==='digilocker'?digilocker.CANCELLED:'DigiLocker was cancelled or not finished. Try again below.'):dlState==='expired'?'Your link expired. Create a new one below.':dlState==='unavailable'?'DigiLocker could not verify Aadhaar right now. Try again below when it says so.':['creating','retrieving'].includes(dlState)?'Getting your details from DigiLocker…':dlState==='awaiting_consent'?'Finish sharing in DigiLocker, then come back to the app.':'Share your Aadhaar details and photo from DigiLocker.'},
  {key:'face',name:'Live face check',status:!identity?'locked':live?'done':face==='not_matched'?'attention':['queued_create','creating','queued_get','retrieving'].includes(face)?'working':['unknown','outcome_unknown'].includes(face)?'team':'turn',
   text:!identity?'Opens after DigiLocker.':live?'Your live face check passed.':face==='not_matched'?(data.face?.can_retry?'It did not match this time. Read the tips and try again below.':'It did not match. Try again tomorrow, or contact support.'):['unknown','outcome_unknown'].includes(face)?PLAIN.outcome_unknown:'A short selfie video, compared with your Aadhaar photo.'},
  {key:'avatar',name:'Avatar',status:!live?'locked':avatarDone?'done':avatarRunning?'working':'turn',
   text:!live?'Opens after the live face check.':avatarDone?'Your avatar is ready.':avatarRunning?'Your avatar is being made.':'Review your verified selfie and create your avatar.'},
  {key:'checks',name:'Background checks',status:checkStatus,
   text:checkStatus==='done'?'All checks are complete.':checkStatus==='team'?TEAM_STEP:checkStatus==='attention'?'One check needs you. See it below.':checkStatus==='working'?`${checkNames(data)} checks are running.`:`${checkNames(data)} checks start automatically after DigiLocker and your consent.`},
 ];
 // dec3 phone fixes A4 (owner, 3 Dec): the server says whose move it is (member_state). A member-scoped failure or a
 // check past its time is the member's Try again (Needs attention, one calm line), never "Waiting for our team"; a
 // real Signzy pause is Working… with its own line (it continues by itself). Only member_state 'team' waits for us.
 const dms=data.digilocker?.member_state, dlStep=list.find(x=>x.key==='digilocker');
 if(paid&&!identity&&dms){
  if(s?.error_code==='underage'){dlStep.status='attention';dlStep.text=data.digilocker.user_message||s.message;}
  else if(dms==='retry'){dlStep.status='attention';dlStep.text=data.digilocker.user_message||dlStep.text;}
  else if(dms==='paused'){dlStep.status='working';dlStep.text=data.digilocker.user_message||dlStep.text;}
  else if(dms==='working'&&dlStep.status==='team'){dlStep.status='working';}
 }
 if(!paid&&!data.verified)for(const step of list.slice(1))step.status='locked';
 const ms=data.face?.member_state, faceStep=list.find(x=>x.key==='face');
 if(paid&&identity&&!live&&ms){
  if(ms==='retry'||(data.face?.timed_out&&data.face?.can_restart)){faceStep.status='attention';faceStep.text=data.face.user_message||'It did not finish this time. Tap Try again below.';}
  else if(ms==='paused'){faceStep.status='working';faceStep.text=data.face.user_message||faceStep.text;}
  else if(ms==='working'&&faceStep.status==='team'){faceStep.status='working';}
 }
 // quick-fixes bug 5: a verified member is approved: every step is Done, whatever an old row still says.
 // dec3 (P0): except a step the member is still part of (the avatar being made or waiting for a pick).
 if(data.verified)for(const x of list){if(x.key==='avatar'&&(AVATAR_HOLD.includes(avatar)||data.avatar?._stagedSelfie))continue;x.status='done';x.text={payment:paymentFree(data)?'Payment is not required.':'Your verification payment is confirmed.',digilocker:'Aadhaar details received.',face:'Your live face check passed.',avatar:'Your avatar is ready.',checks:'All checks are complete.'}[x.key];}
 return list;
}
export function sequence(data,safe,list=steps(data),cards=[]){
 const done=list.filter(x=>x.status==='done').length;
 return `<section data-keep="here" class="card verification-sequence" id="verification-steps">
  <div class="verify-card-head"><h2 id="verify-steps-title">Your steps</h2><strong>${done} of ${list.length} done</strong></div>
  <div class="verify-progress" role="progressbar" aria-valuemin="0" aria-valuemax="${list.length}" aria-valuenow="${done}" aria-label="Verification progress"><span style="width:${Math.round(done*100/list.length)}%"></span></div>
  <ol class="verify-steps">${list.map((step,i)=>`<li class="verify-step is-${step.status}" data-step="${step.key}">${cards[i]??safe(step.name)}</li>`).join('')}</ol>
  <p class="hint" id="verify-step-note" role="status" aria-live="polite">${safe(data._verifyStepNote||'')}</p>
 </section>`;
}
