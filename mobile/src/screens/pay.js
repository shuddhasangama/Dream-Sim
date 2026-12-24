// payments-verify Part A: the pay screen for every paid step. States, all server-confirmed:
// Pay → Paying… (hosted checkout in the in-app browser) → Paid ✓ (success moment, haptic,
// receipt) | Failed (Try again) | Cancelled (Try again) | Confirming (refreshes on its own,
// then "Check again" — never stuck) | Waiting for your match | Already paid (no second charge).
// After a result, "Continue" goes back to where the member came from (date planning, Guru, …).
import * as payments from '../payments.js';
import {policyLinks, testLabel, bindLinks} from '../ui/payCard.js';

let pollTimer = null;
let browserListener = null;

export async function load(session, params = {}) {
  const offer = await session.get(payments.offerPath(params.product, params.reference));
  return {...offer, _polls: 0};
}

const ICON = '<svg class="success-icon" viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="21" fill="none" stroke="currentColor" stroke-width="2.5"/><path d="m15 24.5 6 6 12-13" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const STOPPED = '<svg class="pay-state-icon is-stopped" viewBox="0 0 48 48" aria-hidden="true"><circle cx="24" cy="24" r="21" fill="none" stroke="currentColor" stroke-width="2.5"/><path d="m17 17 14 14M31 17 17 31" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"/></svg>';
const WAITING = '<span class="pay-state-icon is-waiting" aria-hidden="true"><i></i><i></i><i></i></span>';
const PICTURE = {failed: STOPPED, cancelled: STOPPED, retry: STOPPED, checkout: WAITING, pending: WAITING};
const CONTINUE = {late_cancellation: 'Back to payments', verification: 'Continue verification', date_mechanics: 'Back to date planning', relationship_entry: 'Back to your relationship step',
  engagement_marriage: 'Back to your checkpoint', guru: 'Open Guru'};

export function render({data, safe, busy = false}) {
  if (!data) return '<section class="card"><p>Loading payment…</p></section>';
  const v = payments.view(data, {polls: data._polls || 0});
  const price = payments.money(data.amount, data.currency) + (data.recurring ? ' / month' : '');
  const done = payments.settled(v.state);
  const head = `<section class="intro"><span class="eyebrow">PAYMENT</span><h1 id="pay-title" tabindex="-1">${safe(data.label)}</h1></section>`;
  if (done && v.state !== 'waiting_for_match') {
    return `${head}<section class="card pay-result is-done" aria-labelledby="pay-result-title">${ICON}
      <h2 id="pay-result-title">${safe(v.title)} <i class="icon-slot" data-icon="success" aria-hidden="true"></i></h2>${testLabel(data, safe)}<p role="status">${safe(v.body)}</p>
      <p class="pay-price">${safe(price)}</p>
      ${data.purchase_id && v.state !== 'not_required' ? `<button type="button" class="secondary" id="pay-receipt" data-purchase="${safe(data.purchase_id)}">View receipt</button>` : ''}
      <button type="button" class="primary" id="pay-continue">${safe(CONTINUE[data.product] || 'Continue')}</button></section>`;
  }
  const status = v.title ? `<p class="pay-state is-${['failed', 'unknown', 'retry'].includes(v.state) ? 'attention' : 'wait'}" role="status">${PICTURE[v.state] || ''}<strong>${safe(v.title)}</strong><br>${safe(v.body)}</p>` : '';
  const action = v.action === 'pay' ? `<button type="button" class="primary" id="pay-start" ${busy ? 'disabled' : ''}>${['failed', 'cancelled', 'retry'].includes(v.state) ? 'Try again' : 'Pay ' + safe(price)}</button>`
    : v.action === 'check' ? `<button type="button" class="secondary" id="pay-check" ${busy ? 'disabled' : ''}>${v.state === 'checkout' ? 'I have finished paying' : 'Check again'}</button>`
    : v.action === 'continue' ? `<button type="button" class="primary" id="pay-continue">${safe(CONTINUE[data.product] || 'Continue')}</button>`
    : `<button type="button" class="secondary" id="pay-back">Back</button>`;
  const partner = data.both_pay && v.state === 'not_paid' && data.partner_paid ? '<p class="hint">Your match has already paid their share.</p>' : '';
  return `${head}<section class="card pay-card pay-screen" aria-labelledby="pay-title">
      <div class="pay-card-head"><p class="pay-price">${safe(price)}${data.both_pay ? ' <span class="hint">each, you pay your own share</span>' : ''}</p>${testLabel(data, safe)}</div>
      <p>${safe(data.unlocks)}</p>
      ${data.recurring ? '<p class="hint">Renews every month until you cancel. Cancel anytime in Settings › Payments.</p>' : ''}
      ${status}${partner}${action}
      <p class="hint">UPI, cards and netbanking are handled securely by our payment partner. DhaShu never sees your card, UPI or bank details.</p>
      ${policyLinks(data.links, safe)}</section>`;
}

const destinations={date_mechanics:'calendar',relationship_entry:'gate'};
export function destination(offer,reference,purchase) {
  if(!reference || !purchase || offer?.reference!==reference || offer.purchase_id!==purchase ||
     !['paid','already_paid','waiting_for_match'].includes(offer.state))return null;
  return destinations[offer.product]||null;
}
export async function resumeTarget(session,reference,purchase) {
  if(reference && purchase)for(const product of Object.keys(destinations)){
    try {
      const fresh=await load(session,{product,reference});
      const key=destination(fresh,reference,purchase);
      if(key)return key;
    }catch(e){if(e.status===401)throw e;}
  }
  return 'payments';
}

