import test from 'node:test';
import assert from 'node:assert/strict';
import {STATUS_COPY,compactStatus} from '../src/homeStatus.js';
import {nextUpCard,ringTiles} from '../src/screens/home.js';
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
 assert.deepEqual(result.tiles.map(x=>[x.key,x.value]),[['Age','30'],['Profession','Salaried'],['City (Date)','Mumbai']]);
});
