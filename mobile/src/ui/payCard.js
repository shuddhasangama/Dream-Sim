// payments-verify: the one pay card every paid step shows (Verification, Plan your date,
// Enter relationship, Engaged/Married, Guru). Price and wording come from the server.
// One action: open the pay screen. The card never unlocks anything by itself.
import {money} from '../payments.js';
import * as payments from '../payments.js';

export function policyLinks(links, safe) {
  if (!links) return '';
  const items = [`<a href="#" data-policy="refund">Refund &amp; cancellation policy</a>`];
  // signup-pay: Terms and Privacy open in the in-app browser too (data-policy-link) when the app gives openLink.
  if (links.terms) items.push(`<a href="${safe(links.terms)}" data-policy-link target="_blank" rel="noopener">Terms</a>`);
  if (links.privacy) items.push(`<a href="${safe(links.privacy)}" data-policy-link target="_blank" rel="noopener">Privacy</a>`);
  return `<p class="pay-links hint">${items.join(' · ')}</p>`;
}

export function testLabel(offer, safe) {
  return offer?.test_payment ? `<span class="pay-chip" role="note">${safe('Test payment')}</span>` : '';
}

const STATUS = {
  paid: ['done', 'Paid', 'check'], already_paid: ['done', 'Paid', 'check'], waiting_for_match: ['wait', 'Waiting for your match', 'progress'],
  pending: ['wait', 'Confirming payment', 'progress'], failed: ['attention', 'Payment did not go through', 'warning'], cancelled: ['wait', 'Payment cancelled', 'no'],
};

export function render(offer, safe, {id = 'pay-card', title, busy = false} = {}) {
  if (!offer || offer.state === 'not_required') return '';
  const price = money(offer.amount, offer.currency) + (offer.recurring ? ' / month' : '');
  const [tone, label, glyph] = STATUS[offer.state] || [];
  const unavailable = offer.state === 'unavailable';
  // Fix 3: "Confirming payment" always has a way on (the pay screen checks again, then offers a new payment).
  const action = ['paid', 'already_paid'].includes(offer.state) || unavailable ? '' :
    `<button type="button" class="${offer.state === 'pending' ? 'secondary' : 'primary'} pay-open" data-pay="${safe(offer.product)}" ${busy ? 'disabled' : ''}>${offer.state === 'pending' ? 'Check payment' : offer.state === 'waiting_for_match' ? 'See payment' : offer.state === 'failed' || offer.state === 'cancelled' ? 'Try again' : 'Pay ' + safe(price)}</button>`;
  const partner = offer.both_pay && offer.state === 'not_paid' && offer.partner_paid ? '<p class="hint" role="status">Your match has paid their share. Pay yours to open this step.</p>' : '';
  const expired = offer.state === 'not_paid' && offer.previous_attempt === 'expired' ? `<p class="hint" role="status">${safe(payments.EXPIRED_NOTE)}</p>` : '';
  return `<section class="card pay-card" id="${safe(id)}" aria-labelledby="${safe(id)}-title">
    <div class="pay-card-head"><h2 id="${safe(id)}-title">${safe(title || offer.label)}</h2>${testLabel(offer, safe)}</div>
    ${label ? `<p class="pay-state is-${tone}" role="status"><i class="icon-slot" data-icon="${glyph}" aria-hidden="true"></i> ${safe(label)}</p>` : ''}
    <p class="pay-price">${safe(price)}${offer.both_pay ? ' <span class="hint">each</span>' : ''}</p>
    <p>${safe(unavailable ? 'Payments are not open yet. We will show this here as soon as it opens.' : offer.unlocks)}</p>
    ${partner}${expired}${action}${policyLinks(offer.links, safe)}</section>`;
}

// open(product): navigate to the pay screen; openPolicy(): the refund policy page.
export function bind(root, {open, openPolicy, openLink}) {
  root.querySelectorAll?.('.pay-open').forEach((b) => b.addEventListener('click', () => open(b.dataset.pay)));
  root.querySelectorAll?.('[data-policy="refund"]').forEach((a) => a.addEventListener('click', (e) => { e.preventDefault(); openPolicy?.(); }));
  bindLinks(root, openLink);
}
// Terms / Privacy: in the in-app browser when the app can open it; otherwise the plain link.
export function bindLinks(root, openLink) {
  if (!openLink) return;
  root.querySelectorAll?.('[data-policy-link]').forEach((a) => a.addEventListener('click', (e) => { e.preventDefault(); openLink(a.getAttribute('href')); }));
}
