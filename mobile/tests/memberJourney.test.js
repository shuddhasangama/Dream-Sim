import test from 'node:test';
import assert from 'node:assert/strict';
import {visiblePlan,detailRequest} from '../src/screens/suggestions.js';
import {createSignup} from '../src/signup.js';
import {load as verify,render as renderVerify} from '../src/screens/verification.js';
import {howItWorks} from '../src/howItWorks.js';
import {destination,resumeTarget} from '../src/screens/pay.js';
import {nextStep,checklist} from '../src/screens/gate.js';
import {render as ceremony,checkLive} from '../src/screens/ceremony.js';
import {render as boundaries} from '../src/screens/boundaries.js';
import {rememberChoice,finishChoice,forgetChoice} from '../src/screens/guruSharing.js';

test('restaurant cards survive voting, never move to another plan or a different place',()=>{
 const plan={id:'P',restaurant:{mode:'suggest',options:[{place_id:'a',name:'A'},{place_id:'b',name:'B'}]}};
 const fresh={id:'P',restaurant:{mode:'suggest',options:[{place_id:'b'},{place_id:'c'}],my_choice:'b'}};
 assert.deepEqual(visiblePlan(plan,fresh).restaurant.options.map(o=>o.name),['B',undefined]);
 assert.equal(visiblePlan({...plan,id:'X'},fresh).restaurant.options[0].name,undefined);
 const chosen=visiblePlan(plan,{...fresh,restaurant:{...fresh.restaurant,selected:{place_id:'a'}}});
 assert.deepEqual(chosen.restaurant.options,[]);
 assert.equal(chosen.restaurant.selected.name,'A');
});
test('a redraw joins an in-flight lookup and a vote cannot trigger a second lookup',async()=>{
 const visit={};let calls=0;
 const request=(manual=false)=>detailRequest(visit,{post:async()=>++calls},'/plan',calls,'a',manual);
 const a=request();
 assert.equal(a,request());await a;
 assert.equal(request(),null);assert.equal(calls,1);
 assert.equal(await request(true),2);
});
test('confirmed chemistry rechecks earlier steps before advancing',async()=>{
 for(const target of [0,3]){
   let status=2;
   const session={get:async path=>path.endsWith('/lite')?{modern:true,next_step:status}:{}};
   const signup=createSignup({session,safe:String,run:fn=>fn(),helpers:()=>({})});
   await signup.begin();
   status=target;
   await signup.ctx().onChemistrySaved();
   assert.equal(signup.currentStep(),target);
 }
});
test('the live control can appear before the full summary only with the same ready photo',async()=>{
 const previous={enabled:true,payment:{required:true,can_begin:true},digilocker:{session:{id:'s'}}};
 assert.match(renderVerify({data:{...previous,_returning:'digilocker'},safe:String}),/Preparing your face check/);
 let release;
 const full=new Promise(r=>release=r);
 const face={operation:'liveness_secure',enabled:true,can_request:true,reference_ready:true,state:'not_started'};
 const session={get:async p=>p.endsWith('/liveness')?face:p.endsWith('/summary')?full:{session:{id:'s',identity:{age:24}}}};
 const fresh=await verify(session,{digilockerReturn:true,previous});
 assert.ok(fresh.face.can_request);
 assert.match(renderVerify({data:fresh,safe:String}),/id="face-match-consent"/);
 release({checks:{enabled:true}});
});
test('weekly timetable identifies India time and no accelerated jumps',()=>{
 const html=howItWorks(String);
 assert.match(html,/India Standard Time/);assert.match(html,/Thursday · 12 PM/);
 assert.doesNotMatch(html,/elapsed minutes/);
});
test('payment return requires the current purchase, pair and successful server state',async()=>{
 const row={reference:'P',purchase_id:'X',state:'waiting_for_match',product:'date_mechanics'};
 assert.equal(destination(row,'P','X'),'calendar');
 assert.equal(destination(row,'Q','X'),null);
 assert.equal(destination(row,'P','Y'),null);
 assert.equal(destination({...row,state:'pending'},'P','X'),null);
 const session={get:async path=>path.includes('relationship_entry')?{...row,product:'relationship_entry'}:{}};
 assert.equal(await resumeTarget(session,'P','X'),'gate');
 assert.equal(await resumeTarget(session,'P','bad'),'payments');
 const gate={status:'open',my_confirmed:true,partner_confirmed:true,my_exclusivity_ack:true};
 assert.match(nextStep({gate,payment:row,my_questions_submitted:true,report:{complete:true},may_confirm:true,my_prerequisites:{met:true}}),/Waiting for your match/);
});
test('boundary answers render separately with unsaved drafts and saved confirmation',()=>{
 const data={entry_keys:['physical_boundary','love_language'],answers:{physical_boundary:'bow'},_drafts:{love_language:'Ask me'}};
 const html=boundaries({data,safe:String,journey:{milestones:['first_date']}});
 assert.match(html,/answer-physical_boundary/);assert.match(html,/answer-love_language/);
 assert.equal(html.match(/Answer saved/g).length,1);
 assert.match(html,/Ask me/);assert.match(html,/Unsaved/);
});
test('the gate targets the missing question and never links to a locked prompt',()=>{
 const missing={vision_met:true,chemistry_missing:['health_openness'],pacing:{has_pace:true,visible:[],hours_until_health:4}};
 const locked=checklist(missing,String);
 assert.match(locked,/4 hours/);assert.doesNotMatch(locked,/Complete profile/);
 missing.pacing.visible.push('health_openness');
 const ready=checklist(missing,String);
 assert.match(ready,/9 of 10/);assert.match(ready,/sexual health and contraception/);
 assert.match(ready,/data-field="health_openness">Complete profile/);
});
test('only the confirmed sharing action may run, once, on the same match and revision',async()=>{
 for(const key of ['phone','whatsapp','instagram']){
   for(const other of [true,false]){
     const params={lockInId:'p',kind:'contact_share'};
     const row={own:key==='instagram'?'@demo':'masked',revision:'v1',confirmation:'token',other};
     let posts=0;
     const ctx={params,isCurrent:()=>true,session:{
       get:async()=>({signed:true,available:true,choices:{[key]:row}}),
       post:async (path,body)=>{
         posts++;assert.equal(path,'/api/v1/lock-ins/p/sharing');
         assert.equal(body.action,other?'accept':'request');assert.equal(body.channel,key);
         assert.equal(body.contact_value,key==='instagram'?'@demo':undefined);
         return {choices:{[key]:{mine:true}}};
       }}};
     const finish=()=>finishChoice(ctx,{complete:true});
     await finish();rememberChoice(params,key,row);forgetChoice(params);await finish();
     rememberChoice(params,key,{...row,other:!other});await finish();
     rememberChoice(params,key,{...row,confirmation:'old'});await finish();
     rememberChoice(params,key,row);await finishChoice(ctx,{complete:false});
     assert.equal(posts,0);
     assert.match((await finish()).shareNotice,/sent/);
     await finish();assert.equal(posts,1);
   }
 }
});
test('entry playbook and signing respect private answers and hide review on Face',async()=>{
 const data={kind:'relationship_entry',conversation:[{question:'How?',mine:'My answer',answered:true,partner:null}]};
 for(const step of ['playbook','sign']){
   const html=ceremony({data:{...data,step},safe:String});
   assert.match(html,/How\?/);assert.match(html,/My answer/);assert.match(html,/Private/);
 }
 const params={lockInId:'p',kind:data.kind};
 const current={...data,step:'face',identity:{live_check:{state:'matched'}}};
 const html=ceremony({data:current,params,safe:String});
 assert.doesNotMatch(html,/My answer/);assert.match(html,/relationship agreement/);
 let path;
 await checkLive({params,session:{get:async()=>current,post:async url=>{path=url;return {complete:true};}},
   refreshJourney:async()=>{},patch(){},returnToPlan:()=>assert.fail()});
 assert.equal(path,'/api/v1/lock-ins/p/agreements/relationship_entry/steps');
});
