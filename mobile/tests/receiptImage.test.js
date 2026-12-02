// quick-fixes item 10: Share receipt as an image. Content and privacy of the card, the masked reference and
// IST time, the native share sheet called with a PNG in the cache dir (plugins mocked), cancel is silent,
// a real failure carries the image for "Download instead", and the web fallbacks.
import test from 'node:test';
import assert from 'node:assert/strict';
import {receiptFields, maskReference, firstName, fileName, shareReceipt, isCancel, drawReceipt} from '../src/ui/receiptImage.js';

const PAID = Date.parse('2026-12-01T19:32:00Z') / 1000;            // 2 Dec 2026, 1:02 am IST
const R = {receipt_number: 'DS-AB12CD34EF', label: 'Verification', amount: 199900, currency: 'INR', paid_at: PAID, status_label: 'Paid',
  payment_reference: 'pay_RkT3n8x0aZEqMA', test_payment: true, member: 'su_907ff5744d19', phone: '+919876543210', email: 'member@example.com'};

test('the image says what a receipt needs, in our wording', () => {
  const f = receiptFields(R, {name: 'Asha'});
  const map = Object.fromEntries(f.rows);
  assert.equal(map.Product, 'Verification');
  assert.equal(map.Amount, '₹1,999');                                // Indian grouping
  assert.equal(map.Paid, '2 Dec 2026, 1:02 am');                     // IST
  assert.equal(map.Status, 'Paid');
  assert.equal(map['Receipt number'], 'DS-AB12CD34EF');
  assert.equal(map['Payment reference'], 'pay_…EqMA');               // masked like admin
  assert.equal(map.Name, 'Asha');
  assert.equal(f.test, true); assert.equal(f.testLine, 'Test payment, no real money moved');
  assert.equal(f.footer, 'Payment receipt. Not a tax invoice.');
  assert.equal(receiptFields({...R, amount: 12345678}).rows[1][1], '₹1,23,456.78');
});

test('never a phone number, email, member id, Aadhaar or PAN, and no name unless known', () => {
  const text = JSON.stringify(receiptFields(R, {name: firstName({display_name: 'Asha Rao'})}));
  for (const secret of ['+919876543210', '9876543210', 'member@example.com', 'su_907ff5744d19', 'RkT3n8x0aZEqMA']) assert.ok(!text.includes(secret), secret);
  assert.ok(!receiptFields(R).rows.some(([k]) => k === 'Name'));
  assert.equal(firstName({display_name: 'member@example.com'}), '');  // never an email as a name
  assert.equal(firstName({display_name: '9876543210'}), '');
  assert.equal(firstName({}), '');
  assert.equal(firstName({display_name: '  Priya   K.  '}), 'Priya');
});

test('masking matches admin_payments.masked_reference', () => {
  assert.equal(maskReference('pay_ABCDEF8F2k'), 'pay_…8F2k');
  assert.equal(maskReference('ABCDEFGH'), '…EFGH');
  assert.equal(maskReference(''), '—'); assert.equal(maskReference(null), '—');
  assert.equal(fileName(R), 'dhashu-receipt-DS-AB12CD34EF.png');
});

function nativePlugins({shareError} = {}) {
  const calls = {writes: [], deletes: [], shares: []};
  const Directory = {Cache: 'CACHE'};
  const Filesystem = {
    readdir: async () => ({files: [{name: 'dhashu-receipt-DS-OLD.png'}, {name: 'other.txt'}]}),
    deleteFile: async (o) => { calls.deletes.push(o); },
    writeFile: async (o) => { calls.writes.push(o); return {uri: 'file:///cache/' + o.path}; },
  };
  const Share = {share: async (o) => { calls.shares.push(o); if (shareError) throw shareError; }};
  return {calls, load: async () => ({Filesystem, Directory, Share})};
}
const png = async () => ({size: 10, type: 'image/png'});
const toBase64 = async () => 'iVBORw0KGgo=';

