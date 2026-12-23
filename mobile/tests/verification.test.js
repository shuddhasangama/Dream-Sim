import test from 'node:test';
import assert from 'node:assert/strict';
import { render, load, bind, processing, canAutoRefresh } from '../src/screens/verification.js';
const safe = v=>String(v??'').replaceAll('<','&lt;').replaceAll('>','&gt;');
test('verification shows no developer text and explains an unavailable check plainly',()=>{
  // payments-verify B2 (behaviour replaced): "Sandbox testing" was developer text; the unified
  // status label plus a plain sentence replaces the "Check unavailable" badge.
  const html=render({safe,data:{enabled:true,environment:'preproduction',digilocker:{session:{identity:{age:30}}},checks:{pan_simple:'Name and DOB'},
    consent_text:'Consent',results:[{operation:'individual_search',environment:'preproduction',state:'unavailable',message:'<private>'}]}});
  assert.doesNotMatch(html,/Sandbox|Overall account approval is separate/);
  assert.match(html,/This check could not run right now/);
  // owner icon rule (1 Dec; deliberately changed): status labels are the word + our SVG icon, never emoji.
  // bgv-results 6b (owner, 2 Dec redesign; deliberately changed): a check our team handles reads
  // "Waiting for our team" with the clock icon (was "In progress"). Still the word + our icon.
  assert.match(html,/data-icon="clock" aria-hidden="true"><\/i>Waiting for our team/);
  assert.ok(!html.includes('<private>'));
  assert.match(html,/Verification checklist/);
  assert.doesNotMatch(html,/bgv-form|name="address"/);
});
test('disabled verification exposes no submission form',()=>{
  assert.ok(!render({safe,data:{enabled:false,checks:{},results:[]}}).includes('bgv-form'));
});
test('verification reads only own status and binds with root/context signature',async()=>{
  // signup-pay (owner, 1 Dec; behaviour deliberately changed): one summary request when the
  // server has it; the same seven own-status reads as before when it answers 404.
  const calls=[];
  await load({get:async p=>calls.push(p)});
  assert.deepEqual(calls,['/api/v1/verification/summary']);
  const old=[];
  await load({get:async p=>{old.push(p);if(p.endsWith('/summary'))throw {status:404};return {};}});
  assert.deepEqual(old,['/api/v1/verification/summary','/api/v1/verification','/api/v1/verification/digilocker','/api/v1/verification/plan','/api/v1/verification/liveness','/api/v1/profile/liveness','/api/v1/profile/avatar','/api/v1/verification/payment']);
  assert.doesNotThrow(()=>bind({querySelector:()=>null},{session:{},run:()=>{},patch:()=>{}}));
});

test('compact checklist uses received identity, flags age difference and never invents clearance',()=>{
  // employment screening switched on (server flag): the PAN prompt for the employment check shows.
  const html=render({safe,data:{employment_check_enabled:true,enabled:true,environment:'preproduction',bundle:{declared_age:34,consented:true,pan_state:'not_shared'},digilocker:{session:{state:'complete',identity:{name:'<private>',age:42,dob:'1984-01-01',document_address:'<address>'}}},results:[{operation:'fir_result',environment:'preproduction',state:'needs_review',message:'Review needed'}]}});
  // payments-verify B2/B3 (labels replaced): one status set; age shown as "Age · Verified from Aadhaar", never the DOB.
  assert.match(html,/data-icon="warning" aria-hidden="true"><\/i>Needs attention/);assert.match(html,/profile says 34/);assert.match(html,/PAN required:/);
  assert.match(html,/42 · Verified from Aadhaar/);assert.doesNotMatch(html,/1984-01-01/);
  assert.doesNotMatch(html,/<private>|<address>|None found|Live face match/);
  // bgv-results 6b (deliberately changed): a step that has not begun reads "Not started" (was "To do").
  assert.match(html,/Not started/);assert.match(html,/View document details/);
  // verify-screen-reorg: the age alert is outside the fold, Name and Document address inside it.
  const fold=html.indexOf('id="verification-details"');
  assert.ok(html.indexOf('Your profile age is different.')<fold);
  assert.ok(html.indexOf('Document address',fold)>fold&&html.indexOf('>Name<',fold)>fold);
});

