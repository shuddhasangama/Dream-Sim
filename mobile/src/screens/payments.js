// payments-verify A4: Settings › Payments. History (product, amount, date, status, Test
// label), one receipt at a time with Share (no GST invoice), and the Guru subscription:
// active / renews on / grace until / cancelled, with Cancel (confirm sheet) and Renew.
import {date as istDate, dateTime, time as istTime} from '../dates.js';  // bgv-results: one date format everywhere (en-IN, IST)
import {money, receiptText} from '../payments.js';
import {policyLinks} from '../ui/payCard.js';
import {confirmAction} from '../ui/confirmSheet.js';

export async function load(session, params = {}) {
  const history = await session.get('/api/v1/payments/history');
  const receipt = params.receipt ? await session.get(`/api/v1/payments/receipts/${encodeURIComponent(params.receipt)}`).catch((e) => { if (e?.status === 401) throw e; return null; }) : null;
  return {...history, receipt};
}

const day = (epoch) => epoch ? (istDate(epoch) || '—') : '—';
// payments polish (owner, 2 Dec): checkout start and Razorpay's confirmation are two different times;
// never both called "Paid". "Started 2 Dec 2026, 12:58 am · Paid 1:02 am" (date once when it is the same day).
export const when = (p) => {
  if (p?.started_at && p?.paid_at) return `Started ${dateTime(p.started_at)} · Paid ${istDate(p.started_at) === istDate(p.paid_at) ? istTime(p.paid_at) : dateTime(p.paid_at)}`;
  if (p?.paid_at) return `Paid ${dateTime(p.paid_at)}`;
  if (p?.started_at) return `Started ${dateTime(p.started_at)}`;
  return day(p?.date);
};

export function guruLine(g) {
  // guru-admin (owner, 2 Dec): an owner gift or Guru free for everyone. No Renew / Cancel: nothing is paid.
  if (g?.free_for_all) return {tone: 'done', text: 'Free for everyone right now'};
  if (g?.free_access) return {tone: 'done', text: g.ends_at ? `Free access until ${day(g.ends_at)}` : 'Free access'};
  if (g?.tester) return {tone: 'done', text: 'Tester access (test mode)'};   // guru-testers: no subscription, no receipt
  if (g?.state === 'free_ending') return {tone: 'wait', text: 'Guru is now ₹199/month · subscribe to keep chatting', renew: true};
  if (!g || !g.required) return null;
  switch (g.state) {
    case 'active': return {tone: 'done', text: `Active · renews on ${day(g.next_renewal)}`, cancel: true};
    case 'cancelled_active': return {tone: 'wait', text: `Cancelled · Guru stays open until ${day(g.paid_until)}`};
    case 'grace': return {tone: 'attention', text: `Renewal did not go through · Guru stays open until ${day(g.grace_until)}`, renew: true, cancel: true};
    case 'locked': return {tone: 'attention', text: 'Guru is paused · renew to keep chatting', renew: true};
    default: return {tone: 'wait', text: 'Not subscribed', renew: true};
  }
}