function stopPolling() { clearTimeout(pollTimer); pollTimer = null; }

export function bind(root, ctx) {
  const {session, run, data, patch, rerender, goBack, navigateTo, payments: helpers = {}} = ctx;
  stopPolling();
  if (!data) return;
  const params = ctx.params || {};
  const target=destination(data,params.reference,data.purchase_id);
  if(target && !ctx.busy && data._returningToJourney && data.product===params.product &&
      (!ctx.journey || ctx.journey.current_lock_in?.id===params.reference)){
    queueMicrotask(()=>{if(ctx.isCurrent?.())ctx.afterPayment?.(target);});
  }
  const update = (next, {polls = 0} = {}) => {
    if(ctx.isCurrent && !ctx.isCurrent())return;
    const before = data.state;
    const fresh = {...next, _polls: polls, _returningToJourney:
      !!data._returningToJourney || !!data._key || ['checkout','pending'].includes(before)};
    if (!payments.settled(before) && payments.settled(fresh.state) && fresh.state !== 'not_required') helpers.haptic?.('success');
    if (['failed'].includes(fresh.state) && before !== 'failed') helpers.haptic?.('error');
    patch(fresh); rerender?.();
  };
  const reload = async (polls = 0) => {
    let next;
    try {
      // Back from the secure window: the server asks the payment gateway itself, so a payment that went
      // through just before the window closed is never shown as cancelled.
      if (data.state === 'checkout' && data.purchase_id) await payments.refresh(session, data.purchase_id);
      next = await load(session, params);
    } catch (error) {
      if (error?.status === 401) throw error;
      update({...data, state: 'unknown'}); return;
    }
    // Closed the secure window without paying: nothing was charged, say so calmly.
    if (data.state === 'checkout' && next.state === 'not_paid') next.state = 'cancelled';
    update(next, {polls});
  };
  const startPayment = () => run(async () => {
    if (data.previous_attempt === 'expired') data._key = undefined;   // Fix 3: the released attempt is never reused
    const key = data._key || payments.newKey();
    data._key = key;
    if (browserListener) { await browserListener.remove?.(); browserListener = null; }
    try {
      browserListener = await helpers.browser?.addListener?.('browserFinished', () => { reload().catch(() => {}); });
    } catch { browserListener = null; }
    const result = await payments.start({session, product: data.product, reference: params.reference, key, apiOrigin: helpers.apiOrigin, browser: helpers.browser});
    update({...data, ...result, _key: key, state: result.state === 'already_paid' ? 'already_paid' : result.state});
  });
  root.querySelector('#pay-start')?.addEventListener('click', startPayment);
  root.querySelector('#pay-check')?.addEventListener('click', () => run(async () => {
    if (data.purchase_id && data.state !== 'checkout') update({...data, ...(await payments.refresh(session, data.purchase_id))}); else await reload();
  }));
  root.querySelector('#pay-continue')?.addEventListener('click', () => {
    if (params.returnTo && ctx.navDepth > 1) goBack(); else navigateTo(params.returnTo || 'dashboard', params.returnParams);
  });
  root.querySelector('#pay-back')?.addEventListener('click', () => goBack());
  root.querySelector('#pay-receipt')?.addEventListener('click', (e) => navigateTo('payments', {receipt: e.currentTarget.dataset.purchase}));
  root.querySelectorAll('[data-policy="refund"]').forEach((a) => a.addEventListener('click', (e) => { e.preventDefault(); run(async () => { await helpers.openPolicy(); }); }));
  bindLinks(root, helpers.openLink && ((url) => run(async () => { await helpers.openLink(url); })));
  // Pending: refresh on its own every few seconds, quietly (no loader); after 2 minutes "Still confirming" with
  // Check again, and a quiet check every 30 s until the server releases the attempt (Fix 3), then Try again.
  const polls = data._polls || 0;
  const limit = payments.PENDING_POLL_LIMIT + payments.SLOW_POLL_LIMIT;
  if (data.state === 'pending' && polls < limit) {
    pollTimer = setTimeout(async () => {
      if (!root.isConnected) return;
      try {
        const next = data.purchase_id ? await payments.refresh(session, data.purchase_id) : await load(session, params);
        // a released attempt is a new start: keep a fresh key so the next Pay never reuses the old order
        if (root.isConnected) update({...data, ...next, ...(next?.previous_attempt === 'expired' ? {_key: undefined} : {})}, {polls: polls + 1});
      } catch (error) { if (error?.status === 401) return; if (root.isConnected) update(data, {polls: polls + 1}); }
    }, polls < payments.PENDING_POLL_LIMIT ? payments.PENDING_POLL_MS : payments.SLOW_POLL_MS);
  }
}

// The app came back from the hosted checkout (dhashu://pay/return): read the result.
export async function onReturn(ctx) {
  if (!ctx?.data) return;
  stopPolling();
  const was = ctx.data;
  let next;
  try { next = await load(ctx.session, ctx.params || {}); }
  catch (error) { if (error?.status === 401) throw error; next = {...was, state: 'unknown'}; }
  if (was.state === 'checkout' && next.state === 'not_paid') next.state = 'cancelled';
  if (!payments.settled(was.state) && payments.settled(next.state) && next.state !== 'not_required') ctx.payments?.haptic?.('success');
  if(ctx.isCurrent && !ctx.isCurrent())return;
  ctx.patch({...next,_returningToJourney:true});
  ctx.rerender?.();
}
