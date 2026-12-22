import test from 'node:test';
import assert from 'node:assert/strict';
import {render as week} from '../src/screens/week.js';
import {render as calendar} from '../src/screens/calendar.js';
import {checkLive} from '../src/screens/ceremony.js';
import {parse} from '../src/ui/deepLinks.js';
import {suggestionsPanel} from '../src/screens/suggestions.js';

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
