import test from 'node:test';
import assert from 'node:assert/strict';
import {restaurantPanel, googleMapsUrl} from '../src/screens/restaurant.js';
import {slotPicker} from '../src/screens/slotPicker.js';
const option = {name:'Kitchen',neighbourhood_label:'Indiranagar',estimate_minor:60000,matches:{cuisine:'different',budget:'match'},cuisines:['italian'],date_time:'2026-12-12T13:00',address:'Bangalore',maps_url:'https://maps.app.goo.gl/example',quote_id:'slot:1'};
test('manual option makes first-member selection and mismatch visible without approval or payment', () => {
  const html = restaurantPanel({mode:'manual',options:[option],date_open:true,message:'Either of you can choose for both.'}, String);
  assert.match(html,/Select for both/); assert.match(html,/Cuisine differs/); assert.match(html,/<details><summary>Info & location/);
  assert.match(html,/Open Google Maps/); assert.doesNotMatch(html,/Approve this option|Simulate deposit|data-action="pay"/);
});
test('selected option cannot be selected again; unsafe maps links do not render', () => {
  const html = restaurantPanel({mode:'manual',options:[],selected:{...option,maps_url:'javascript:alert(1)'},date_open:true,message:'Selected. Team confirmation pending.'}, String);
  assert.doesNotMatch(html,/Select for both|data-restaurant-map/); assert.match(html,/Team confirmation pending/);
  assert.equal(googleMapsUrl('https://www.google.com/maps?q=restaurant'),true);
  assert.equal(googleMapsUrl('https://google.com.evil.com/maps'),false);
});
test('manual slot picker preserves server priority and submitted slot encoding', () => {
  const html = slotPicker([{day:'Sat',meal_slot:'lunch',restaurant_options:1,recommended:true},{day:'Sat',meal_slot:'dinner',restaurant_options:0}],[],String);
  assert.ok(html.indexOf('Sat|lunch') < html.indexOf('Sat|dinner'));
  assert.match(html,/Restaurant options/);
});
