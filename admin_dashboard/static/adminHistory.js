'use strict';
// Admin "Back" (owner, 2 Dec): one shared Back control on every view that is not a top-level sidebar page.
// Pure helpers over the view's URL state (the ?s=…&member=… parameters dashboard.js already writes):
//  - isTopLevel(): a sidebar page (with its own search, filters and paging) shows no Back.
//  - plan(): Back goes to the exact previous admin view (history.back(), which restores its filters,
//    search, page and scroll), or, when the view was opened directly from a link, to its parent list.
//  - entry()/withScroll(): what each history entry remembers (where it came from, and its scroll).
// Never a URL outside the admin: only this page's own query strings are used.
// Loaded before dashboard.js (window.AdminHistory); node unit tests require() it.
(function (root) {
  const DEEP = ['member', 'detail', 'receipt', 'report', 'op', 'cohort'];
  const asObject = (p) => (p && typeof p.get === 'function' ? Object.fromEntries(p.entries()) : {...(p || {})});

  function isTopLevel(params) {
    const p = asObject(params);
    return !DEEP.some((k) => p[k]);
  }
  function shortId(id, n = 14) {
    const s = String(id || '');
    return s.length > n ? s.slice(0, n - 1) + '…' : s;
  }
  // The name of a view, as "Back to <name>" and in the breadcrumb.
  function labelOf(params, labels) {
    const p = asObject(params), s = p.s || 'overview', names = labels || {};
    if (p.member) return 'Member ' + shortId(p.member);
    if (p.detail) return 'Support summary';
    if (p.receipt) return 'Receipt';
    if (p.report) return 'Problem report';
    if (p.op) return names.checks || 'Verification & errors';
    if (p.cohort) return p.cl || 'Filtered members';
    return names[s] || s;
  }
  // Where a view opened straight from a link goes back to.
  function parentOf(params, labels) {
    const p = asObject(params), names = labels || {};
    let to = null;
    if (p.member || p.detail) to = {s: 'users'};
    else if (p.receipt) to = {s: 'payments'};
    else if (p.report) to = {s: 'problems'};
    else if (p.op) to = {s: 'checks'};
    else if (p.cohort) to = {s: 'overview'};
    if (!to) return null;
    return {params: to, label: names[to.s] || to.s};
  }
  // What the Back control does for the current view.
  //  state: history.state of the current entry; params: the current view; labels: section names.
  function plan(state, params, labels) {
    if (isTopLevel(params)) return null;
    if (state && state.admin && typeof state.from === 'string') return {mode: 'history', label: state.fromLabel || 'previous page'};
    const parent = parentOf(params, labels);
    return parent ? {mode: 'parent', label: parent.label, params: parent.params} : null;
  }
  function crumbs(params, labels) {
    if (isTopLevel(params)) return [];
    const parent = parentOf(params, labels);
    return [parent ? parent.label : null, labelOf(params, labels)].filter(Boolean);
  }
  // A new history entry: where it came from (that view's query string and name) and its own scroll.
  function entry(fromQuery, fromLabel) {
    return {admin: 1, from: typeof fromQuery === 'string' ? fromQuery : undefined, fromLabel: fromLabel || undefined, scrollY: 0};
  }
  function withScroll(state, y) {
    const n = Number(y);
    return {...(state && typeof state === 'object' ? state : {admin: 1}), admin: 1, scrollY: Number.isFinite(n) && n > 0 ? Math.round(n) : 0};
  }
  function scrollOf(state) {
    const n = Number(state && state.scrollY);
    return Number.isFinite(n) && n > 0 ? n : 0;
  }
  const api = {isTopLevel, labelOf, parentOf, plan, crumbs, entry, withScroll, scrollOf, shortId};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.AdminHistory = api;
})(typeof window !== 'undefined' ? window : globalThis);
