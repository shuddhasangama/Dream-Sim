import {test} from 'node:test';
import assert from 'node:assert/strict';
import {render,bind,load} from '../src/screens/avatar.js';
const safe=x=>String(x??'').replaceAll('<','&lt;');
test('loading avatar screen binds without dereferencing missing data',()=>{
 assert.doesNotThrow(()=>bind({querySelector:()=>null,querySelectorAll:()=>[]},{session:{},run:()=>{},patch:()=>{},data:null}));
});
test('avatar explains selfie-only consent and permanent two-option limit',()=>{
 const html=render({data:{enabled:true,can_capture:true,options:[],state:'not_started',message:'Capture',consent_text:'Only my selfie'},safe});
 assert.match(html,/One generation run/);assert.match(html,/Generate 2 avatars/);assert.match(html,/GPT Image 2/);assert.doesNotMatch(html,/avatar-photos/);
});
test('ready avatar options are individually selectable without another generation button',()=>{
 const html=render({data:{enabled:true,state:'ready',options:['data:image/jpeg;base64,one','data:image/jpeg;base64,two'],selected:1,avatar:{}},safe});
 assert.match(html,/data-avatar-accept="0"/);assert.match(html,/data-avatar-accept="1"/);assert.match(html,/Selected/);assert.doesNotMatch(html,/id="avatar-generate"/);
});

test('the setup screen never offers to delete the selected avatar or pick replacement options',()=>{
 const html=render({data:{enabled:true, state:'ready',regenerating:true,options:['a','b'],avatar:{photo:'current'}},safe,embedded:true});
 assert.doesNotMatch(html,/avatar-delete|avatar-generate|data-avatar-accept|avatar-regen/);
 assert.match(html,/Your selected avatar/);
});

test('a member who has an avatar sees it: no camera, no face check is read or shown',async()=>{
 const paths=[],value={enabled:true,state:'accepted',can_manage_avatar:true,can_regenerate:true,avatar:{photo:'current'},options:[]};
 const data=await load({get:async path=>{paths.push(path);return value;}});
 assert.deepEqual(paths,['/api/v1/profile/avatar']);
 const html=render({data,safe});
 assert.match(html,/src="current"/);assert.match(html,/id="avatar-manage"[^>]*>Change avatar</);
 assert.doesNotMatch(html,/avatar-camera|avatar-generate|face-|Face |%/);
 assert.match(render({data:{...value,can_regenerate:false},safe}),/>Manage avatar</);
 assert.doesNotMatch(render({data:{...value,can_manage_avatar:false},safe}),/avatar-manage/);
});
