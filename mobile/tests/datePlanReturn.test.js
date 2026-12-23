import test from 'node:test';
import assert from 'node:assert/strict';
import {render as week} from '../src/screens/week.js';
import {render as calendar} from '../src/screens/calendar.js';
import {checkLive} from '../src/screens/ceremony.js';
import {parse} from '../src/ui/deepLinks.js';
import {suggestionsPanel} from '../src/screens/suggestions.js';
import {render as datePlan} from '../src/screens/plan.js';

const clock={week:39,day:'Mon',hour:12};
const journey={clock,surfaces:[{key:'calendar',eligible:true,request:{path:'/calendar'}}]};
const offer={product:'date_mechanics',state:'not_paid',amount:10000,currency:'INR',both_pay:true};

test('Monday Week shows one payment action on each visit until the share is paid',()=>{
  const data={mode:'locked_in',clock,lock_in:{id:'l1',status:'active',week:39},
    schedule:{grid:{days:[{day:'Mon',is_today:true}],rows:[]}}};
  const render=date_payment=>week({safe:String,journey,data:{...data,date_payment}});
  for(let i=0;i<2;i++) assert.equal(render(offer).match(/data-pay="date_mechanics"/g)?.length,1);
  assert.doesNotMatch(render(null),/pay-open/);
  assert.match(render({...offer,state:'waiting_for_match'}),/See payment/);
  assert.doesNotMatch(render({...offer,state:'paid'}),/pay-open/);
  data.date_plan={id:'p1',status:'confirmed'};
  assert.doesNotMatch(render(offer),/pay-open/);
});

test('Saved bio allows payment before Wednesday without opening availability early',()=>{
  const data={payment:{offer},preferences_reviewed:false,preferences_ready:true,
    alignment:{my_missing:[],partner_missing:[],mine:{},options:{diet:[],budget:[],cuisine:[]}}};
  const render=()=>calendar({safe:String,journey,data});
  assert.match(render(),/id="date-pay"/);
  assert.doesNotMatch(render(),/id="availability-form"/);
  data.preferences_ready=false;
  assert.doesNotMatch(render(),/pay-open/);
});

test('Only a server-confirmed date face check returns to the plan',async()=>{
  assert.equal(parse('dhashu://agreement/face').kind,'agreement-return');
  for(const params of [{planId:'p1'},{lockInId:'l1',kind:'contact_share'}]){
    for(const matched of [true,false]){
      let state='pending',returned=0,steps=0;
      const ctx={params,session:{
        get:async()=>({step:'face',identity:{live_check:{session_id:'server-id',can_complete:true,state}}}),
        post:async(path,body)=>{
          if(path.endsWith('/liveness/complete')){
            assert.deepEqual(body,{session_id:'server-id'});
            state=matched?'matched':'failed';
          } else {
            assert.ok(path.endsWith('/steps'));
            assert.deepEqual(body,{step:'face'});
            steps++;
            return {step:'done'};
          }
        }
      },refreshJourney:async()=>{},patch(){},returnToPlan(){returned++;}};
      await checkLive(ctx,true);
      assert.equal(steps,matched?1:0);
      assert.equal(returned,matched && params.planId?1:0);
    }
  }
});

test('Restaurant choices stay compact even for an older five-place response',()=>{
  const options=Array.from({length:5},(_,i)=>({place_id:String(i),number:i+1,name:'Place '+i}));
  const html=suggestionsPanel({state:'options',options},String,()=>true);
  assert.equal(html.match(/data-suggest="choose"/g)?.length,3);
  assert.doesNotMatch(html,/Cancel|Refresh|Place 3/);
});

const empty = {mode:'suggest',state:'empty',options:[],areas:['HSR Layout'],can_search:true,
  maps_url:'https://www.google.com/maps/search/?api=1&query=restaurants',
  my_date_preferences:{diet:'No red meat',budget:['Any'],cuisine:['South Indian']}};
const plan = {status:'pending_signatures',id:'plan:sample:cycle-2',datetime:'2027-07-04T13:00',
  restaurant:empty, my_signed:false,partner_signed:false};

test('An empty unsigned date offers private review and a support draft, never a booking or automatic refund',()=>{
  const html = datePlan({safe:String,journey,data:plan});
  assert.match(html,/Review date preferences/);
  for (const value of ['HSR Layout','No red meat','South Indian','Any','Request cancellation','Once support confirms','refund of the date fees']) {
    assert.ok(html.includes(value),value);
  }
  assert.match(html,/id="to-ceremony"[^>]*disabled/);
  assert.doesNotMatch(html,/Google Maps|data-restaurant-map|Book directly|data-suggest="choose"/);
  const url = new URL(html.match(/href="(mailto:[^"]+)"/)[1]);
  assert.equal(url.pathname,'hello@dhashu.com');
  assert.ok(url.searchParams.get('body').includes(plan.id));
  assert.doesNotMatch(url.searchParams.get('body'),/No red meat|South Indian|HSR Layout/);
});

test('No refund promise on outages, signed dates, confirmed plans or a venue choice',()=>{
  for (const change of [{my_signed:true},{partner_signed:true},{status:'confirmed'}]) {
    assert.doesNotMatch(suggestionsPanel(empty,String,()=>true,{...plan,...change}),/cancellation|refund|mailto:/i);
  }
  for (const state of ['unavailable','ready','searching']) {
    const html=suggestionsPanel({...empty,state,can_search:false},String,()=>true,plan);
    assert.doesNotMatch(html,/cancellation|refund|Google Maps|mailto:|No restaurant matched/i);
  }
  const option={place_id:'p',name:'Venue',maps_url:'https://www.google.com/maps/search/?query_place_id=p'};
  const html=suggestionsPanel({...empty,state:'options',options:[option]},String,()=>true,plan);
  assert.match(html,/query_place_id=p/);
  assert.doesNotMatch(html,/refund|mailto:|Search on Google Maps/);
});

test('The date plan explains just the relaxed criteria before either member chooses',()=>{
  const options=[{name:'Sample venue',place_id:'place-1'}];
  const render=(relaxed_filters,state='options')=>datePlan({safe:String,journey,
    data:{...plan,restaurant:{mode:'suggest',state,options,relaxed_filters}}});
  assert.doesNotMatch(render(undefined),/widened the search/);
  assert.doesNotMatch(render([]),/widened the search/);
  assert.doesNotMatch(render(['reviews']),/Any cuisine|Minimum rating|Search radius/);
  for (const state of ['options','waiting','different']) {
    const html=render(['cuisine','reviews','rating','radius'],state);
    for (const rule of ['Any cuisine','50 → 20','4.0 → 3.8','3 km → 5 km']) {
      assert.ok(html.includes(rule) && html.indexOf(rule)<html.indexOf('data-suggest="choose"'));
    }
    assert.doesNotMatch(html,/refund|Request cancellation/);
  }
});
