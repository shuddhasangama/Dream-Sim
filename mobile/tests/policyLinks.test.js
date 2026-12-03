// Play launch (3 Dec): Privacy policy and Terms links (Settings and the sign-up helper).
import test from 'node:test';
import assert from 'node:assert/strict';
import {policyUrl, policyItems, policyLinks, bindPolicyLinks} from '../src/ui/policyLinks.js';
import * as settings from '../src/screens/settings.js';

const safe = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const CONFIG = {privacy_url: 'https://dhashu.com/privacy', terms_url: 'https://dhashu.com/terms'};

test('policyUrl: https only, no credentials, no markup, not too long', () => {
  assert.equal(policyUrl('https://dhashu.com/privacy'), 'https://dhashu.com/privacy');
  for (const bad of [undefined, null, '', '   ', 'http://dhashu.com/privacy', 'javascript:alert(1)', '//dhashu.com/privacy', '/privacy',
    'https://user:pw@dhashu.com/p', 'https://dhashu.com/"onmouseover="x', 'https://dhashu.com/<b>', 'data:text/html,hi',
    'https://dhashu.com/' + 'a'.repeat(300), 42, {}]) {
    assert.equal(policyUrl(bad), null, String(bad).slice(0, 40));
  }
});

test('policyLinks: hidden when neither URL is set, or both are unsafe', () => {
  assert.equal(policyLinks(null, safe), '');
  assert.equal(policyLinks({}, safe), '');
  assert.equal(policyLinks({privacy_url: null, terms_url: ''}, safe), '');
  assert.equal(policyLinks({privacy_url: 'http://x.example/p', terms_url: 'javascript:alert(1)'}, safe), '');
});

test('policyLinks signup: "By continuing you agree to our Privacy policy" (+ "and Terms" when set)', () => {
  const both = policyLinks(CONFIG, safe, {mode: 'signup'});
  assert.match(both, /^<p class="hint policy-links policy-links-signup" id="policy-links">By continuing you agree to our <a href="https:\/\/dhashu\.com\/privacy" data-policy-link="privacy"[^>]*>Privacy policy<\/a> and <a href="https:\/\/dhashu\.com\/terms" data-policy-link="terms"[^>]*>Terms<\/a>\.<\/p>$/);
  assert.equal(policyLinks(CONFIG, safe), both);                                     // signup is the default
  const onlyPrivacy = policyLinks({privacy_url: 'https://dhashu.com/privacy'}, safe, {mode: 'signup'});
  assert.match(onlyPrivacy, /By continuing you agree to our <a [^>]*>Privacy policy<\/a>\.<\/p>/);
  assert.doesNotMatch(onlyPrivacy, /Terms/);
  const insecureTerms = policyLinks({privacy_url: 'https://dhashu.com/privacy', terms_url: 'http://insecure.example/terms'}, safe);
  assert.doesNotMatch(insecureTerms, /insecure|Terms/);
  assert.deepEqual(policyItems(CONFIG).map((i) => i.key), ['privacy', 'terms']);
});

test('policyLinks login: a small "Privacy policy" link only', () => {
  const html = policyLinks(CONFIG, safe, {mode: 'login'});
  assert.match(html, /^<p class="hint policy-links policy-links-login" id="policy-links"><a href="https:\/\/dhashu\.com\/privacy" data-policy-link="privacy" target="_blank" rel="noopener">Privacy policy<\/a><\/p>$/);
  assert.doesNotMatch(html, /Terms|agree/);
  assert.equal(policyLinks({terms_url: 'https://dhashu.com/terms'}, safe, {mode: 'login'}), '');
});

test('policyLinks: the URL is escaped in the attribute', () => {
  const html = policyLinks({privacy_url: 'https://dhashu.com/privacy?a=1&b=2'}, safe);
  assert.match(html, /href="https:\/\/dhashu\.com\/privacy\?a=1&amp;b=2"/);
  assert.doesNotMatch(html, /a=1&b=2/);
});

function fakeRoot(hrefs) {
  const anchors = hrefs.map((href) => ({href, handlers: {}, getAttribute: () => href, addEventListener(ev, fn) { this.handlers[ev] = fn; }}));
  return {anchors, querySelector: () => null, querySelectorAll: (sel) => (sel === 'a[data-policy-link]' ? anchors : [])};
}

