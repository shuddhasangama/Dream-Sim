import test from 'node:test';
import assert from 'node:assert/strict';
import {Session} from '../src/session.js';
const token=n=>({access_token:'access-'+n,refresh_token:'refresh-'+n,expires_in:900});
const ok=data=>({status:200,data:{data,error:null}});
function setup(send,now=()=>0,opts={}) {
  let value=null;
  const vault={read:async()=>value,write:async v=>{value=v;},clear:async()=>{value=null;}};
  return {session:new Session(send,vault,now,{sleep:async()=>{},...opts}),vault};
}
test('OTP verifies, persists only refresh, and authenticated reads use bearer',async()=>{
  const calls=[];const {session,vault}=setup(async(...args)=>{calls.push(args);return ok(args[0].endsWith('verify')?token(1):{challenge_id:'one'});});
  await session.requestCode('+919999999999');await session.verify('one','123456');await session.get('/api/v1/profile');
  assert.equal(await vault.read(),'refresh-1');assert.equal(calls[2][3],'access-1');
  await assert.rejects(session.requestCode('123'),/country code/);
});
test('simultaneous expired reads rotate refresh once',async()=>{
  let time=0,count=0;const {session}=setup(async(path)=>{
    if(path.endsWith('refresh')){count++;await new Promise(r=>setTimeout(r,10));return ok(token(2));}
    return ok({user_id:'owner'});
  },()=>time);
  await session.accept(token(1),0);time=901000;
  await Promise.all([session.get('/api/v1/me'),session.get('/api/v1/profile')]);assert.equal(count,1);
});
// feat-session: a bad network keeps the saved login (the server accepts a retry of a
// just-rotated refresh token within its grace window), retries with backoff, and only a
// real refusal clears it.
test('offline refresh keeps the saved login, retries with backoff and reports reconnecting',async()=>{
  let calls=0;const states=[],waits=[];
  const {session,vault}=setup(async()=>{calls++;throw Error('offline');},()=>0,{sleep:async ms=>{waits.push(ms);},onState:s=>states.push(s)});
  await session.accept(token(1),0);
  await assert.rejects(session.refresh(),e=>e.status===0&&e.code==='reconnecting');
  assert.equal(await vault.read(),'refresh-1');assert.equal(session.tokens.refresh_token,'refresh-1');
  assert.equal(calls,4);assert.deepEqual(waits,[1000,2000,4000]);assert.deepEqual(states,['reconnecting']);
});
test('restart keeps the persisted refresh until the rotation arrives',async()=>{
  const {session,vault}=setup(async()=>{assert.equal(await vault.read(),'refresh-1');return ok(token(2));});
  await vault.write('refresh-1');assert.equal(await session.restore(),true);assert.equal(await vault.read(),'refresh-2');
});
test('logout clears device credentials even when server is offline',async()=>{
  const {session,vault}=setup(async()=>{throw Error('offline');});await session.accept(token(1),0);
  assert.equal(await session.logout(),false);assert.equal(await vault.read(),null);assert.equal(session.tokens,null);
});
test('revoked access fails closed: one refresh is tried and refused, the request is not replayed',async()=>{
  const calls=[];const {session,vault}=setup(async(path)=>{calls.push(path);return {status:401,data:{error:{message:'Revoked',code:'authentication_required'}}};});
  await session.accept(token(1),0);await assert.rejects(session.get('/api/v1/profile'),e=>e.status===401);
  assert.deepEqual(calls,['/api/v1/profile','/api/v1/auth/refresh']);assert.equal(await vault.read(),null);assert.equal(session.tokens,null);
});
test('reject foreign URLs and malformed server responses',async()=>{
  const {session}=setup(async()=>({status:200,data:'<html>'}));
  await assert.rejects(session.raw('https://other.example'),/Invalid API path/);
  await assert.rejects(session.raw('/api/v1/me'),/Unexpected server response/);
});
test('logout waits for rotation then revokes the newly issued access token',async()=>{
  let sent;const {session,vault}=setup(async(path,method,body,access)=>{
    if(path.endsWith('refresh')){await new Promise(r=>setTimeout(r,10));return ok(token(2));}
    sent=access;return ok({logged_out:true});
  });
  await session.accept(token(1),0);await Promise.all([session.refresh(),session.logout()]);
  assert.equal(sent,'access-2');assert.equal(await vault.read(),null);
});

test('real journey IDs reach transport in raw and encoded form', async()=>{
  const calls=[];
  const {session}=setup(async path=>{calls.push(path);return ok({id:'date'});});
  for(const id of ['lockin:owner|partner:1', encodeURIComponent('lockin:owner|partner:1')]) {
    await session.raw(`/api/v1/lock-ins/${id}/calendar`);
    await session.raw(`/api/v1/date-plans/plan:${id}/agreement`);
  }
  assert.equal(calls.length,4);
});
test('only bounded list routes accept numeric GET page parameters',async()=>{
  const calls=[];const {session}=setup(async path=>{calls.push(path);return ok({page:2});});
  await session.raw('/api/v1/dev/users?page=2');
  await session.raw('/api/v1/discovery?passed_page=2&proposals_page=1');
  assert.equal(calls.length,2);
  for(const path of ['/api/v1/dev/users?page=-1','/api/v1/discovery?passed_page=1%26x=1',
                     '/api/v1/discovery?next=https://evil.example','/api/v1/me?page=2'])
    await assert.rejects(session.raw(path),/Invalid API path/);
  await assert.rejects(session.raw('/api/v1/dev/users?page=2','POST'),/Invalid API path/);
});
test('path validation still rejects traversal, encoded separators and external URLs',async()=>{
  const {session}=setup(async()=>{assert.fail('Invalid path reached transport');});
  for(const path of ['https://other.example/api/v1/me','/api/v1/../me','/api/v1/%2e%2e/me','/api/v1/id%2Fother','/api/v1/id%5cother','/api/v1/id%253Aother','/api/v1/me?x=1','/api/v1/me#x','/api/v1/%zz']) {
    await assert.rejects(session.raw(path),/Invalid API path/);
  }
});

