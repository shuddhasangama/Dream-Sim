import test from 'node:test';
import assert from 'node:assert/strict';
import {ringTiles,visionCompletion} from '../src/screens/home.js';
import {choose,render,savedDraft,save} from '../src/signupVision.js';
test('profile Chemistry shows saved answers outside the first catalogue entries',()=>{
 const result=ringTiles('chemistry',{folds:{chemistry:{data:{activity_options:['A','B','C','D','Running'],activities:{Running:'good',Music:'learn'},buckets:[['good','x','Already good'],['learn','x','Want to learn']]}}}});
 assert.deepEqual(result.tiles,[{key:'Running',value:'Already good'},{key:'Music',value:'Want to learn'}]);
});
test('three Vision selection flags read Yes or No; intimacy retains its selections',()=>{
 const result=ringTiles('vision',{folds:{vision:{data:{element_keys:['Intimacy','Kids','Cohabitate','Travel together'],goals:[{key:'Intimacy',stance:['Emotional','Physical']},{key:'Kids',stance:[]},{key:'Travel together',stance:[]}]}}}});
 assert.deepEqual(result.tiles.map(x=>x.value),['Emotional, Physical','Yes','No','Yes']);
});
test('Named plans lock the correct choices even with an older catalogue',()=>{
 for(const key of ['grow','two','explore']){
  const choices={Intimacy:['Emotional'],'Travel together':[]};
  if(key!=='explore')choices.Cohabitate=[];
  if(key==='grow')choices.Kids=[];
  const data={signup_presets:[{key,choices}],signup_pillar_options:{Intimacy:['Emotional','Physical']}};
  const draft=choose(data,key);
  assert.deepEqual(draft.pillars.Intimacy,key==='explore'?['Emotional']:['Emotional','Physical']);
  if(key==='two')assert.deepEqual(draft.pillars,{Intimacy:['Emotional','Physical'],Cohabitate:[],'Travel together':[]});
  if(key==='explore')assert.deepEqual(draft.pillars,{Intimacy:['Emotional'],'Travel together':[]});
  assert.deepEqual(data.signup_presets[0].choices.Intimacy,['Emotional']);
  const html=render({data:{...data,_signupVision:draft},safe:String});
  assert.match(html,key==='explore'?/value="Physical"\s+disabled/:/value="Physical" checked disabled/);
  assert.match(html,/value="Emotional" checked disabled/);
  assert.doesNotMatch(html,/plan-row-desc|plan-follow-up|Adjust the optional/);
 }
});

test('Custom together can be complete without intimacy but an empty profile is incomplete',()=>{
 const data={template_key:'custom',goals:[{key:'Kids',stance:[]}]};
 assert.equal(visionCompletion(data).state,'done');
 assert.equal(visionCompletion({...data,goals:[]}).state,'todo');
 assert.equal(ringTiles('vision',{folds:{vision:{data}}}).summary,'Custom together');
});

test('revisiting an old saved plan never adds Physical without an explicit selection',async()=>{
 const data={schema_version:2,template_key:'two',goals:[{key:'Intimacy',stance:['Emotional']},{key:'Travel together',stance:[]}]};
 data._signupVision=savedDraft(data);
 const result=await save({put:()=>assert.fail('must not overwrite saved preferences')},data);
 assert.equal(result,data);
 assert.deepEqual(data._signupVision.pillars.Intimacy,['Emotional']);
});
