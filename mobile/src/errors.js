// e2e-flow 4/5: one central error catalogue for the app (errorCatalogue.json, generated
// from every error code the server can return; test_error_catalogue.py keeps it complete).
//
// describe(error) -> {code, title, message, action, actionLabel}
//   - plain, kind, specific words; one action (Retry / Fix it / Go to X / Contact support…)
//   - never a raw code, stack trace, SQL or provider name: the server's own sentence is used
//     only for codes marked useServerMessage (field-level wording like "Enter +91 followed
//     by exactly 10 digits") and only when it looks member-safe; otherwise the catalogue line.
//   - network, timeout, offline, 429 (with the wait time when the server gives one), 5xx,
//     503 maintenance and unknown errors each have their own entry.
// report(error) sends the technical code (never personal data) to Sentry when enabled.
import catalogue from './errorCatalogue.json' with {type: 'json'};

export const SUPPORT_EMAIL = catalogue.support;
export const CODES = catalogue.codes;

export const ACTION_LABELS = {
  retry: 'Retry', fix: 'Fix it', refresh: 'Refresh', signin: 'Sign in', support: 'Contact support',
  update: 'Update DhaShu', wait: 'OK', back: 'Go back',
  'go:dashboard': 'Go to Home', 'go:reach': 'Go to REACH', 'go:week': 'Go to Week', 'go:guru': 'Go to Guru',
  'go:verify': 'Go to Verification', 'go:prefs': 'Add date preferences', 'go:settings': 'Go to Settings',
};

// Words members should never see: provider and infrastructure names, code-ish text.
const PROVIDERS = /\b(signzy|razorpay|payu|openai|gpt|msg91|postgres(?:ql)?|sqlite|sql|flask|python|redis|railway|alembic|webhook|traceback|exception|stack|null|undefined|json|nonce|adapter|sandbox|config(?:ure|uration)?|\.py)\b/i;
const CODEISH = /[a-z]+_[a-z_]+|[{}<>\[\]=*]|\b[A-Z]{2,}_[A-Z_]+\b|0x[0-9a-f]+|\b(?:select|insert|update|delete)\b[\s\S]*\b(?:from|into|set|where)\b/i;

export function memberSafe(text) {
  const s = String(text || '').trim();
  return !!s && s.length <= 160 && !PROVIDERS.test(s) && !CODEISH.test(s);
}

// Which catalogue entry an error belongs to, including errors with no server code.
export function codeFor(error) {
  const status = Number(error?.status ?? 0);
  const code = typeof error?.code === 'string' ? error.code : '';
  if (code && CODES[code]) {
    // A generic envelope code on a 5xx says less than the status itself.
    if (code === 'internal_error' || (code === 'auth_unavailable' && status === 503 && !error?.message)) return status === 503 ? 'maintenance' : 'server_error';
    return code;
  }
  if (error?.offline || (typeof navigator !== 'undefined' && navigator.onLine === false && status === 0 && code === 'network')) return 'offline';
  if (error?.timeout) return 'timeout';
  // No server code and no HTTP status: a sentence the app itself wrote (a form or flow
  // check, e.g. "Passwords do not match."). Shown as written when it is member-safe.
  if (status === 0) return memberSafe(error?.message) ? 'app' : 'unknown';
  if (status === 401) return 'session_expired';
  if (status === 429) return 'rate_limited';
  if (status === 503) return 'maintenance';
  if (status >= 500) return 'server_error';
  if (status === 404) return 'not_found';
  if (status === 403) return 'forbidden';
  if (status === 409) return 'state_conflict';
  if (status === 400 || status === 422) return 'validation_error';
  return 'unknown';
}

// "Please wait 15 minutes…" -> "15 minutes"; also seconds/hours and "tomorrow".
export function waitTime(text) {
  const m = String(text || '').match(/(\d+)\s*(second|minute|hour|day)s?/i);
  if (m) return `${m[1]} ${m[2].toLowerCase()}${m[1] === '1' ? '' : 's'}`;
  return /tomorrow|daily|today/i.test(String(text || '')) ? 'until tomorrow' : '';   // "Daily … limit reached" too
}

export function describe(error) {
  const code = codeFor(error);
  if (code === 'app') return {code, title: '', message: String(error.message).trim(), action: null, actionLabel: ''};
  const entry = CODES[code] || CODES.unknown;
  let message = entry.message;
  const server = String(error?.message || '').trim();
  if (code === 'rate_limited') {
    const wait = waitTime(server);
    if (wait) message = wait === 'until tomorrow' ? 'You have reached today’s limit. Please try again tomorrow.' : `You have tried this several times. Please wait ${wait}, then try again.`;
  } else if (entry.useServerMessage && memberSafe(server)) {
    message = server;
  }
  return {code, title: entry.title, message, action: entry.action, actionLabel: ACTION_LABELS[entry.action] || 'OK'};
}

// One line for places that show only text (toasts are never used for errors).
export function sentence(error) {
  const d = describe(error);
  return !d.title || d.message.startsWith(d.title) ? d.message : `${d.title}. ${d.message}`;
}

// Sentry: the technical code and HTTP status only — never the message, URL or any field.
let sink = null;
export function setReporter(fn) { sink = fn; }
export function report(error) {
  const d = describe(error);
  const status = Number(error?.status ?? 0);
  if (!sink || ['network', 'offline', 'timeout', 'validation_error', 'invalid_code', 'invalid_credentials'].includes(d.code)) return d.code;
  try { sink({code: d.code, status}); } catch { /* reporting never breaks the app */ }
  return d.code;
}

// Sentry: a bug in the app's own code (not an API answer), with its stack so it can be
// found. `where` says which part caught it (e.g. "bind:chemistry"). Events pass the same
// scrubbing as every other Sentry event (monitoring.js scrubEvent).
let crashSink = null;
export function setCrashReporter(fn) { crashSink = fn; }
export function reportCrash(error, where) {
  if (!crashSink) return;
  try { crashSink(error, where); } catch { /* reporting never breaks the app */ }
}

// hide: actions that make no sense where the card is shown (e.g. "Sign in" on the sign-in screen).
export function render(error, safe, {retry = false, hide = []} = {}) {
  const d = describe(error);
  const action = (d.action === 'retry' && !retry) || hide.includes(d.action) ? null : d.action;
  return `<div id="notice" role="alert" class="notice is-error error-card" tabindex="-1" data-error-code="${safe(d.code)}">
    ${d.title ? `<strong class="error-title">${safe(d.title)}</strong>` : ''}<span class="error-message">${safe(d.message)}</span>
    ${action && action !== 'wait' ? `<button type="button" id="notice-action" class="secondary" data-error-action="${safe(action)}">${safe(ACTION_LABELS[action] || 'OK')}</button>` : ''}</div>`;
}
