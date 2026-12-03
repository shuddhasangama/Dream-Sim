import {icon} from '../icons.js';
// forms batch (Parts A and B): effortless typing on every form, applied after each render.
// Pure helpers are exported for unit tests; enhance(root) wires them on the live DOM.
//   - the right keyboard per field and "Next" / "Done" that move or submit (no keyboard trap);
//   - a Clear (✕) button inside text fields (never passwords or codes); focus stays in the field;
//   - character counters that match the field's own maxlength (the server's limit);
//   - calm live checks after the member pauses or leaves the field (never on the first key);
//   - clear "Required" markers, an inline error under each field, a summary above the main
//     button, a jump to the first error, and typed values kept;
//   - phone numbers shown as +91 98765 43210 (the server still validates and normalises);
//   - auto-focus on the first empty required field when a form opens (not on first app open).
import {passwordProblems, strength, STRENGTH_LABELS} from './passwordRules.js';

const TEXTUAL = 'input:not([type]),input[type=text],input[type=search],input[type=email],input[type=tel],input[type=url],input[type=number],input[type=password],textarea';
const CLEARABLE = 'input:not([type]),input[type=text],input[type=search],input[type=email],input[type=url]';
export const LIVE_DELAY_MS = 700;

// ── phone ───────────────────────────────────────────────────────────────────────────────
// Any pasted shape (+91 98765-43210, 091 9876543210, (98765) 43210…) -> the 10 national digits.
export function phoneDigits(value) {
  let d = String(value || '').replace(/\D/g, '');
  if (d.length > 10 && d.startsWith('91')) d = d.slice(2);
  if (d.length > 10 && d.startsWith('0')) d = d.replace(/^0+/, '');
  return d.slice(0, 10);
}
// The field shows the national part with a space: 98765 43210 (the +91 is the country box).
export function formatPhone(value) {
  const d = phoneDigits(value);
  return d.length > 5 ? d.slice(0, 5) + ' ' + d.slice(5) : d;
}
export const fullPhone = (value) => '+91 ' + formatPhone(value);

// ── counters ────────────────────────────────────────────────────────────────────────────
export function counterText(length, max) { return `${length} / ${max}`; }
export const nearLimit = (length, max) => max > 0 && length >= Math.floor(max * 0.9);

