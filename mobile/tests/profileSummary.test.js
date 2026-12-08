import test from 'node:test';
import assert from 'node:assert/strict';
import {ringTiles} from '../src/screens/home.js';
import {choose,render} from '../src/signupVision.js';
test('profile Chemistry shows saved answers outside the first catalogue entries',()=>{
 const result=ringTiles('chemistry',{folds:{chemistry:{data:{activity_options:['A','B','C','D','Running'],activities:{Running:'good',Music:'learn'},buckets:[['good','x','Already good'],['learn','x','Want to learn']]}}}});
 assert.deepEqual(result.tiles,[{key:'Running',value:'Already good'},{key:'Music',value:'Want to learn'}]);
});
test('three Vision selection flags read Yes or No; intimacy retains its selections',()=>{
 const result=ringTiles('vision',{folds:{vision:{data:{element_keys:['Intimacy','Kids','Cohabitate','Travel together'],goals:[{key:'Intimacy',stance:['Emotional','Physical']},{key:'Kids',stance:[]},{key:'Travel together',stance:[]}]}}}});
 assert.deepEqual(result.tiles.map(x=>x.value),['Emotional, Physical','Yes','No','Yes']);
});
test('Family and Together default Physical on without locking the choice or mutating presets',()=>{
 for(const key of ['grow','two','explore']){
  const data={signup_presets:[{key,choices:{Intimacy:['Emotional'],'Travel together':[]}}],signup_pillar_options:{Intimacy:['Emotional','Physical']}};
  const draft=choose(data,key);
  assert.equal(draft.pillars.Intimacy.includes('Physical'),key!=='explore');
  assert.deepEqual(data.signup_presets[0].choices.Intimacy,['Emotional']);
  const html=render({data:{...data,_signupVision:draft},safe:String});
  assert.doesNotMatch(html,/value="Physical"[^>]*disabled/);
 }
});
