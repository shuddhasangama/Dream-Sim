// payments-verify A4: Settings › Payments. History (product, amount, date, status, Test
// label), one receipt at a time with Share (no GST invoice), and the Guru subscription:
// active / renews on / grace until / cancelled, with Cancel (confirm sheet) and Renew.
import {pageExplainer} from '../explainers.js';   // dec3 item 1a
import {date as istDate, dateTime, time as istTime} from '../dates.js';  // bgv-results: one date format everywhere (en-IN, IST)
import {money, receiptText} from '../payments.js';
import {policyLinks} from '../ui/payCard.js';
import {confirmAction} from '../ui/confirmSheet.js';
import {shareReceipt, firstName, download} from '../ui/receiptImage.js';   // quick-fixes item 10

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
      <button type="button" class="secondary receipt-share" id="receipt-share" aria-describedby="receipt-share-note"><i class="icon-slot" data-icon="share" aria-hidden="true"></i> <span class="receipt-share-label">Share receipt</span></button>
      <div class="receipt-share-note" id="receipt-share-note" role="status" aria-live="polite" hidden></div></section>` : '';
  // A late-cancellation fee the server says is still to pay. The amount is always the server's.
  const due = (data.due || []).map((d) => `<li class="pay-due-item"><div><strong>${safe(d.label)}</strong>${d.reason ? `<p class="hint">${safe(d.reason)}</p>` : ''}</div>
      <button type="button" class="primary" data-pay-due="${safe(d.product)}" data-reference="${safe(d.reference)}" ${busy ? 'disabled' : ''}>Pay ${safe(money(d.amount, d.currency))}</button></li>`).join('');
  const items = (data.payments || []).map((p) => `<li class="pay-history-item">
      <button type="button" class="settings-row" data-receipt="${safe(p.id)}" ${p.receipt ? '' : 'disabled'}>
        <span><strong>${safe(p.label)}</strong><small>${safe(when(p))} · ${safe(p.status_label)}${p.test_payment ? ' · Test' : ''}</small></span>
        <span class="pay-history-amount">${safe(money(p.amount, p.currency))}</span></button></li>`).join('');
  return `<section class="intro"><span class="eyebrow">SETTINGS</span><h1 id="payments-title" tabindex="-1">Payments</h1></section>
    ${receipt}
    ${due ? `<section class="card" aria-labelledby="due-title"><h2 id="due-title">To pay</h2><ul class="pay-history">${due}</ul></section>` : ''}
    ${pageExplainer('payments', safe)}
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
  // quick-fixes item 10: Share turns the receipt into an image and opens the phone's share sheet (web: Web
  // Share with the file, or a download). "Preparing…" while it is made; one tap at a time; closing the sheet
  // is silent; a real failure shows a calm note in the card with "Download instead" (errors stay in the screen).
  const shareButton = root.querySelector('#receipt-share');
  shareButton?.addEventListener('click', async () => {
    if (shareButton.dataset.busy === 'true') return;
    const label = shareButton.querySelector('.receipt-share-label'); const note = root.querySelector('#receipt-share-note');
    shareButton.dataset.busy = 'true'; shareButton.disabled = true; shareButton.setAttribute('aria-busy', 'true'); label.textContent = 'Preparing…';
    if (note) { note.hidden = true; note.replaceChildren(); }
    try {
      const result = await (ctx.shareReceipt || shareReceipt)(data.receipt, {name: firstName(ctx.profile), platform: ctx.platform || 'web'});
      if (result === 'downloaded') ctx.payments?.toast?.('Receipt image saved.');
    } catch (error) {
      if (note) {
        const again = document.createElement('button'); again.type = 'button'; again.className = 'text-button'; again.textContent = 'Download instead';
        again.addEventListener('click', () => { if (error.blob) { download(error.blob, error.fileName); note.hidden = true; } else { navigator.clipboard?.writeText(receiptText(data.receipt)); note.textContent = 'Receipt details copied.'; } });
        note.replaceChildren(document.createTextNode("Couldn't open sharing on this phone. "), again); note.hidden = false;
      }
    } finally {
      delete shareButton.dataset.busy; shareButton.disabled = false; shareButton.removeAttribute('aria-busy'); label.textContent = 'Share receipt';
    }
  });
  root.querySelectorAll('[data-pay-due]').forEach((b) => b.addEventListener('click', () => navigateTo('pay', {product: b.dataset.payDue, reference: b.dataset.reference, returnTo: 'payments'})));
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
