import test from 'node:test';
import assert from 'node:assert/strict';
import {render as vision,empty} from '../src/signupVision.js';
import {render as chemistry} from '../src/screens/chemistry.js';
import {render as week,bind as bindWeek} from '../src/screens/week.js';
import {editableFieldsForm} from '../src/statsFields.js';

test('Emotional is mandatory and Cohabitate details are hidden even with a legacy server catalogue',()=>{
 const html=vision({safe:String,data:{_signupVision:empty(),signup_presets:[],signup_pillar_options:{Intimacy:['Emotional','Physical'],Cohabitate:['Pets']}}});
 assert.match(html,/Your Together plan/);
 assert.match(html,/value="Emotional" checked disabled/);
 assert.doesNotMatch(html,/value="Pets"/);
 assert.match(html,/data-signup-pillar="Cohabitate"/);
});
test('Chemistry displays labels, collapsed answers and independent partner preference',()=>{
 const html=chemistry({safe:String,data:{activity_options:['Running'],activities:{Running:'good'},buckets:[['good','★','Already good at it']]}});
 // signup-pay (owner, 1 Dec; behaviour deliberately changed): a chosen activity now carries
 // is-chosen and a filled mark, so it no longer looks the same as an unchosen one.
 assert.match(html,/<details class="activity-row is-chosen" name="chemistry-activity">/);
 assert.match(html,/class="activity-mark is-on" role="img" aria-label="Chosen"/);
 const open=chemistry({safe:String,data:{activity_options:['Running'],activities:{},buckets:[['good','★','Already good at it']]}});
 assert.match(open,/<details class="activity-row" name="chemistry-activity">/);
 assert.match(open,/aria-label="Not chosen"/);
 assert.match(html,/data-activity-answer> · Already good at it/);
 assert.match(html,/name="partner_any"/);
});
test('Discovery exposes unverified status without allowing interest',()=>{
 const html=week({safe:String,data:{mode:'discovery',message:'Complete verification',quota:2,date_ready:false,proposals:[],passed:[],profiles:[{id:'u',age:29,city:'Delhi',verification:'Unverified',pillars:['Intimacy']}]}});
 assert.match(html,/Unverified/);
 assert.match(html,/data-discovery-action="interest" disabled/);
 assert.doesNotMatch(html,/Match 1/);
});
test('A submitted pairing confirmation is disabled until both respond',()=>{
 const html=week({safe:String,data:{mode:'discovery',quota:2,message:'Review',profiles:[],proposals:[{id:'p',confirmed:true,expires_at:2000000000,profile:{age:30,city:'Mumbai',verification:'Verified',pillars:[]}}]}});
 assert.match(html,/data-proposal="p" disabled/);
 assert.match(html,/Waiting for confirmation/);
});
test('Discovery renders both page controls and fetches the selected page',async()=>{
 const data={mode:'discovery',quota:2,message:'Review',profiles:[],proposals:[],passed:['candidate'],passed_page:2,passed_has_more:true,proposals_page:1,proposals_has_more:true};
 const html=week({safe:String,data});
 assert.match(html,/data-discovery-page="passed" data-page="1"/);
 assert.match(html,/data-discovery-page="passed" data-page="3"/);
 assert.match(html,/data-discovery-page="proposals" data-page="2"/);
 let click,requested,patched;
 const button={dataset:{discoveryPage:'passed',page:'3'},addEventListener:(_event,handler)=>{click=handler;}};
 const root={querySelectorAll:selector=>selector==='[data-discovery-page]'?[button]:[],querySelector:()=>null};
 bindWeek(root,{data,session:{get:async path=>{requested=path;return {mode:'discovery'};}},run:fn=>fn(),patch:value=>{patched=value;}});
 await click();
 assert.equal(requested,'/api/v1/discovery?passed_page=3&proposals_page=1');
 assert.deepEqual(patched,{mode:'discovery'});
});
test('Children count is conditional and numeric errors have an adjacent summary',()=>{
 const html=editableFieldsForm({rows:[{key:'has_children',value:'No',editable:true},{key:'children_count',value:2,editable:true},{key:'height_cm',value:999,editable:true}],ranges:{height_cm:[140,210]},_fieldErrors:{height_cm:'Out of range'}},String,'test');
 assert.match(html,/data-children-count hidden/);
 assert.match(html,/140–210 cm/);
 assert.match(html,/Please correct Height/);
});
