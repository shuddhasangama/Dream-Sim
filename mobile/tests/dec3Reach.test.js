// dec3 batch (REACH): the count rule stays (verified members only once you are verified; everyone while
// you explore before verification). One plain line now says so, and the big number is the server's own count.
import test from 'node:test';
import assert from 'node:assert/strict';
import {render, VERIFIED_LINE, UNVERIFIED_LINE} from '../src/screens/reach.js';

const safe = (v) => String(v ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;');
const data = (over = {}) => ({counts: {mutual_open: 7, fits_user_filters: 12}, sliders: [], filters: [], choices: [], ignored_count: 0, ...over});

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
