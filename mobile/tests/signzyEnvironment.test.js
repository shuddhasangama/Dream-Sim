import test from 'node:test';
import assert from 'node:assert/strict';
import {parse} from '../src/ui/deepLinks.js';
import {captureUrl} from '../src/faceMatch.js';

test('Signzy opens only the HTTPS capture host selected by the server', () => {
 const live='https://liveliness.signzy.app/consumer/sample/token/test';
 const sandbox=live.replace('liveliness.', 'liveliness-preproduction.');
 assert.equal(captureUrl({sandbox:false,capture_url:live}),live);
 assert.equal(captureUrl({sandbox:true,capture_url:sandbox}),sandbox);
 assert.equal(captureUrl({capture_url:sandbox}),sandbox);
 assert.throws(()=>captureUrl({capture_url:live}));
 assert.throws(()=>captureUrl({sandbox:true,capture_url:live}));
 for(const url of [sandbox,live.replace('https:', 'http:'),live.replace('.app/', '.app.evil.example/'),
    live.replace('.app/', '.app:8000/'), live.replace('//','//u@'),live+'#extra']){
  assert.throws(()=>captureUrl({sandbox:false,capture_url:url}));
 }
});

test('Signzy return destinations route to their own server status checks', () => {
 for(const [path,kind] of [['verify/digilocker','digilocker-return'],['verify/face','face-return'],['agreement/face','agreement-return']]){
  assert.equal(parse('dhashu://'+path).kind, kind);
 }
});