// ── live checks ─────────────────────────────────────────────────────────────────────────
// field: {value, required, type, min, max, minLength, pattern, name, dataset:{check}}
export function liveMessage(field) {
  const value = String(field.value ?? '').trim();
  const check = field.dataset?.check || '';
  if (!value) return field.required ? 'This is required.' : '';
  if (field.type === 'email' && !/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(value)) return 'Enter an email like name@example.com.';
  if (field.type === 'tel' || check === 'phone') return phoneDigits(value).length === 10 && /^[6-9]/.test(phoneDigits(value)) ? '' : 'Enter a 10-digit mobile number.';
  if (check === 'age' || field.name === 'age') {
    // CI (3 Dec): use the field's own range (Stats: 21–75). "You must be 18 or older" was shown for 200.
    const n = Number(value), lo = field.min !== '' && field.min != null ? Number(field.min) : 18, hi = field.max !== '' && field.max != null ? Number(field.max) : 100;
    if (n >= lo && n <= hi) return '';
    return n < lo && lo === 18 ? 'You must be 18 or older.' : `Enter an age between ${lo} and ${hi}.`;
  }
  if (check === 'height' || field.name === 'height_cm') { const n = Number(value); return n >= 140 && n <= 210 ? '' : 'Enter a height between 140 and 210 cm.'; }
  if (check === 'name' && !/^[\p{L} .'-]{1,80}$/u.test(value)) return 'Use letters, spaces, dots, hyphens or apostrophes.';
  if (field.type === 'number') {
    const n = Number(value);
    if (Number.isNaN(n)) return 'Enter a number.';
    if (field.min !== '' && field.min != null && n < Number(field.min)) return `Enter ${field.min} or more.`;
    if (field.max !== '' && field.max != null && n > Number(field.max)) return `Enter ${field.max} or less.`;
  }
  if (field.minLength > 0 && value.length < field.minLength && field.type !== 'password') return `Use at least ${field.minLength} characters.`;
  if (field.pattern && !new RegExp('^(?:' + field.pattern + ')$').test(value)) return field.title || 'Check this value.';
  return '';
}

// ── keyboard keys and order ─────────────────────────────────────────────────────────────
export function keysFor(field) {
  const name = (field.name || field.id || '').toLowerCase();
  const out = {};
  if (field.type === 'tel' || /phone|mobile/.test(name)) Object.assign(out, {inputmode: 'tel', autocomplete: field.autocomplete || 'tel'});
  else if (/code|otp/.test(name)) Object.assign(out, {inputmode: 'numeric', autocomplete: 'one-time-code'});
  else if (field.type === 'number' || /age|height|weight|pin/.test(name)) out.inputmode = 'numeric';
  else if (field.type === 'email' || /email/.test(name)) Object.assign(out, {inputmode: 'email', autocapitalize: 'off'});
  else if (/name/.test(name)) Object.assign(out, {autocapitalize: 'words'});
  else if (field.tagName === 'TEXTAREA') Object.assign(out, {autocapitalize: 'sentences'});
  return out;
}
// The fields a form moves through with Next (visible, enabled, typeable), in DOM order.
export function typeable(form) {
  return [...form.querySelectorAll(TEXTUAL)].filter((el) => !el.disabled && !el.readOnly && el.type !== 'hidden' && el.offsetParent !== null);
}
export function enterAction(fields, field) {
  const i = fields.indexOf(field);
  if (field.tagName === 'TEXTAREA') return 'newline';
  return i >= 0 && i < fields.length - 1 ? 'next' : 'submit';
}

// ── required markers and errors ─────────────────────────────────────────────────────────
function labelFor(field) {
  return field.id ? field.ownerDocument.querySelector(`label[for="${CSS.escape(field.id)}"]`) || field.closest('label') : field.closest('label');
}
export function friendlyError(field) {
  const v = field.validity || {};
  if (v.valueMissing) return field.type === 'checkbox' ? 'Tick this to continue.' : 'This is required.';
  if (v.typeMismatch && field.type === 'email') return 'Enter an email like name@example.com.';
  if (v.tooShort) return `Use at least ${field.minLength} characters.`;
  if (v.tooLong) return `Use at most ${field.maxLength} characters.`;
  if (v.rangeUnderflow) return `Enter ${field.min} or more.`;
  if (v.rangeOverflow) return `Enter ${field.max} or less.`;
  if (v.patternMismatch) return field.title || 'Check this value.';
  return liveMessage(field) || 'Check this value.';
}
function setFieldError(field, message) {
  const id = (field.id || field.name || 'field') + '-live-error';
  const host = field.closest?.('[data-stepper]')?.parentElement || field.parentElement;
  let note = host?.querySelector(`[data-live-for="${CSS.escape(field.name || field.id || '')}"]`);
  if (!message) { note?.remove(); field.removeAttribute('aria-invalid'); return; }
  // CI (3 Dec): one error per field. When the form already shows this field's error (data-error-for, from Save),
  // a second live line is not added: it stacked two errors and, inserted on blur, pushed the buttons below down
  // mid-tap, so "Discard unsaved edits" missed its tap. A stepper keeps its row: the line goes after the stepper.
  const shown = field.name && field.form?.querySelector(`[data-error-for="${CSS.escape(field.name)}"]`);
  if (shown && !note) { field.setAttribute('aria-invalid', 'true'); return; }
  if (!note) {
    note = field.ownerDocument.createElement('p');
    note.className = 'field-error live-error'; note.id = id; note.dataset.liveFor = field.name || field.id || '';
    (field.closest?.('[data-stepper]') || field).insertAdjacentElement('afterend', note);
  }
  note.textContent = message;
  field.setAttribute('aria-invalid', 'true');
  const described = new Set((field.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean)); described.add(id);
  field.setAttribute('aria-describedby', [...described].join(' '));
}
function showSummary(form, invalid) {
  form.querySelector('.form-error-summary')?.remove();
  if (!invalid.length) return;
  const main = [...form.querySelectorAll('button[type=submit],button.primary,button:not([type])')].pop();
  const box = form.ownerDocument.createElement('div');
  box.className = 'form-error-summary'; box.setAttribute('role', 'alert');
  box.textContent = invalid.length === 1 ? 'Please fix 1 field above.' : `Please fix ${invalid.length} fields above.`;
  main ? main.insertAdjacentElement('beforebegin', box) : form.append(box);
}

// ── wiring ──────────────────────────────────────────────────────────────────────────────
function wireField(field) {
  if (field.dataset.formsWired) return;
  field.dataset.formsWired = '1';
  for (const [k, v] of Object.entries(keysFor(field))) if (!field.hasAttribute(k)) field.setAttribute(k, v);
  const form = field.form;
  // Next / Done
  if (form && field.tagName !== 'TEXTAREA') {
    field.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' || e.isComposing) return;
      const fields = typeable(form);
      if (enterAction(fields, field) === 'next') { e.preventDefault(); fields[fields.indexOf(field) + 1]?.focus(); }
    });
  }
  // Phone formatting while typing (the stored value is still validated by the server).
  if (field.type === 'tel' && !field.dataset.noFormat) {
    field.addEventListener('input', () => {
      const atEnd = field.selectionStart === field.value.length;
      const next = formatPhone(field.value);
      if (next !== field.value) { field.value = next; if (atEnd) field.setSelectionRange?.(next.length, next.length); }
    });
    if (field.value) field.value = formatPhone(field.value);
  }
  // Live checks: only after the member pauses or leaves the field, never on the first key.
  let timer = null, touched = false;
  const run = () => setFieldError(field, liveMessage(field));
  field.addEventListener('input', () => { clearTimeout(timer); if (touched || field.getAttribute('aria-invalid')) timer = setTimeout(run, LIVE_DELAY_MS); else timer = setTimeout(() => { touched = true; if (field.value) run(); }, LIVE_DELAY_MS * 2); });
  field.addEventListener('blur', () => { touched = true; if (field.value || field.getAttribute('aria-invalid')) run(); });
  // Counter
  const max = Number(field.getAttribute('maxlength') || 0);
  if (max >= 60 && field.type !== 'password' && field.type !== 'tel' && !field.dataset.noCounter) {
    const counter = field.ownerDocument.createElement('span');
    counter.className = 'field-counter'; counter.setAttribute('aria-live', 'polite');
    const paint = () => { counter.textContent = counterText(field.value.length, max); counter.classList.toggle('is-near', nearLimit(field.value.length, max)); };
    paint(); field.addEventListener('input', paint);
    field.insertAdjacentElement('afterend', counter);
  }
  // Clear button (never passwords or one-time codes)
  if (field.matches(CLEARABLE) && !/code|otp/i.test(field.name || '') && field.autocomplete !== 'one-time-code' && !field.dataset.noClear) {
    const wrap = field.ownerDocument.createElement('span'); wrap.className = 'field-clear-wrap';
    field.parentNode.insertBefore(wrap, field); wrap.append(field);
    const button = field.ownerDocument.createElement('button');
    button.type = 'button'; button.className = 'field-clear'; button.setAttribute('aria-label', 'Clear'); button.innerHTML = icon('close');
    const sync = () => { button.hidden = !field.value; };
    button.addEventListener('mousedown', (e) => e.preventDefault());           // keep the keyboard open
    button.addEventListener('click', () => { field.value = ''; field.dispatchEvent(new Event('input', {bubbles: true})); field.focus(); sync(); });
    field.addEventListener('input', sync); sync();
    wrap.append(button);
  }
  // Password strength (new passwords only), using the server's rules.
  if (field.type === 'password' && field.autocomplete === 'new-password' && field.name === 'password') {
    const meter = field.ownerDocument.createElement('div');
    meter.className = 'password-meter'; meter.setAttribute('aria-live', 'polite');
    const paint = () => {
      const score = strength(field.value), tips = passwordProblems(field.value);
      meter.dataset.score = String(score);
      meter.innerHTML = field.value ? `<span class="meter-bar"><span style="width:${score * 25}%"></span></span><span class="meter-label">${STRENGTH_LABELS[score]}</span>${tips.length ? `<span class="meter-tip">${tips[0]}</span>` : ''}` : '';
      meter.querySelector('.meter-bar span')?.style.setProperty('width', score * 25 + '%');
    };
    field.addEventListener('input', paint); paint();
    (field.closest('label') || field).insertAdjacentElement('afterend', meter);
  }
}

