// quick-fixes item 12 (owner, 2 Dec phone test): verification-code boxes.
// Root cause of the drift: the old `.otp-field` was ONE input that painted 6 fake boxes with a
// repeating-linear-gradient at 16.66 % steps and spaced the digits with `letter-spacing: .6em`. An em
// spacing never matches a percentage background: screen width, Android font scale, padding and the
// trailing letter-spacing all moved the digits out of their boxes.
// Now: real cells (a flex row, equal gaps), each showing one digit, over ONE real input that stays
// focusable and visually transparent (not display:none), so SMS autofill (autocomplete=one-time-code),
// paste of the whole code and every existing listener keep working.
export const DEFAULT_LENGTH = 6;

// Digits only, at most `length` of them ("123 456", "12-34-56", "abc123456" -> "123456").
export function sanitize(value, length = DEFAULT_LENGTH) {
  return String(value ?? '').replace(/\D/g, '').slice(0, length);
}

// What each cell shows. The active cell is the next one to fill (the last one when complete).
export function cellStates(value, length = DEFAULT_LENGTH, focused = false) {
  const digits = sanitize(value, length);
  const active = Math.min(digits.length, length - 1);
  return Array.from({length}, (_, i) => ({digit: digits[i] || '', filled: i < digits.length, active: focused && i === active}));
}

export function isComplete(value, length = DEFAULT_LENGTH) {
  return sanitize(value, length).length === length;
}

const esc = (v) => String(v ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

// The markup. Keep the label outside (a <label for=id>) so screen readers and getByLabel find the input.
// autofill=false: manual entry only (no SMS autofill), used after the app closed on this phone's code field.
export function render({id, name = 'code', length = DEFAULT_LENGTH, describedBy = '', error = false, disabled = false, enterkeyhint = 'go', extraAttrs = '', autofill = true} = {}) {
  const cells = Array.from({length}, (_, i) => `<span class="otp-cell" data-otp-cell="${i}"></span>`).join('');
  return `<div class="otp${error ? ' is-error' : ''}" data-otp data-otp-length="${length}">`
    + `<input id="${esc(id)}" name="${esc(name)}" class="otp-input" type="text" inputmode="numeric" autocomplete="${autofill ? 'one-time-code' : 'off'}" pattern="[0-9]*"`
    + ` maxlength="${length}" minlength="${length}" enterkeyhint="${esc(enterkeyhint)}" required spellcheck="false" autocapitalize="off" autocorrect="off"`
    + `${describedBy ? ` aria-describedby="${esc(describedBy)}"` : ''}${error ? ' aria-invalid="true"' : ''}${disabled ? ' disabled' : ''} ${extraAttrs}>`
    + `<div class="otp-cells" aria-hidden="true">${cells}</div></div>`;
}

// Paint the cells from the input's value (also keeps only digits in the input).
export function paint(wrapper) {
  const input = wrapper?.querySelector('.otp-input');
  if (!input) return;
  const length = Number(wrapper.dataset.otpLength) || DEFAULT_LENGTH;
  const clean = sanitize(input.value, length);
  if (clean !== input.value) input.value = clean;
  const focused = typeof document !== 'undefined' && document.activeElement === input;
  const states = cellStates(clean, length, focused);
  wrapper.querySelectorAll('.otp-cell').forEach((cell, i) => {
    const s = states[i];
    cell.textContent = s.digit;
    cell.classList.toggle('is-filled', s.filled);
    cell.classList.toggle('is-active', s.active);
  });
  wrapper.classList.toggle('is-complete', clean.length === length);
  wrapper.classList.toggle('is-focused', focused);
}

// Wire every code field under root. Safe to call after every render (a field is bound once).
export function bind(root) {
  root?.querySelectorAll?.('[data-otp]').forEach((wrapper) => {
    if (wrapper.dataset.otpBound) { paint(wrapper); return; }
    wrapper.dataset.otpBound = '1';
    const input = wrapper.querySelector('.otp-input');
    const caretToEnd = () => { try { input.setSelectionRange(input.value.length, input.value.length); } catch { /* not focusable yet */ } };
    // Typing, Backspace, paste and SMS autofill all arrive as "input": keep digits only, repaint.
    // Listen in the capture phase so screens' own input listeners see the cleaned value.
    input.addEventListener('input', () => { wrapper.classList.remove('is-error'); input.removeAttribute('aria-invalid'); paint(wrapper); caretToEnd(); }, true);
    input.addEventListener('focus', () => { paint(wrapper); caretToEnd(); });
    input.addEventListener('blur', () => paint(wrapper));
    input.addEventListener('click', caretToEnd);
    input.addEventListener('keyup', caretToEnd);
    wrapper.addEventListener('pointerdown', (e) => { if (e.target !== input && !input.disabled) { e.preventDefault(); input.focus(); caretToEnd(); } });
    paint(wrapper);
  });
}

// Show the error state (coral cells + a short shake that reduced motion skips). The message itself is
// the screen's own role="alert" line; point aria-describedby at it.
export function setError(wrapper, on = true) {
  if (!wrapper) return;
  const input = wrapper.querySelector('.otp-input');
  wrapper.classList.toggle('is-error', !!on);
  if (input) { if (on) input.setAttribute('aria-invalid', 'true'); else input.removeAttribute('aria-invalid'); }
}
