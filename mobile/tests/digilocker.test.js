import test from 'node:test';
import assert from 'node:assert/strict';
import {render,bind,RESTORED} from '../src/digilocker.js';
const safe=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
test('DigiLocker requires explicit consent and shows no developer text',()=>{
  // payments-verify B2 (behaviour replaced): the "Sandbox test" line was developer text and is gone.
  const html=render({enabled:true,environment:'preproduction',consent_text:'Consent',session:null,attempts_left:5,daily_link_limit:5},safe);
  assert.match(html,/checkbox/); assert.match(html,/required/); assert.doesNotMatch(html,/Sandbox/);
  // speed-verify Part B (behaviour replaced): a disabled service explains itself instead of leaving the step blank.
  const off=render({enabled:false},safe); assert.match(off,/not open yet/); assert.doesNotMatch(off,/digilocker-start|digilocker-complete/);
});
// dec3 (owner, 3 Dec; behaviour deliberately changed): the manual "I completed DigiLocker… / Retrieve my
// details" box is gone. Coming back from DigiLocker triggers the same retrieval by itself (once), so the
// same request is asserted here through the automatic path, and the box is asserted absent.
test('consent completion triggers retrieval automatically, pending never displays identity approval',async()=>{
  const {retrieveOnReturn}=await import('../src/screens/verification.js');
  const calls=[];
  const data={enabled:true,session:{id:'local-session',state:'pending',consent_url:'https://api.digitallocker.gov.in/'}};
  const html=render(data,safe); assert.match(html,/still processing/); assert.doesNotMatch(html,/<dl>/);
  assert.doesNotMatch(html,/digilocker-complete|Retrieve my details|I completed DigiLocker/);
  const session={post:async(...args)=>{calls.push(args);return data;}};
  const awaiting={enabled:true,session:{id:'local-session',state:'awaiting_consent',consent_url:'https://api.digitallocker.gov.in/'}};
  assert.equal(await retrieveOnReturn(session,awaiting),true);
  assert.deepEqual(calls,[['/api/v1/verification/digilocker/sessions/local-session/complete',{consent_completed:true}]]);
  // Pending (already retrieving) is never asked twice.
  assert.equal(await retrieveOnReturn(session,data),false);
  assert.equal(calls.length,1);
});
test('identity is escaped and document address is distinguished from current residence',()=>{
  const html=render({enabled:true,session:{state:'complete',identity:{name:'<img>',dob:'1990-01-01',age:36,age_as_of:'2026-11-02',document_address:'<address>'}}},safe);
  assert.ok(!html.includes('<img>')); assert.match(html,/&lt;img>/); assert.match(html,/does not confirm your current residence/);
  assert.doesNotMatch(html,/digilocker-complete/);
});
test('unconfirmed attempt shows cooldown and hides paid actions',()=>{
  const html=render({enabled:true,session:{state:'not_confirmed',cooling_down:true,cooldown_until:'2026-11-03T12:00:00Z',can_restart:false}},safe);
  // payments-verify B4 (wording replaced): a cancel says so plainly; a cooldown, when one applies, still shows its end time.
  assert.match(html,/cancelled or not finished/); assert.match(html,/Cooldown ends/);
  assert.doesNotMatch(html,/id="digilocker-start"|id="digilocker-complete"/);
  const refreshed=render({enabled:true,consent_text:'Consent',session:{state:'not_confirmed',cooling_down:false,can_restart:true}},safe);
  assert.match(refreshed,/id="digilocker-start"/); assert.doesNotMatch(refreshed,/id="digilocker-complete"/);
});

test('payments-verify B4: a cancel offers Try again at once and shows the tries left today',()=>{
  const html=render({enabled:true,consent_text:'Consent',attempts_left:3,daily_link_limit:5,session:{state:'not_confirmed',cooling_down:false,can_restart:true}},safe);
  assert.match(html,/Try again/); assert.match(html,/3 of 5 DigiLocker tries left today/);
  assert.match(html,/does not mean your identity failed/);
});
test('payments-verify B3: identity shows Age · Verified from Aadhaar, never the date of birth',()=>{
  const html=render({enabled:true,session:{state:'complete',identity:{name:'Test',age:31,dob:'1995-01-01',document_address:'Addr'}}},safe);
  assert.match(html,/31 · Verified from Aadhaar/); assert.doesNotMatch(html,/1995-01-01|Date of birth/);
});

test('digilocker-stuck: a resolved Signzy pause shows Try again and a plain line, never the old pause text',()=>{
  const paused='Verification is temporarily unavailable. Please try again later.';
  const restored=render({enabled:true,consent_text:'Consent',attempts_left:4,daily_link_limit:5,provider_issue:{},
    session:{state:'unavailable',message:RESTORED,cooling_down:false,can_restart:true,service_restored:true}},safe);
  assert.match(restored,/Try again/); assert.match(restored,/id="digilocker-start"/);
  assert.ok(restored.includes(RESTORED)); assert.ok(!restored.includes(paused));
  // Even if an older server still sends the stored pause text, a restored session shows the plain line.
  const older=render({enabled:true,consent_text:'Consent',session:{state:'unavailable',message:paused,can_restart:true,service_restored:true}},safe);
  assert.ok(older.includes(RESTORED)); assert.ok(!older.includes(paused));
  // While the pause is still active: today's message, no new link.
  const still=render({enabled:true,consent_text:'Consent',provider_issue:{error_code:'authentication_failed',provider_paused:true,user_message:paused},
    session:{state:'unavailable',error_code:'authentication_failed',message:paused,can_restart:false,service_restored:false}},safe);
  assert.ok(still.includes(paused)); assert.doesNotMatch(still,/id="digilocker-start"/); assert.ok(!still.includes(RESTORED));
});