function wireForm(form) {
  if (form.dataset.formsWired) return;
  form.dataset.formsWired = '1';
  // Required markers: a small "Required" right after the label (never inside it, so the
  // field's accessible name stays exactly its label; assistive tech reads the attribute).
  form.querySelectorAll('[required]').forEach((field) => {
    const label = labelFor(field);
    if (!label || field.type === 'checkbox' || field.type === 'radio' || label.querySelector('.required, .required-mark')) return;
    const holder = label.contains(field) ? label : label;
    if (holder.nextElementSibling?.classList?.contains('required-mark')) return;
    const mark = form.ownerDocument.createElement('span'); mark.className = 'required-mark'; mark.textContent = 'Required'; mark.setAttribute('aria-hidden', 'true');
    holder.insertAdjacentElement('afterend', mark);
  });
  // Same error behaviour everywhere: inline under the field, a summary above the main button,
  // and focus on the first error. The browser's own bubbles are replaced; values are kept.
  form.addEventListener('invalid', (e) => {
    e.preventDefault();
    setFieldError(e.target, friendlyError(e.target));
    clearTimeout(form._summaryTimer);
    form._summaryTimer = setTimeout(() => {
      // ci-73: read validity WITHOUT checkValidity(). checkValidity() fires a new "invalid" event on
      // every invalid field, which re-ran this handler forever while any field stayed invalid: an
      // endless focus + scroll back to the first error that also blocked tapping Save.
      const invalid = [...form.elements].filter((el) => el.willValidate && !el.validity.valid);
      if (invalid.length) invalidHook?.();            // dec3 phone fixes: one short error haptic per failed submit
      showSummary(form, invalid);
      invalid[0]?.focus(); invalid[0]?.scrollIntoView?.({block: 'center'});
    });
  }, true);
  // ci-73: validity.valid, not checkValidity(): no event fires (and no handler re-runs) while typing.
  form.addEventListener('input', (e) => { if (e.target.getAttribute?.('aria-invalid') && e.target.validity?.valid) { setFieldError(e.target, ''); if (![...form.elements].some((el) => el.getAttribute?.('aria-invalid'))) form.querySelector('.form-error-summary')?.remove(); } });
}