test('exact zero results show Verified and historical employer shows History found',()=>{
  const html=render({safe,data:{employment_check_enabled:true,enabled:true,environment:'preproduction',digilocker:{session:{identity:{age:30}}},bundle:{consented:true,employer_declared:true},results:[{operation:'current_employer',environment:'preproduction',state:'history_available',message:'Last recorded employer: Synthetic Ltd (2021 to 2022). Current employment is not established.'},{operation:'individual_result',environment:'preproduction',state:'verified',message:'Verified: completed exact search returned zero cases.'},{operation:'fir_result',environment:'preproduction',state:'verified',message:'Verified: completed exact search returned zero cases.'}]}});
  // payments-verify B2 (labels replaced): "History found" becomes a plain sentence; verified checks show Done (with the check icon).
  assert.match(html,/We found an earlier employment record/);assert.match(html,/Last recorded employer/);const checklist=html.slice(html.indexOf('aria-label="Verification checklist"'));assert.equal((checklist.slice(0,checklist.indexOf('</section>')).match(/bgv-badge good"><i class="icon-slot" data-icon="check" aria-hidden="true"><\/i>Done/g)||[]).length,2);
  assert.doesNotMatch(html,/Final BGV review is pending/);
});


test('background work shows progress without refresh or duplicate avatar actions',()=>{
 const data={enabled:true,results:[{operation:'fir_search',state:'queued'}],digilocker:{enabled:true,session:{state:'retrieving'},consent_text:'Consent'},avatar:{enabled:true,state:'submitting',can_capture:true,options:[]},face:{enabled:true,state:'queued_get',operation:'liveness_secure',message:'Retrieving',can_complete:true}};
 const html=render({safe,data});
 assert.match(html,/Connect DigiLocker/);assert.doesNotMatch(html,/Verification checklist|Checks are running in the background/);
 assert.match(html,/Aadhaar is required/);assert.doesNotMatch(html,/PAN is required for employment screening/);
 assert.doesNotMatch(html,/id="avatar-refresh"/);
 assert.match(html,/Receiving your Aadhaar details/);
 assert.doesNotMatch(html,/id="(?:bgv-refresh|face-match-refresh|avatar-camera|avatar-generate|face-hosted-complete)"/);
 assert.equal(processing(data),true);assert.equal(canAutoRefresh({...data,_verificationEditing:true}),false);
});

test('an unrelated avatar outage does not block verification reads',async()=>{
 const result=await load({get:async path=>{if(path.endsWith('/avatar'))throw {status:503};return {};}});
 assert.equal(result.avatar.state,'unavailable');
});

test('available identity-bound PAN allows scheduling without employer declaration',()=>{
 const html=render({safe,data:{employment_check_enabled:true,enabled:true,digilocker:{session:{identity:{age:30}}},bundle:{consented:true,pan_state:'not_shared',employer_declared:true,employment_identifier_available:true,mobile_available:false},results:[]}});
 assert.match(html,/Starting in the background/);assert.doesNotMatch(html,/PAN wasn|Mobile wasn/);
});


test('employment no longer asks for an employer and preserves owner-only result text',()=>{
 const html=render({safe,data:{employment_check_enabled:true,enabled:true,bundle:{enabled:true,consented:true},digilocker:{session:{identity:{age:30}}},results:[{operation:'current_employer',state:'history_available',message:'Latest recorded employer: Example Ltd',received_at:'2026-11-15T06:00:00Z'}]}});
 assert.match(html,/Example Ltd/);assert.match(html,/Received/);
 assert.doesNotMatch(html,/name="employer"|Save employer/);
});

test('employment screening switched off: no employment row, PAN prompt or employment wording',()=>{
 // DHASHU_EMPLOYMENT_CHECK_ENABLED off (the default): the server sends employment_check_enabled:false and no PAN fields.
 const data={employment_check_enabled:false,enabled:true,environment:'preproduction',bundle:{enabled:true,consented:false,consent_text:'Consent',pan_retry_available:true,pan_state:'not_shared'},
  digilocker:{session:{state:'complete',identity:{name:'T',age:30,document_address:'A'}}},results:[{operation:'individual_search',environment:'preproduction',state:'queued'},{operation:'current_employer',environment:'preproduction',state:'history_available',message:'Latest recorded employer: Example Ltd'}]};
 const html=render({safe,data});
 assert.doesNotMatch(html,/Employment|employment|PAN|Example Ltd|digilocker-pan-retry/);
 assert.match(html,/bgv-bundle-form/);
 const after=render({safe,data:{...data,bundle:{...data.bundle,consented:true}}});
 assert.match(after,/Criminal court/);assert.match(after,/FIR check/);
 assert.match(html,/Court and FIR checks/);
});

test('interrupted processing stops the spinner and exposes recovery guidance',()=>{
 const data={digilocker:{session:{identity:{age:30}}},results:[{operation:'fir_result',state:'processing',recovery_required:true,message:'Support must reconcile'}]};
 assert.equal(processing(data),false);assert.match(render({safe,data}),/Support must reconcile/);
});

test('live face unlocks avatar while court work continues, in order',()=>{
 const base={enabled:true,bundle:{consented:true},digilocker:{session:{identity:{name:'Test',age:30}}},face:{operation:'liveness_secure',state:'matched'},avatar:{enabled:true,state:'not_started',can_capture:true,options:[]},results:[{operation:'fir_search',state:'queued'}]};
 const html=render({safe,data:base});
 assert.ok(html.indexOf('id="verification-face"')<html.indexOf('id="verification-avatar"'));
 assert.ok(html.indexOf('id="verification-avatar"')<html.indexOf('aria-label="Verification checklist"'));
 assert.match(html,/data-step-card="avatar" open/);
 const locked=render({safe,data:{...base,face:{operation:'liveness_secure',state:'not_started'}}});
 // verify-screen-reorg: a locked step renders no card at all; its stepper row says why.
 assert.doesNotMatch(locked,/id="verification-avatar"/);assert.match(locked,/Opens after the live face check\./);
 assert.doesNotMatch(locked,/id="avatar-generate"/);
});

test('payments-verify B1: one stepper, five steps in order, one status each, locked until the previous step',()=>{
  const html=render({safe,data:{enabled:true,payment:{required:true,can_begin:false,flow:'checkout',state:'not_paid',amount:199900,currency:'INR',label:'Verification',unlocks:'Opens DigiLocker',test_payment:true,links:{refund_policy:'/refund-policy'}},results:[]}});
  const keys=[...html.matchAll(/data-step="([^"]+)"/g)].map(m=>m[1]);
  assert.deepEqual(keys,['payment','digilocker','face','avatar','checks']);
  assert.equal((html.match(/class="verify-lock"/g)||[]).length,4);
  assert.doesNotMatch(html,/Final approval|Waiting for our team|View document details|How to read these results|bgv-refresh/);
  assert.match(html,/Test payment/);assert.match(html,/Pay ₹1,999/);
  assert.doesNotMatch(html,/(\d)\. \./);                     // no "4. 4." double numbering
  assert.doesNotMatch(html,/[3-6]\. (Live face|Your avatar|Background|Final)/);
});
test('payments-verify B2: PAN pending and an uncertain outcome get plain sentences',()=>{
  const html=render({safe,data:{employment_check_enabled:true,enabled:true,bundle:{consented:true,pan_state:'pending'},digilocker:{session:{state:'complete',identity:{name:'T',age:30}}},results:[{operation:'fir_result',state:'outcome_unknown',message:'x'}]}});
  assert.match(html,/fetching your PAN from DigiLocker/);
  assert.match(html,/double-checking this with our partner. You don't need to do anything/);
});
test('payments-verify B4: back from DigiLocker retrieves once, only for an open link',async()=>{
  const {retrieveOnReturn}=await import('../src/screens/verification.js');
  const calls=[];const session={post:async(p,b)=>{calls.push([p,b]);return {};}};
  assert.equal(await retrieveOnReturn(session,{session:{id:'s1',state:'awaiting_consent',consent_url:'https://api.digitallocker.gov.in/x'}}),true);
  assert.deepEqual(calls,[['/api/v1/verification/digilocker/sessions/s1/complete',{consent_completed:true}]]);
  assert.equal(await retrieveOnReturn(session,{session:{id:'s1',state:'complete'}}),false);
  assert.equal(await retrieveOnReturn(session,{session:{id:'s1',state:'awaiting_consent'}}),false);   // already retrieved once
  assert.equal(calls.length,1);
});

test('signup hides approval while generating an avatar and until the member chooses one', async () => {
  const {createSignup} = await import('../src/signup.js');
  for (const state of [undefined,'not_started','failed','queued','submitting','ready','accepted']) {
    const session = {get: async path => path.endsWith('/lite') ? {modern:true,next_step:3}
      : {checks:{enabled:true,results:[]},avatar:{enabled:true,state,options:[]}}};
    const signup = createSignup({session,safe:String});
    await signup.begin();
    assert.equal(signup.render().includes('id="signup-next"'), state==='accepted', state);
  }
});

test('completed checks override stale search rows without suppressing other live work',()=>{
  const data={enabled:true,results:[{operation:'fir_search',state:'result_available'},{operation:'fir_result',state:'verified'}],
    status:{checks_done:true,checks_running:false,verified:true,checks:[]},bundle:{consented:true},
    digilocker:{session:{identity:{name:'Sample'}}},face:{operation:'liveness_secure',state:'matched'},avatar:{state:'accepted'}};
  assert.equal(processing(data),false);
  assert.doesNotMatch(render({safe,data}),/Checks are running in the background/);
  assert.equal(processing({...data,status:{checks_done:false,checks_running:true}}),true);
  assert.equal(processing({...data,avatar:{state:'queued'}}),true);
  assert.equal(processing({...data,status:undefined}),true);
});
