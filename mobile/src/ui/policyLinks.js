// Play launch (3 Dec): "Privacy policy" and "Terms" links, wherever the app shows them (Settings and the
// welcome / sign-up screen). The URLs are runtime config from the server (GET /api/v1/catalog/app-config:
// privacy_url, terms_url, set on the server with DHASHU_PRIVACY_URL / DHASHU_TERMS_URL), never a literal.
// Rules: https only; a missing or unsafe URL hides that link (never a dead link); both missing = ''.
// The links open in the in-app browser, the same way the refund policy does (ctx.payments.openLink).

const MAX = 300;

// The URL itself when it is a plain https address, else null.
export function policyUrl(value) {
  if (typeof value !== 'string') return null;
  const text = value.trim();
  if (!text || text.length > MAX || !/^https:\/\//i.test(text) || /[\s<>"'`\\]/.test(text)) return null;
  try {
    const url = new URL(text);
    if (url.protocol !== 'https:' || !url.hostname || url.username || url.password) return null;
    return text;
  } catch { return null; }
}

// [{key, label, href}] for the links that are set, Privacy first.
export function policyItems(config) {
  const c = config || {};
  return [['privacy', 'Privacy policy', c.privacy_url], ['terms', 'Terms', c.terms_url]]
    .map(([key, label, url]) => ({key, label, href: policyUrl(url)}))
    .filter((item) => item.href);
}

// The line under the sign-in / sign-up form. '' when no link is set (never a dead link).
// dec3 phone fixes O3 (owner, 3 Dec):
//   mode 'signup' (default): "By continuing you agree to our Privacy policy" (+ " and Terms" when terms_url is set);
//   mode 'login': a small footer link "Privacy policy" only.
export function policyLinks(config, safe, {mode = 'signup', className = 'policy-links'} = {}) {
  const items = policyItems(config);
  const anchor = (i) => `<a href="${safe(i.href)}" data-policy-link="${i.key}" target="_blank" rel="noopener">${safe(i.label)}</a>`;
  if (mode === 'login') {
    const privacy = items.find((i) => i.key === 'privacy');
    return privacy ? `<p class="hint ${safe(className)} policy-links-login" id="policy-links">${anchor(privacy)}</p>` : '';
  }
  if (!items.length) return '';
  return `<p class="hint ${safe(className)} policy-links-signup" id="policy-links">By continuing you agree to our ${items.map(anchor).join(' and ')}.</p>`;
}

// Taps open the in-app browser (open(url) is ctx.payments.openLink, as for the refund policy); the
// normal link is only the fallback when no opener is given.
export function bindPolicyLinks(root, open) {
  if (typeof open !== 'function') return;
  root?.querySelectorAll?.('a[data-policy-link]').forEach((a) => a.addEventListener('click', (e) => {
    const href = policyUrl(a.getAttribute('href'));
    if (!href) return;
    e.preventDefault();
    Promise.resolve(open(href)).catch(() => {});
  }));
}