// forms D15: images load lazily below the fold, decode off the main thread, keep their space
// (CSS aspect ratios per image class) and show the brand clay placeholder until they arrive.
// Avatar and portrait images are data URLs or private expiring links, so the browser's memory
// cache is the only cache (nothing is written to the device).
export function prepareImage(img) {
  img.dataset.imgWired = '1';
  if (!img.hasAttribute('loading')) img.loading = 'lazy';
  img.decoding = 'async';
  if (img.complete && img.naturalWidth) return 'loaded';
  img.classList.add('img-loading');
  const done = () => img.classList.remove('img-loading');
  img.addEventListener('load', done, {once: true});
  img.addEventListener('error', done, {once: true});
  return 'loading';
}

// dec3 phone fixes: the app shell sets this to the error haptic (forms.js itself stays free of Capacitor).
let invalidHook = null;
export function onInvalid(fn) { invalidHook = typeof fn === 'function' ? fn : null; }

export function enhance(root) {
  if (!root?.querySelectorAll) return;
  root.querySelectorAll('form').forEach(wireForm);
  root.querySelectorAll(TEXTUAL).forEach(wireField);
  // Images: lazy below the fold, async decode, space reserved by the width/height attributes.
  root.querySelectorAll('img:not([data-img-wired])').forEach(prepareImage);
}

// Auto-focus: the first empty required field of the screen's first form. Not on the first
// app open (the keyboard must not cover the welcome) and not when a dialog is open.
export function firstEmptyRequired(root) {
  const form = root?.querySelector?.('form[data-autofocus], main form');
  if (!form) return null;
  return [...form.querySelectorAll('input[required],textarea[required],select[required]')]
    .find((el) => !el.disabled && el.type !== 'hidden' && el.type !== 'checkbox' && !String(el.value || '').trim() && el.offsetParent !== null) || null;
}
export function autofocus(root, {firstOpen = false, dialogOpen = false} = {}) {
  if (firstOpen || dialogOpen) return null;
  const field = firstEmptyRequired(root);
  if (field && root.ownerDocument?.activeElement !== field) field.focus({preventScroll: false});
  return field;
}

// After a button action: bring its result into view and give it focus when it is an error.
export function revealResult(root) {
  const alert = root?.querySelector?.('main [role="alert"]:not(:empty), main .notice.is-error, main .field-error:not(:empty)');
  if (alert) { if (!alert.hasAttribute('tabindex')) alert.setAttribute('tabindex', '-1'); alert.scrollIntoView?.({block: 'center'}); alert.focus?.({preventScroll: true}); return alert; }
  const result = root?.querySelector?.('main [data-result], main .success-card');   // never every status line
  if (result) { result.scrollIntoView?.({block: 'nearest'}); return result; }
  return null;
}
