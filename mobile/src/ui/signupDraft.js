// bug-setup (Dec): a local copy of the answers a member has typed but not saved yet, per sign-up
// step, so Back, closing the app, a crash or a network drop never lose them. The server copy stays
// the truth: a draft is only offered back on top of it, and is removed the moment the step saves.
//
// Device-only (localStorage), keyed by member and step, kept for 7 days, removed at sign-out and
// account deletion (clearAll). Health answers, free-text notes, passwords and hidden fields are
// never stored.
const PREFIX = 'dhashu.signupDraft.';
const MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000;
const PRIVATE = /^(health|s__health|password)|notes?$|_note$/;

const storage = () => { try { return globalThis.localStorage || null; } catch { return null; } };
const keyFor = (member, step) => `${PREFIX}${member || 'member'}.${step}`;

// {name: value} for single fields; {name: [checked values]} for checkbox groups.
export function capture(form) {
  const out = {};
  for (const el of form?.elements || []) {
    if (!el.name || PRIVATE.test(el.name) || ['password', 'hidden', 'file', 'submit', 'button'].includes(el.type) || el.disabled) continue;
    if (el.type === 'checkbox') { (out[el.name] ||= []); if (el.checked) out[el.name].push(el.value); }
    else if (el.type === 'radio') { if (el.checked) out[el.name] = el.value; else if (!(el.name in out)) out[el.name] = null; }
    else out[el.name] = el.value;
  }
  return out;
}

export function apply(form, values) {
  let changed = 0;
  for (const el of form?.elements || []) {
    if (!el.name || !(el.name in values) || el.readOnly || el.disabled) continue;
    // Drafts from the previous signup used a radio button for budget.
    let want = values[el.name];
    if (el.name === 's__budget' && typeof want === 'string') want = [want];
    if (el.name === 's__employment_category' && want === 'Freelancer') want = 'Self-employed';
    if (el.type === 'checkbox') { const on = Array.isArray(want) && want.includes(el.value); if (el.checked !== on) { el.checked = on; changed++; } }
    else if (el.type === 'radio') { const on = want === el.value; if (el.checked !== on) { el.checked = on; changed++; } }
    else if (want != null && el.value !== want) { el.value = want; changed++; }
  }
  return changed;
}

export function save(member, step, values) {
  try { storage()?.setItem(keyFor(member, step), JSON.stringify({at: Date.now(), values})); } catch { /* full or blocked: the in-memory copy still holds */ }
}

export function load(member, step, now = Date.now()) {
  try {
    const raw = storage()?.getItem(keyFor(member, step));
    if (!raw) return null;
    const {at, values} = JSON.parse(raw);
    if (!values || typeof values !== 'object' || now - at > MAX_AGE_MS) { clear(member, step); return null; }
    return values;
  } catch { return null; }
}

export function clear(member, step) {
  try { storage()?.removeItem(keyFor(member, step)); } catch { /* blocked */ }
}

export function clearAll() {
  const s = storage();
  if (!s) return;
  try { for (const k of Object.keys(s)) if (k.startsWith(PREFIX)) s.removeItem(k); } catch { /* blocked */ }
}
