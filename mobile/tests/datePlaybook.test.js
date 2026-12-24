import test from 'node:test';
import assert from 'node:assert/strict';
import {agreedPlace, playbookFile, savePlaybook} from '../src/datePlaybook.js';
import {render} from '../src/screens/ceremony.js';

const id = 'ChIJ_sample-1';
const maps = `https://www.google.com/maps/search/?api=1&query=Place+ID+${id}&query_place_id=${id}`;
const venue = {n:'2', title:'Time and place', body:`Sat 26 Dec 2026, 05:00 PM IST · Coffee · MG Road, Bengaluru. Google Place ID ${id}. Google Maps ${maps}`};
const draft = {plan_id:'date-1', step:'playbook', clauses:[{text:'1. Purpose'}, venue, {text:'3. Fees'}]};
const view = data => render({data,safe:v=>String(v??'')});

test('both links resolve only the branch written into clause two', () => {
  assert.equal(playbookFile(draft).match(/data-playbook-map/g)?.length,1);
  const place = agreedPlace(venue);
  assert.equal(place.maps,maps);
  assert.equal(place.id,id);
  const route = new URL(place.directions);
  assert.equal(route.origin + route.pathname,'https://www.google.com/maps/dir/');
  assert.equal(route.searchParams.get('destination_place_id'), id);
  assert.equal(route.searchParams.get('destination'), 'Place ID ' + id);
  assert.match(place.meeting,/MG Road/);
  for (const body of [venue.body.replace('www.google.com','www.google.com.invalid'),
    venue.body.replace('https:', 'http:'), venue.body + '&query_place_id=other',
    venue.body.replace('query_place_id='+id,'query_place_id=other'), 'Meet at a public venue.']) {
    assert.equal(agreedPlace({...venue,body}),null);
    assert.doesNotMatch(playbookFile({...draft,clauses:[{...venue,body}]}),/<a href=/);
  }
});

test('read and signed views have the same controls without touching other ceremonies', () => {
  for (const data of [draft,{...draft,step:'done',complete:true}]) {
    const html=view(data);
    assert.equal(html.match(/data-playbook-map/g)?.length,1);
    assert.match(html,/About Google Place ID/);
    assert.match(html,/Refresh restaurant name/);
    assert.match(html,/Get directions/);
    assert.match(html,/Download playbook/);
  }
  for (const data of [{...draft,plan_id:null},{...draft,step:'sign'},{...draft,step:'face'}])
    assert.doesNotMatch(view(data),/data-place-help|data-playbook-download/);
  assert.doesNotMatch(view({...draft,clauses:['Legacy date.']}),/data-place-refresh|data-playbook-map/);
});

test('export contains the reading copy and no identity evidence, scripts or fetched name', () => {
  const signed = {...draft,complete:true,my_signed_name:'Private Name',
    signature_receipt:{signed_at_utc:'2026-12-23T10:00:00Z',ip:'private-ip'},
    identity:{token:'private-token'},restaurant:{name:'Transient Name'},
    clauses:[...draft.clauses,{text:'<script>alert(1)</script> A & B'}]};
  assert.match(playbookFile(draft),/Unsigned preview/);
  const file = playbookFile(signed);
  assert.match(file,/Signed by you · 2026-12-23/);
  assert.match(file,/1\. Purpose[\s\S]*Get directions[\s\S]*3\. Fees/);
  assert.match(file,/&lt;script&gt;alert\(1\)&lt;\/script&gt; A &amp; B/);
  assert.doesNotMatch(file,/<script|private-ip|private-token|Private Name|Transient Name|<button|date-1/);
});

test('native share hands off a UTF-8 playbook from cache only on request',async () => {
  const writes=[], shares=[], removed=[];
  const load = async () => ({Directory:{Cache:'cache'},Encoding:{UTF8:'utf8'},
    Filesystem:{readdir:async()=>({files:[{name:'dhashu-playbook-1000000000000.html'},{name:'other.html'}]}),
      deleteFile: async file=>removed.push(file.path),
      writeFile:async file=>{writes.push(file);return {uri:'file://saved'};}},
    Share:{share:async options=>shares.push(options)}});
  for (const platform of ['ios','android']) await savePlaybook(draft,platform,load);
  assert.equal(writes.length,2);
  assert.equal(shares.length,2);
  assert.deepEqual(removed, Array(2).fill('dhashu-playbook-1000000000000.html'));
  for (const file of writes) {
    assert.match(file.path,/^dhashu-playbook-\d+\.html$/);
    assert.equal(file.directory,'cache');
    assert.equal(file.encoding,'utf8');
    assert.equal(file.data,playbookFile(draft));
  }
  assert.deepEqual(shares[0].files,['file://saved']);
});
