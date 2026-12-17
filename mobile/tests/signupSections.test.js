import test from 'node:test';
import assert from 'node:assert/strict';
import {render as signup,neighbourhoodFields} from '../src/signupStats.js';
import {render as calendar} from '../src/screens/calendar.js';
test('Basics required and date preferences precede remaining sections',()=>{
 const html=signup({safe:String,data:{values:{},options:{}}});
 const labels=['Basics · required','Date preferences · optional','Work &amp; education','Background &amp; family','Lifestyle','Health &amp; accessibility'];
 for(let i=1;i<labels.length;i++)assert.ok(html.indexOf(labels[i])>html.indexOf(labels[i-1]));
 assert.doesNotMatch(html,/name="(?:name|dob)"/);
 for(const field of ['age','gender','city'])assert.match(html,new RegExp(`name="${field}"[^>]*required`));
});
test('Stats offers only adult ages, with no automatic selection, and locks a confirmed age',()=>{
 const render=(age,identity_confirmed=false)=>signup({safe:String,data:{values:{age},identity_confirmed,options:{}}});
 for(const age of [undefined,17]){
  const options=render(age).match(/<select name="age" required>(.*?)<\/select>/s)[1];
  assert.doesNotMatch(options,/ selected/);
  assert.deepEqual([...options.matchAll(/value="(\d+)"/g)].map(m=>Number(m[1])),Array.from({length:103},(_,i)=>18+i));
 }
 assert.match(render('18'),/value="18" selected/);
 assert.match(render(23,true),/<input name="age"[^>]*readonly[^>]*value="23"/);
});
test('Neighbourhoods come only from selected city and restore checked choices',()=>{
 const opts={neighbourhoods_by_city:{Bangalore:[{id:'indiranagar',name:'Indiranagar'}],Delhi:[{id:'saket',name:'Saket'}]}};
 const html=neighbourhoodFields('Bangalore',['indiranagar'],opts,String);
 assert.match(html,/value="indiranagar" checked/);assert.doesNotMatch(html,/Saket/);
 assert.match(neighbourhoodFields('',[],opts,String),/Choose your city/);
});
test('Calendar asks review before slots and exposes next step after save',()=>{
 const data={editable:true,preferences_reviewed:false,alignment:{my_missing:[],partner_missing:[],mine:{},options:{diet:[],budget:[],cuisine:[]}}};
 const journey={clock:{day:'Wed',hour:18}};
 for(const clock of [undefined,{day:'Mon',hour:12},{day:'Tue',hour:22},{day:'Wed',hour:17}]){
  const html=calendar({safe:String,journey:{clock},data:{...data,preferences_reviewed:true,overlap:[{day:'Fri',meal_slot:'dinner'}]}});
  assert.match(html,/Weekend slots open Wednesday at 18:00/);
  assert.match(html,/id="alignment-form"/);
  assert.doesNotMatch(html,/availability-form|choose-availability|confirm-slot|Your weekend availability/);
 }
 assert.doesNotMatch(calendar({safe:String,journey,data}),/id="availability-form"/);
 assert.match(calendar({safe:String,journey,data:{...data,preferences_reviewed:true}}),/id="availability-form"/);
 assert.match(calendar({safe:String,journey,preferencesOnly:true,data:{...data,preferences_reviewed:true}}),/id="choose-availability"/);
});
