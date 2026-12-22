import test from 'node:test';
import assert from 'node:assert/strict';
import {areaFilter} from '../src/ui/areaFilter.js';
import {neighbourhoodFields} from '../src/signupStats.js';
import {areaDropdown} from '../src/ui/reachAreas.js';

const places = [
  {id:'j',name:'Jayanagar',zone:'South',landmark:'4th Block'},
  {id:'h',name:'HSR Layout',zone:'South East',landmark:'27th Main'},
  {id:'b',name:'Bellandur',zone:'South East',landmark:'Ecospace'},
  {id:'i',name:'Indiranagar',zone:'East',landmark:'100 Feet Road'},
  {id:'w',name:'Whitefield',zone:'East',landmark:'ITPL'},
  {id:'s',name:'South Plaza',zone:'West',landmark:'East Gate'}
];
const options = places.map(p => ({...p,label:p.name}));
const find = q => options.filter(areaFilter(q,options)).map(p => p.id);

test('zone names are exact and separate, including in comma searches', () => {
  assert.deepEqual(find(' South '), ['j']);
  assert.deepEqual(find('south, EAST ,'), ['j','i','w']);
  assert.deepEqual(find('south-east, South'), ['j','h','b']);
  assert.deepEqual(find('South    East'), ['h','b']);
  assert.deepEqual(find('hsr, Ecosp, ITPL, itpl'), ['h','b','w']);
  assert.deepEqual(find(' , , '), options.map(p => p.id));
  assert.deepEqual(find('unknown'), []);
});

test('signup keeps zone metadata for saved areas and caps individual choices at five', () => {
  const html = neighbourhoodFields('Bangalore', ['h','i','w','j','s'], {neighbourhoods_by_city:{Bangalore:places}}, String);
  assert.match(html, /5 of 5 chosen/);
  assert.match(html, /data-zone="South East" data-label="HSR Layout"/);
  assert.match(html, /data-area-any/);
  assert.equal(html.match(/data-zone-all=/g).length, 4);
  assert.match(html, /data-zone-all="South East"/);
});

test('explicit Any is restored on the profile, never offered as a venue', async () => {
  const {areaChoices} = await import('../src/ui/areas.js');
  const html = areaChoices({name:'neighbourhoods', chosen:['Any'], places, safe:String});
  assert.match(html, /value="Any" data-area-any checked/);
  assert.match(html, /Citywide/);
  assert.doesNotMatch(areaChoices({name:'date_neighbourhood', places, safe:String}), /data-area-any/);
});

test('REACH renders one bulk control per zone and keeps explicit selections over five', () => {
  const html = areaDropdown({selected:places.map(p => p.id),places}, {city:'Bangalore'}, String);
  assert.equal(html.match(/data-zone-all=/g).length, 4);
  assert.equal(html.match(/name="area"[^>]+checked/g).length, 6);
  assert.match(html, /data-zone-all="South East"/);
  assert.doesNotMatch(html, /data-area-any checked/);
});
