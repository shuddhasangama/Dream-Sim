// dec3 batch (REACH): the count rule stays (verified members only once you are verified; everyone while
// you explore before verification). One plain line now says so, and the big number is the server's own count.
import test from 'node:test';
import assert from 'node:assert/strict';
import {render, VERIFIED_LINE, UNVERIFIED_LINE} from '../src/screens/reach.js';

const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
const data = (over = {}) => ({counts: {mutual_open: 7, fits_user_filters: 12}, sliders: [], filters: [], choices: [], ignored_count: 0, ...over});

test('marital history uses one standard multi-select chip with Any by default',()=>{
 const field={name:'marital_history',field:'marital_history',label:'Marital history',
   options:['Never married','Divorced','Widowed'],ignored:true,selected:[]};
 const page=f=>render({safe,data:data({partner_choices:[f]})});
 assert.match(page(field),/data-chip="marital_history"/);
 assert.match(page(field),/Marital history[\s\S]*?Any/);
 assert.match(page({...field,ignored:false,selected:['Divorced','Widowed']}),/Divorced, Widowed/);
});

test('verified REACH shows one mutual count, without duplicate copy', () => {
 const html=render({data:data({counting_unverified:false}),safe});
 assert.match(html,/data-reach-headline>7 people available</);
 assert.doesNotMatch(html,/12 fit your filters|REACH shows potential compatibility|REACH filters use your Stats only/);
 assert.match(html,/<details class="reach-filter-review" ><summary>Review your filters<\/summary>/);
});
test('unverified count stays labelled as potential and includes unverified profiles',()=>{
 const html=render({data:data({counting_unverified:true}),safe});
 assert.match(html,/7 people potentially available/);
 assert.match(html,/Includes unverified profiles/);
});
test('headline uses the server mutual count including zero and singular',()=>{
 for(const n of [0,1,42]){
 const html=render({data:data({counts:{mutual_open:n,fits_user_filters:90}}),safe});
 assert.ok(html.includes(`${n} ${n===1?'person':'people'} available`));
 }
});

test('compact neighbourhood dropdown is below Age and Distance and uses the saved Vision',()=>{
 const sliders=['age','height_cm','distance_km'].map(key=>({key,label:key,min:0,max:100,current:[1,50]}));
 const areas={field:'neighbourhoods',name:'neighbourhoods',places:[{id:'a',name:'HSR Layout'},{id:'b',name:'MG Road'}],
   selected:['a','b'],unavailable_names:['JP Nagar'],ignored:false};
 const html=render({safe,data:data({sliders,city:'Bangalore',partner_choices:[areas],
   vision_summary:{plan:'Family',kids_intent:'want',pillars:['Intimacy','Kids']}})});
 assert.deepEqual([...html.matchAll(/data-chip="([^"]+)"/g)].map(m=>m[1]),['age','distance_km','neighbourhoods','height_cm']);
 assert.match(html,/Vision · Family/);assert.match(html,/Wants children/);
 assert.match(html,/HSR Layout \+1/);assert.match(html,/Any · Bengaluru/);
 assert.match(html,/JP Nagar/);assert.doesNotMatch(html,/data-open-sheet="neighbourhoods"/);
});

test('a city-wide choice is distinct from four explicit REACH areas',()=>{
 const places=['Bellandur','Indiranagar','Koramangala','Whitefield'].map(name=>({name,id:name}));
 const areas={field:'neighbourhoods',name:'neighbourhoods',places,selected:places.map(p=>p.id),ignored:false};
 const page=area=>render({safe,data:data({city:'Bangalore',partner_choices:[area]})});
 assert.match(page(areas),/Bellandur \+3/);
 assert.equal((page(areas).match(/name="area"[^>]+checked/g)||[]).length,4);
 assert.doesNotMatch(page(areas),/up to 3|updates Stats|data-area-any checked/);
 assert.match(page({...areas,selected:[],ignored:true}),/data-area-any checked/);
});