export function render({data, safe, busy = false}) {
  if (!data) return '<section class="card"><p>Loading payments…</p></section>';
  const g = guruLine(data.guru);
  const r = data.receipt;
  const receipt = r ? `<section class="card pay-receipt" id="pay-receipt-card" aria-labelledby="receipt-title">
      <h2 id="receipt-title">Receipt ${safe(r.receipt_number)}</h2>${r.test_payment ? '<span class="pay-chip" role="note">Test payment</span>' : ''}
      <p class="settings-fact"><span>${safe(r.label)}</span><strong>${safe(money(r.amount, r.currency))}</strong></p>
      <p class="settings-fact"><span>Paid</span><strong>${safe(day(r.paid_at))}</strong></p>
      <p class="settings-fact"><span>Status</span><strong>${safe(r.status_label || '')}</strong></p>
      ${r.paid_until ? `<p class="settings-fact"><span>Paid until</span><strong>${safe(day(r.paid_until))}</strong></p>` : ''}
      <p class="settings-fact"><span>Payment reference</span><strong>${safe(r.payment_reference || '—')}</strong></p>
      <p class="hint">${safe(r.note)}</p>
      <button type="button" class="secondary" id="receipt-share">Share receipt</button></section>` : '';
  const items = (data.payments || []).map((p) => `<li class="pay-history-item">
      <button type="button" class="settings-row" data-receipt="${safe(p.id)}" ${p.receipt ? '' : 'disabled'}>
        <span><strong>${safe(p.label)}</strong><small>${safe(when(p))} · ${safe(p.status_label)}${p.test_payment ? ' · Test' : ''}</small></span>
        <span class="pay-history-amount">${safe(money(p.amount, p.currency))}</span></button></li>`).join('');
  return `<section class="intro"><span class="eyebrow">SETTINGS</span><h1 id="payments-title" tabindex="-1">Payments</h1></section>
    ${receipt}
    ${g ? `<section class="card" aria-labelledby="guru-sub-title"><h2 id="guru-sub-title">Guru subscription</h2>
      <p class="pay-state is-${g.tone}" role="status">${safe(g.text)}</p>
      ${g.renew ? `<button type="button" class="primary" id="guru-renew" ${busy ? 'disabled' : ''}>${data.guru.state === 'not_subscribed' ? 'Subscribe to Guru' : 'Renew Guru'}</button>` : ''}
      ${g.cancel ? `<button type="button" class="secondary" id="guru-cancel" ${busy ? 'disabled' : ''}>Cancel Guru</button>` : ''}
      <p class="hint">Cancel anytime. Guru stays open until the end of the month you have paid for.</p></section>` : ''}
    <section class="card" aria-labelledby="history-title"><h2 id="history-title">History</h2>
      ${items ? `<ul class="pay-history">${items}</ul>` : '<p class="empty-state">No payments yet. Your receipts will appear here.</p>'}</section>
    ${policyLinks(data.links, safe)}`;
}

export function bind(root, ctx) {
  const {session, run, data, patch, navigateTo} = ctx;
  if (!data) return;
  root.querySelectorAll('[data-receipt]').forEach((b) => b.addEventListener('click', () => run(async () => {
    const receipt = await session.get(`/api/v1/payments/receipts/${encodeURIComponent(b.dataset.receipt)}`);
    patch({...data, receipt}); ctx.rerender?.();
    root.querySelector('#pay-receipt-card')?.scrollIntoView?.({block: 'start'});
  })));
  root.querySelector('#receipt-share')?.addEventListener('click', async () => {
    const text = receiptText(data.receipt);
    try {
      if (navigator.share) await navigator.share({title: 'DhaShu receipt', text});
      else { await navigator.clipboard?.writeText(text); ctx.payments?.toast?.('Receipt copied.'); }
    } catch { /* closed the share sheet */ }
  });
  root.querySelector('#guru-renew')?.addEventListener('click', () => navigateTo('pay', {product: 'guru', returnTo: 'guru'}));
  root.querySelector('#guru-cancel')?.addEventListener('click', async () => {
    const ok = await confirmAction({title: 'Cancel Guru?', body: 'No more monthly payments will be taken. Guru stays open until the end of the month you have paid for.', confirm: 'Cancel Guru', cancel: 'Keep Guru', danger: true});
    if (!ok) return;
    run(async () => {
      const guru = await session.post('/api/v1/payments/guru/cancel', {});
      patch({...data, guru}); ctx.payments?.toast?.('Guru cancelled. It stays open until the end of your paid month.');
    });
  });
  root.querySelectorAll('[data-policy="refund"]').forEach((a) => a.addEventListener('click', (e) => { e.preventDefault(); ctx.payments?.openPolicy?.(); }));
}
