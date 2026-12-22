import test from 'node:test';
import assert from 'node:assert/strict';
import {STATUS_COPY,compactStatus} from '../src/homeStatus.js';
import {nextUpCard,ringTiles,render,selectRing} from '../src/screens/home.js';
test('every Home status has a short subject and description and keeps the server destination',()=>{
 for(const headline of [...Object.keys(STATUS_COPY),'Match 2 is available','Waiting for your partner','Meera has raised the next stage']){
  const action={headline,body:'Waiting for the agreement',destination:{key:'plan',eligible:true,request:{}}};
  const card=nextUpCard({next_action:action});
  assert.equal(card.destinationKey,'plan');assert.equal(card.actionable,true);
  assert.ok(card.title.length<=30);assert.ok(card.body.length<=65);
  assert.doesNotMatch(card.body,/in \d+ days|hours/);
 }
 assert.deepEqual(compactStatus({headline:'Unrecognised future step'}),['Your next step','Open to view the details.']);
});
test('Stats preview uses age and employment category, without duplicate legacy profession',()=>{
 const result=ringTiles('stats',{profile:{city:'Mumbai',stats:{city:'Bangalore'}},statsSummary:{rows:[{key:'age',value:30,check:'verified'},{key:'profession',value:'Legacy'},{key:'employment_category',value:'Salaried'}]}});
 assert.deepEqual(result.tiles.map(x=>[x.key,x.value]),[['Age','30'],['Employment category','Salaried'],['City (Date)','Mumbai'],['Neighbourhood','—']]);
});
test('Home pairs the date city with all saved meeting areas in selection order',()=>{
 const profile={stats:{city:'Bangalore',neighbourhoods:['whitefield']}};
 const details={neighbourhoods:['hsr-layout','mg-road','indiranagar']};
 const result=ringTiles('stats',{profile,statsSummary:{details,neighbourhood_labels:{'hsr-layout':'HSR Layout','mg-road':'MG Road',indiranagar:'Indiranagar'}}});
 assert.deepEqual(result.tiles.slice(2),[{key:'City (Date)',value:'Bangalore'},{key:'Neighbourhood',value:'HSR Layout, MG Road, Indiranagar'}]);
 assert.equal(ringTiles('stats',{profile}).tiles[3].value,'Whitefield');
 assert.equal(ringTiles('stats',{profile,statsSummary:{details:{neighbourhoods:[]}}}).tiles[3].value,'—');
});
test('Home shows the saved plan only beside Vision, above the four pillars',()=>{
 const ctx={journey:{user:{}},folds:{vision:{data:{}},chemistry:{data:{}}},safe:String};
 selectRing('vision');
 assert.doesNotMatch(render(ctx),/p-detail-summary/);
 for(const [key,label] of Object.entries({grow:'Family',two:'2together',explore:'Travel together',custom:'Custom together'})){
  ctx.folds.vision.data.template_key=key;
  const html=render(ctx);
  assert.match(html,new RegExp('p-detail-title">Vision</span></span>\\s*<span class="p-detail-summary">'+label+'</span>'));
  assert.equal((html.match(/class="p-fact-tile"/g)||[]).length,4);
 }
 try {
  for(const key of ['stats','chemistry']){
   selectRing(key);
   assert.doesNotMatch(render(ctx),/p-detail-summary/);
  }
 } finally {selectRing('vision');}
});
