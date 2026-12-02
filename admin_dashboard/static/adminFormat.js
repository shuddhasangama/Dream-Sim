'use strict';
// bgv-results "Funnel fix" (owner, 2 Dec): ONE number / percent / money formatter for every admin page.
// Never "--", "-0", "NaN", "undefined", "null", a negative percent or a raw 1/0: "—" means nothing to show.
// Indian grouping (1,23,456) and ₹ for money (amounts arrive in paise). Loaded before dashboard.js
// (window.AdminFormat); node unit tests require() it (mobile/tests/adminFormat.test.js).
(function (root) {
  const NOTHING = '—';
  const empty = (v) => v === null || v === undefined || v === '' || (typeof v === 'string' && ['nan', 'null', 'undefined', '-'].includes(v.trim().toLowerCase()));
  function toNumber(v) {
    if (empty(v) || typeof v === 'boolean') return null;
    const n = typeof v === 'number' ? v : Number(String(v).replace(/,/g, ''));
    return Number.isFinite(n) ? n : null;
  }
  function num(v, digits = 0) {
    const n = toNumber(v);
    if (n === null) return NOTHING;
    const fixed = Number(n.toFixed(digits));
    return (Object.is(fixed, -0) ? 0 : fixed).toLocaleString('en-IN', {maximumFractionDigits: digits});
  }
  // A share of something: never negative (a negative share is a counting error, shown as nothing).
  function pct(v) {
    const n = toNumber(v);
    if (n === null || n < 0) return NOTHING;
    return num(Math.min(n, 100), 1) + '%';
  }
  function money(minor) {
    const n = toNumber(minor);
    if (n === null) return NOTHING;
    return '₹' + (Object.is(n, -0) ? 0 : n / 100).toLocaleString('en-IN', {minimumFractionDigits: n % 100 ? 2 : 0, maximumFractionDigits: 2});
  }
  // Funnel drop-off from the step before: "1 left (20%)", "—" when nobody left, '' for the first step.
  function dropText(step) {
    if (!step || step.drop === null || step.drop === undefined) return '';
    const n = toNumber(step.drop);
    if (!n || n < 0) return NOTHING;
    return `${num(n)} left` + (pct(step.drop_pct) === NOTHING ? '' : ` (${pct(step.drop_pct)})`);
  }
  function conversionText(step) {
    const p = pct(step && step.conversion_pct);
    return p === NOTHING ? '' : `${p} of sign-ups`;
  }
  // Text that must never reach the screen (the every-page check uses the same rule).
  const BAD = /--\d|(^|[^\w.])-0(?![\d.])|\bNaN\b|\bundefined\b|\bnull\b|-\d+(\.\d+)?%/;
  const api = {NOTHING, num, pct, money, dropText, conversionText, toNumber, BAD};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.AdminFormat = api;
})(typeof window !== 'undefined' ? window : globalThis);