test('native: the PNG goes to the cache dir, old receipt images go, the share sheet gets the file', async () => {
  const {calls, load} = nativePlugins();
  assert.equal(await shareReceipt(R, {platform: 'android', load, png, toBase64}), 'shared');
  assert.deepEqual(calls.deletes, [{path: 'dhashu-receipt-DS-OLD.png', directory: 'CACHE'}]);   // never other files
  assert.equal(calls.writes.length, 1);
  assert.equal(calls.writes[0].path, 'dhashu-receipt-DS-AB12CD34EF.png'); assert.equal(calls.writes[0].directory, 'CACHE');
  assert.equal(calls.shares.length, 1);
  assert.equal(calls.shares[0].title, 'DhaShu receipt DS-AB12CD34EF');
  assert.deepEqual(calls.shares[0].files, ['file:///cache/dhashu-receipt-DS-AB12CD34EF.png']);
  assert.ok(!JSON.stringify(calls.shares[0]).includes('su_907ff5744d19'));
});

test('closing the share sheet is silent; a real failure carries the image for "Download instead"', async () => {
  const cancelled = nativePlugins({shareError: new Error('Share canceled')});
  assert.equal(await shareReceipt(R, {platform: 'ios', load: cancelled.load, png, toBase64}), 'cancelled');
  const broken = nativePlugins({shareError: new Error('No activity found to handle Intent')});
  await assert.rejects(shareReceipt(R, {platform: 'android', load: broken.load, png, toBase64}), (e) => e.blob?.type === 'image/png' && e.fileName === 'dhashu-receipt-DS-AB12CD34EF.png');
  assert.equal(isCancel({name: 'AbortError'}), true); assert.equal(isCancel(new Error('boom')), false);
});

test('web: Web Share with the file when the browser can, otherwise a download', async () => {
  const shared = [];
  const nav = {canShare: (d) => d.files?.[0]?.type === 'image/png', share: async (d) => { shared.push(d); }};
  const blob = new Blob(['x'], {type: 'image/png'});
  assert.equal(await shareReceipt(R, {platform: 'web', nav, png: async () => blob}), 'shared');
  assert.equal(shared[0].files[0].name, 'dhashu-receipt-DS-AB12CD34EF.png');
  // No file sharing: the image downloads.
  const clicks = [];
  const doc = {createElement: () => ({click() { clicks.push(this.download); }, remove() {}}), body: {append() {}}};
  const realURL = globalThis.URL; globalThis.URL = {createObjectURL: () => 'blob:x', revokeObjectURL() {}};
  try { assert.equal(await shareReceipt(R, {platform: 'web', nav: {}, doc, png: async () => blob}), 'downloaded'); }
  finally { globalThis.URL = realURL; }
  assert.deepEqual(clicks, ['dhashu-receipt-DS-AB12CD34EF.png']);
  const aborted = {canShare: () => true, share: async () => { const e = new Error('Share canceled'); e.name = 'AbortError'; throw e; }};
  assert.equal(await shareReceipt(R, {platform: 'web', nav: aborted, png: async () => blob}), 'cancelled');
});

test('the drawing is 2× and writes every field (fake canvas)', () => {
  const texts = [];
  const ctx = new Proxy({measureText: (t) => ({width: String(t).length * 7}), fillText: (t) => texts.push(t)}, {get: (o, k) => (k in o ? o[k] : () => {}), set: () => true});
  const canvas = {getContext: () => ctx, width: 0, height: 0};
  drawReceipt(receiptFields(R, {name: 'Asha'}), {canvas, scale: 2});
  assert.equal(canvas.width, 720);
  for (const want of ['DhaShu', 'Receipt DS-AB12CD34EF', '₹1,999', '2 Dec 2026, 1:02 am', 'pay_…EqMA', 'Asha', 'Test payment, no real money moved', 'Payment receipt. Not a tax invoice.']) {
    assert.ok(texts.includes(want), want);
  }
  assert.ok(!texts.some((t) => /su_907|9876543210|@example/.test(t)));
});
