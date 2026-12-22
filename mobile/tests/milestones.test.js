import test from 'node:test';
import assert from 'node:assert/strict';
import {nextStep, nextUpCard, readProfile} from '../src/screens/home.js';
import {render} from '../src/screens/plan.js';
import {milestoneAlert} from '../src/realLife.js';
import {refreshDelay} from '../src/screens/avatar.js';

const journey = {clock:{held:true},user:{user_id:'self',journey_state:'dating'},current_lock_in:{id:'pair'},
  next_action:{headline:'Availability saved',body:'Waiting for your match to share their times.'}};

test('paired status takes precedence over incomplete dashboard data',()=>{
  assert.equal(nextStep({journey}),null);
  const card=nextUpCard(journey,{});
  assert.equal(card.title,journey.next_action.headline);
  assert.equal(card.body,journey.next_action.body);
});

test('owner can read detailed stats including multiple values while matched',()=>{
  const html=readProfile('stats',{safe:s=>String(s).replaceAll('<','&lt;'),dashboardStats:{
    rows:[{key:'weight_kg',value:62}],details:{neighbourhoods:['Indiranagar','Ulsoor'],education:'<sample>',employer:'Legacy company'}}});
  assert.match(html,/Indiranagar, Ulsoor/);
  assert.match(html,/&lt;sample>/);
  assert.doesNotMatch(html,/employer|Legacy company/i);
  assert.match(html,/62/);
  assert.doesNotMatch(html,/<input|<textarea|<select/);
});

test('a vote or an expired selection cannot unlock the agreement',()=>{
  const plan=(state,selected)=>render({safe:String, journey, data:{id:'p',status:'pending_signatures',
    restaurant:{mode:'simulation',state,options:[],my_approval:'choice',selected,date_open:true,refund:'none'}}});
  const disabled=/id="to-ceremony"[^>]*disabled/;
  assert.match(plan('shortlist',null),disabled);
  assert.match(plan('expired',{name:'Cafe'}),disabled);
  const chosen=plan('confirmed',{name:'Cafe'});
  assert.match(chosen,/id="to-ceremony"/);
  assert.doesNotMatch(chosen,disabled);
});

test('only new held-clock milestones for this member with alerts enabled make a sound',()=>{
  const enabled={dates:true,partner:true};
  const next={...journey,next_action:{headline:'Choose a venue'}};
  assert.equal(milestoneAlert(journey,next,enabled).sound,'default');
  assert.equal(milestoneAlert(journey,journey,enabled),null);
  assert.equal(milestoneAlert(journey,next,{...enabled,partner:false}),null);
  assert.equal(milestoneAlert(journey,{...next,user:{user_id:'other'}},enabled),null);
  assert.equal(milestoneAlert(journey,{...next,clock:{}},enabled),null);
});

test('avatar refresh delay survives a rerender and ends at 30 seconds',()=>{
  const job={state:'submitting',generation_started_at:'2026-12-17T00:00:00Z'};
  const start=Date.parse(job.generation_started_at);
  assert.equal(refreshDelay(job,start+20000),10000);
  assert.equal(refreshDelay(job,start+30000),0);
  assert.equal(refreshDelay({...job,state:'ready'},start),0);
});
