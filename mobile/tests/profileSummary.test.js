import test from 'node:test';
import assert from 'node:assert/strict';
import {ringTiles} from '../src/screens/home.js';
import {choose,render} from '../src/signupVision.js';
test('profile Chemistry shows saved answers outside the first catalogue entries',()=>{
 const result=ringTiles('chemistry',{folds:{chemistry:{data:{activity_options:['A','B','C','D','Running'],activities:{Running:'good',Music:'learn'},buckets:[['good','x','Already good'],['learn','x','Want to learn']]}}}});
 assert.deepEqual(result.tiles,[{key:'Running',value:'Already good'},{key:'Music',value:'Want to learn'}]);
});
test('profile Kids respects explicit intent and does not turn undecided into No',()=>{
 for(const [intent,label] of [['want','Yes'],['no','No'],['undecided','Undecided'],['open','Open']]){
  const result=ringTiles('vision',{folds:{vision:{data:{element_keys:['Kids'],goals:[],kids_intent:intent}}}});
  assert.deepEqual(result.tiles,[{key:'Want Kids',value:label}]);
 }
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