test('tester entry stores tokens without an OTP request and validates phone',async()=>{
  const calls=[];const {session,vault}=setup(async(...args)=>{calls.push(args);return ok(token(3));});
  await session.testerLogin('+919999999999');
  assert.deepEqual(calls[0].slice(0,3),['/api/v1/auth/tester','POST',{phone:'+919999999999'}]);
  assert.equal(await vault.read(),'refresh-3');
  await assert.rejects(session.testerLogin('bad'),/country code/);
  assert.equal(calls.length,1);
});

test('password login and reset replace credentials; recovery uses only the phone',async()=>{
 const calls=[];const {session,vault}=setup(async(...args)=>{calls.push(args);return ok(args[0].endsWith('/request')?{challenge_id:'recovery'}:token(calls.length));});
 await session.passwordLogin('+919999999999','a long password');
 assert.equal(await vault.read(),'refresh-1');
 await session.setPassword('another long password');
 assert.equal(calls[1][3],'access-1');assert.equal(await vault.read(),'refresh-2');
 await session.recoveryCode('+919999999999');assert.equal(calls[2][0],'/api/v1/auth/request');assert.deepEqual(calls[2][2],{channel:'phone',destination:'+919999999999'});
 assert.equal(JSON.stringify(await vault.read()).includes('password'),false);
});

const fail=(status,code,message='x')=>({status,data:{error:{message,code}}});
test('timeout and 5xx during refresh keep the session; the retry then succeeds',async()=>{
  for(const failure of [()=>{throw Error('timeout');},()=>fail(503,'busy'),()=>fail(502,''),()=>fail(429,'rate_limited')]){
    let n=0;const {session,vault}=setup(async(path)=>{if(path.endsWith('refresh')){n++;return n<3?failure():ok(token(2));}return ok({ok:true});},()=>0);
    await session.accept(token(1),0);await session.refresh();
    assert.equal(await vault.read(),'refresh-2');assert.equal(session.tokens.access_token,'access-2');
  }
});
test('a real refusal signs out: 401, locked account (403 account_locked) and revoked session',async()=>{
  for(const response of [fail(401,'authentication_required'),fail(403,'account_locked'),fail(403,'session_revoked'),fail(401,'')]){
    let n=0;const {session,vault}=setup(async()=>{n++;return response;});
    await session.accept(token(1),0);
    await assert.rejects(session.refresh(),e=>e.status===401);
    assert.equal(n,1);assert.equal(await vault.read(),null);assert.equal(session.tokens,null);
  }
});
test('a panel-level 403 or app_session_required never signs out',async()=>{
  const {session,vault}=setup(async()=>fail(401,'app_session_required','App only'));
  await session.accept(token(1),0);
  await assert.rejects(session.get('/api/v1/profile/avatar'),e=>e.status===403&&e.sessionKept);
  assert.equal(await vault.read(),'refresh-1');
  const other=setup(async()=>fail(403,'forbidden'));await other.session.accept(token(1),0);
  await assert.rejects(other.session.get('/api/v1/x'),e=>e.status===403);assert.equal(await other.vault.read(),'refresh-1');
});
test('an expired access token is refreshed and the original request retried once',async()=>{
  const calls=[];let first=true;const {session}=setup(async(path,method,body,access)=>{calls.push([path,access]);
    if(path.endsWith('refresh'))return ok(token(2));
    if(first){first=false;return fail(401,'authentication_required');}
    return ok({user_id:'owner'});});
  await session.accept(token(1),0);assert.deepEqual(await session.get('/api/v1/me'),{user_id:'owner'});
  assert.deepEqual(calls.map(c=>c[0]),['/api/v1/me','/api/v1/auth/refresh','/api/v1/me']);assert.equal(calls[2][1],'access-2');
});
test('offline at start-up keeps the member signed in; resume stays signed in on a bad network',async()=>{
  const {session,vault}=setup(async()=>{throw Error('offline');});
  await vault.write('refresh-1');assert.equal(await session.restore(),true);assert.equal(await vault.read(),'refresh-1');
  assert.equal(await session.resume(),true);
  await assert.rejects(session.get('/api/v1/me'),e=>e.status===0);assert.equal(await vault.read(),'refresh-1');
});

test('the reconnecting banner clears on the next good answer, even without a refresh',async()=>{
  let offline=false;const states=[];
  const send=async path=>{if(path.endsWith('/auth/verify'))return ok(token(1));if(offline){if(path.endsWith('/auth/refresh'))throw new Error('offline');return {status:401,data:{data:null,error:{code:'authentication_required'}}};}return ok({me:1});};
  const {session}=setup(send,()=>0,{onState:s=>states.push(s)});
  await session.verify('challenge','123456');
  offline=true;
  await assert.rejects(session.get('/api/v1/me'),/Reconnecting/);
  assert.equal(session.state,'reconnecting');
  offline=false;
  assert.deepEqual(await session.get('/api/v1/me'),{me:1});
  assert.equal(session.state,'online');
  assert.deepEqual(states,['reconnecting','online']);
});
