// signup-pay (production bug, 1 Dec): sign-up embeds Verification (pay card, policy links), REACH,
// Vision, Stats and Chemistry. Each reads helpers from its ctx; sign-up's ctx lacked navigateTo and
// payments, so Pay ₹1,999 and the refund link did nothing on a phone. This guard fails if any
// helper an embedded screen calls is missing from the ctx sign-up gives it.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createSignup, CTX_HELPERS} from '../src/signup.js';

const payments = {browser: {open: async () => {}, close: async () => {}, addListener: async () => ({remove() {}})}, apiOrigin: '', openPolicy: async () => {}, openLink: async () => {}, haptic() {}, toast() {}};
const helpers = () => ({payments, platform: 'web', rerender() {}, celebrate() {}, notice() {}});
const offer = {product: 'verification', label: 'Verification', amount: 199900, currency: 'INR', state: 'not_paid', links: {refund_policy: '/refund-policy'}};
function fakeSession(extra = {}) {
  return {
    async get(path) {
      if (path.startsWith('/api/v1/signup/state')) return {modern: false, next_step: 0};
      if (path.startsWith('/api/v1/payments/offer/')) return {...offer, ...(extra.offer || {})};
      if (path === '/api/v1/verification/payment') return {required: true, enabled: true, flow: 'checkout', can_begin: !!extra.paid, state: extra.paid ? 'paid' : 'not_paid', ...offer};
      if (path === '/api/v1/profile/avatar') return {enabled: false, state: 'unavailable'};
      if (path === '/api/v1/verification/digilocker') return {enabled: false};
      return {};
    },
    async post() { return {}; }, async patch() { return {}; },
    catalog: async () => ({}),
  };
}
const run = async (fn) => { await fn(); };
const has = (ctx, name) => ctx[name] !== undefined && ctx[name] !== null;

test('the sign-up ctx provides every helper verification.bind and payCard.bind call', async () => {
  const signup = createSignup({session: fakeSession(), run, safe: String, finish: async () => {}, helpers});
  await signup.begin();
  const ctx = signup.ctx();
  for (const name of [...CTX_HELPERS.verification, ...CTX_HELPERS.payCard, ...CTX_HELPERS.reach, ...CTX_HELPERS.chemistry, ...CTX_HELPERS.vision])
    assert.ok(has(ctx, name), `sign-up ctx is missing "${name}"`);
  for (const name of CTX_HELPERS.payments) assert.ok(has(ctx.payments, name), `sign-up ctx.payments is missing "${name}"`);
  assert.equal(typeof ctx.navigateTo, 'function');
  assert.equal(typeof ctx.goBack, 'function');
});

test('the pay screen inside sign-up gets every helper pay.bind calls', async () => {
  const signup = createSignup({session: fakeSession(), run, safe: String, finish: async () => {}, helpers});
  await signup.begin();
  await signup.ctx().navigateTo('pay', {product: 'verification', returnTo: 'verify'});
  assert.equal(signup.isPaying(), true);
  const ctx = signup.payCtx();
  for (const name of CTX_HELPERS.pay) assert.ok(has(ctx, name), `pay ctx is missing "${name}"`);
  assert.equal(ctx.params.returnTo, 'verify');
  assert.ok(signup.render().includes('Step 4 of 4'));             // still sign-up, step 4
});

test('a paid result (browser closed or return link) brings sign-up back to step 4, never Home', async () => {
  const session = fakeSession();
  const signup = createSignup({session, run, safe: String, finish: async () => { throw new Error('finish must not run'); }, helpers});
  await signup.begin();
  await signup.ctx().navigateTo('pay', {product: 'verification'});
  const ctx = signup.payCtx();
  ctx.patch({...offer, state: 'checkout'});                        // Paying…
  session.get = fakeSession({paid: true}).get;
  ctx.patch({...offer, state: 'paid'});                            // pay.js update() after browserFinished
  await new Promise((r) => setTimeout(r, 0));
  assert.equal(signup.isPaying(), false);
  assert.equal(signup.currentStep(), 3);
  assert.ok(signup.render().includes('Step 4 of 4 · Verification'));
});

test('pay Back and Continue return to step 4; unknown destinations never leave sign-up silently', async () => {
  const signup = createSignup({session: fakeSession(), run, safe: String, finish: async () => {}, helpers});
  await signup.begin();
  await signup.ctx().navigateTo('pay', {product: 'verification'});
  await signup.payCtx().goBack();
  assert.equal(signup.isPaying(), false);
  assert.equal(signup.currentStep(), 3);
  await assert.rejects(signup.ctx().navigateTo('week'), /Finish creating your profile first/);
});

test('every screen sign-up embeds only reads ctx helpers listed in CTX_HELPERS', () => {
  // A new ctx.<helper> in an embedded screen must be added to CTX_HELPERS (and so to sign-up's ctx).
  const files = {verification: '../src/screens/verification.js', reach: '../src/screens/reach.js', chemistry: '../src/screens/chemistry.js'};
  const allowed = new Set([...Object.values(CTX_HELPERS).flat(), 'onboarding', 'signupStep', 'safe', 'params']);
  for (const [name, file] of Object.entries(files)) {
    const src = readFileSync(new URL(file, import.meta.url), 'utf8');
    for (const [, helper] of src.matchAll(/\bctx\??\.([a-zA-Z_]+)/g)) assert.ok(allowed.has(helper), `${name} reads ctx.${helper}, which sign-up does not provide`);
  }
});

test('paused onboarding allows profile submission and holds matching without Pay or identity actions', async () => {
  const requests = [];
  const session = {
    async get(path) {
      if (path.endsWith('/state/lite')) return {modern:true, next_step:3, verification_paused:true};
      if (path.endsWith('/summary')) return {
        checks:{verification_paused:true}, status:{verified:false},
        payment:{required:true, enabled:false, can_begin:false, state:'verification_paused'}
      };
      throw Error(path);
    },
    async post(path) { requests.push(path); return {submitted:true, admitted:false}; },
  };
  const signup = createSignup({session,run,safe:String,finish:async()=>assert.fail(),helpers});
  await signup.begin();
  assert.match(signup.render(), /Submit profile/);
  assert.doesNotMatch(signup.render(), /verification-pay-start|Check approval and continue|data-pay=|digilocker-start/);
  let submit;
  const next = {addEventListener(_, fn) { submit=fn; }};
  signup.bind({querySelector:selector=>selector==='#signup-next'?next:null,querySelectorAll:()=>[]});
  await submit();
  assert.deepEqual(requests,['/api/v1/signup/complete']);
  assert.match(signup.render(), /Profile submitted/);
  assert.doesNotMatch(signup.render(), /Submit profile/);
  assert.equal(await signup.handoff(),'stay');
});