test('bindPolicyLinks: a tap opens the in-app browser with the https URL', async () => {
  const root = fakeRoot(['https://dhashu.com/privacy', 'http://insecure.example/x']);
  const opened = [];
  bindPolicyLinks(root, (url) => { opened.push(url); return Promise.resolve(); });
  let prevented = 0;
  root.anchors[0].handlers.click({preventDefault() { prevented++; }});
  root.anchors[1].handlers.click({preventDefault() { prevented++; }});
  assert.deepEqual(opened, ['https://dhashu.com/privacy']);
  assert.equal(prevented, 1);
  bindPolicyLinks(fakeRoot(['https://dhashu.com/privacy']), undefined);   // no opener: plain links, no throw
});

function legalRoot(ids) {
  const rows = ids.map(([id, url]) => ({id, handlers: {}, getAttribute: (n) => (n === 'data-legal-url' ? url : null), addEventListener(ev, fn) { this.handlers[ev] = fn; }}));
  return {rows, querySelector: () => null, querySelectorAll: (sel) => (sel === '[data-legal-url]' ? rows : [])};
}

test('settings: Legal & privacy group with Privacy, Refund, deletion info; Terms only when set', () => {
  const data = {phone: '+919876543210', passwordSet: true, notifications: {preferences: {}}};
  const html = settings.render({safe, data, settings: {config: {...CONFIG, delete_account_url: 'https://api.dhashu.com/delete-account'}}});
  const legal = html.slice(html.indexOf('id="set-legal"'), html.indexOf('id="set-delete"'));
  assert.match(html, /<h2 id="set-legal">Legal &amp; privacy<\/h2>/);
  assert.match(legal, /id="settings-privacy-policy" data-legal-url="https:\/\/dhashu\.com\/privacy"><span>Privacy policy<\/span>/);
  assert.match(legal, /id="settings-refund-policy"><span>Refund &amp; cancellation policy<\/span>/);
  assert.match(legal, /id="settings-deletion-info" data-legal-url="https:\/\/api\.dhashu\.com\/delete-account"><span>How account deletion works<\/span>/);
  assert.match(legal, /id="settings-terms" data-legal-url="https:\/\/dhashu\.com\/terms"><span>Terms of use<\/span>/);
  assert.equal((legal.match(/data-icon="chevron"/g) || []).length, 4);              // same row style, with chevrons
  assert.match(html, /id="settings-delete" class="danger">Delete account<\/button>\s*<a class="settings-row" href="#" id="settings-delete-info"/);
  assert.doesNotMatch(html, /will be linked here/);
  const payments = html.slice(html.indexOf('id="set-payments"'), html.indexOf('id="set-security"'));
  assert.doesNotMatch(payments, /settings-refund-policy/);                            // moved to Legal & privacy

  const root = legalRoot([['settings-privacy-policy', 'https://dhashu.com/privacy'], ['settings-deletion-info', '/delete-account'], ['x', 'javascript:alert(1)'], ['y', '//evil.example/x']]);
  const opened = [];
  settings.bind(root, {payments: {openLink: async (url) => { opened.push(url); }}, settings: {}});
  for (const r of root.rows) r.handlers.click({preventDefault() {}});
  assert.deepEqual(opened, ['https://dhashu.com/privacy', '/delete-account']);
});

test('settings: without server links, our own /privacy and /delete-account; no Terms', () => {
  const data = {phone: null, notifications: {preferences: {}}};
  const html = settings.render({safe, data, settings: {config: {privacy_url: null, terms_url: 'http://insecure.example/terms', delete_account_url: '/delete-account'}}});
  assert.match(html, /id="settings-privacy-policy" data-legal-url="\/privacy"/);
  assert.match(html, /id="settings-deletion-info" data-legal-url="\/delete-account"/);
  assert.doesNotMatch(html, /Terms of use|insecure\.example/);
  assert.deepEqual(settings.legalLinks(null), {privacy: '/privacy', deletion: '/delete-account', terms: null});
});
