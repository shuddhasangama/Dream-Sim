// Stats field metadata + the "yours to change" editor, shared by Dashboard's
// inline editor and REACH's inline editor (round3-fixes-spec.md §2/§3) —
// there is no standalone Stats screen any more, so this is the one place
// the field list/labels/multi-select/warning handling live, rather than
// two copies drifting apart. Options and numeric ranges come from
// GET /api/v1/profile/stats's own options/ranges — never hardcoded here.
// LABELS, UNITS and which fields are multi-select aren't in that JSON shape
// (onboarding.STAT_LABELS/STAT_UNITS/MULTI_VALUE_STATS are web-route-only
// additions) — mirrored here the same way nav.js mirrors disclosure.py's
// labels: presentational text keyed by a small, fixed set of field keys
// stats_edit.py already defines, never business logic of its own.

import { ftInInputs, readHeight, cmToFtIn, rangeText } from './heightUnits.js';
import { optionLabel } from './choiceLabels.js';   // next-fixes item 8: Everything reads Non-vegetarian
import { chipGroup, stepper, sectionCard, progressBar, errorHtml, bindFormKit, refreshCounts, CHIPS_UP_TO } from './ui/limitChoice.js';   // dec3 phone fixes D
import { statsCompletion } from './screens/home.js';   // dec3 phone fixes D: the overall bar = Home's Stats ring count
import { formValues } from './ui/form.js';   // 4 Dec: a missing form is empty, never a crash

export const STAT_LABELS = {
  employment_category:'Profession',
  share_verification_summary:'Share Court, FIR and employment statuses and check dates with matches (no documents or case details)',
  age: 'Age', height_cm: 'Height', weight_kg: 'Weight', waist_in: 'Waist',
  education: 'Education', nationality: 'Nationality', profession: 'Profession',
  diet: 'Dietary preference', smoking: 'Smoking', drinking: 'Drinking',
  fitness_routine: 'Fitness routine', marital_history: 'Marital history',
  ethnicity: 'Ethnicity', religion: 'Religion', languages: 'Languages you speak',
  cuisine: 'Cuisine you enjoy', income_band: 'Salary band', budget: 'Food budget per person',
  // round4-fixes-spec.md §5: children a person ALREADY has — not the Kids
  // pillar (which is about wanting them).
  has_children: 'Already has children', children_count: 'Number of children',
};
const STAT_UNITS = { age: 'years', height_cm: 'cm', weight_kg: 'kg', waist_in: 'in', children_count: 'children' };
export const MULTI_STATS = ['languages', 'cuisine', 'budget', 'ethnicity', 'religion'];
const MULTI_CAPS = { ethnicity: 2, religion: 2 };

export function label(key) { return STAT_LABELS[key] || key.replace(/_/g, ' '); }

// dec3 phone fixes D (owner, 3 Dec): the answer rules every Stats form shares.
//   one choice from ≤ 5 options -> chips (tap again to clear); a longer list -> a select;
//   several choices -> chips (a filter box over long lists); numbers -> − / + stepper with the unit.
// Food budget per person is ONE choice (still sent as a one-item list, the shape the server stores).
// Religion and ethnicity: one or two. "Never married" answers "Already have children?" with No.
export const SINGLE_LISTS = ['budget'];
export const NEVER_MARRIED = 'Never married';
export const STAT_SECTIONS = [
  {id: 'about', title: 'About you', helper: 'Work, family and beliefs, in your own words.', keys: ['employment_category', 'marital_history', 'has_children', 'children_count', 'religion', 'ethnicity']},
  {id: 'lifestyle', title: 'Lifestyle', helper: 'Body and habits. Numbers can be typed or set with − and +.', keys: ['height_cm', 'weight_kg', 'waist_in', 'diet', 'smoking', 'drinking', 'fitness_routine']},
  {id: 'food', title: 'Languages and food', helper: 'Used to pick a venue and a language you share.', keys: ['languages', 'cuisine', 'budget']},
  {id: 'privacy', title: 'Sharing', helper: 'What a match may see about your checks.', keys: ['share_verification_summary']},
];
const HELP = {
  budget: 'Choose one: what you usually spend on one meal out.',
  religion: 'Choose one or two.', ethnicity: 'Choose one or two. Never used as a filter.',
  has_children: 'Children you already have (your Vision covers wanting them).',
  languages: 'Choose every language you speak comfortably.',
};
export const neverMarriedNote = 'Not asked: with "Never married", children is answered No. Change your marital history to answer it.';
const chosenOf = (value) => (Array.isArray(value) ? value : (value === null || value === undefined || value === '' ? [] : [value]));

// One Stats question as HTML (shared by Home's editor and sign-up). `name` is the input name.
export function statQuestion({key, name = key, value, options, range, safe, error = '', id = '', hidden = false, disabled = false, wrapAttrs = '', labelText = label(key), extra = ''}) {
  const err = error || '';
  if (options && (MULTI_STATS.includes(key) || SINGLE_LISTS.includes(key))) {
    const single = SINGLE_LISTS.includes(key);
    return chipGroup({name, legend: safe(labelText), items: options.map((o) => ({value: o, label: optionLabel(key, o)})), chosen: chosenOf(value).slice(0, single ? 1 : undefined),
      type: single ? 'radio' : 'checkbox', max: MULTI_CAPS[key] || 0, safe, id: id || `q-${name}`, helper: HELP[key] || '', error: err, errorFor: key,
      attrs: `${wrapAttrs}${hidden ? ' hidden' : ''}${disabled ? ' disabled' : ''}`});
  }
  if (options && options.length <= CHIPS_UP_TO) {
    return chipGroup({name, legend: safe(labelText), items: options.map((o) => ({value: o, label: optionLabel(key, o)})), chosen: chosenOf(value).map(String), type: 'radio', safe,
      id: id || `q-${name}`, helper: HELP[key] || '', error: err, errorFor: key, attrs: `${wrapAttrs}${hidden ? ' hidden' : ''}${disabled ? ' disabled' : ''}`});
  }
  if (options) {
    const fid = id || `q-${name}`;
    return `<label class="field-cell" data-question ${wrapAttrs} ${hidden ? 'hidden' : ''}>
      <span class="field-label q-label">${safe(labelText)}</span>
      <select name="${safe(name)}" id="${safe(fid)}" ${disabled ? 'disabled' : ''}${err ? ' aria-invalid="true"' : ''} aria-describedby="${safe(fid)}-err"><option value="">Not set</option>${options.map((o) => `<option value="${safe(o)}" ${String(value) === o ? 'selected' : ''}>${safe(optionLabel(key, o))}</option>`).join('')}</select>
      <span class="q-error" id="${safe(fid)}-err" aria-live="polite"${err ? ` data-error-for="${safe(key)}" role="alert"` : ''}>${errorHtml(err, safe)}</span>
    </label>`;
  }
  if (!range && !STAT_UNITS[key]) {   // free text (no list, no range)
    const fid = id || `q-${name}`;
    return `<label class="field-cell" data-question ${wrapAttrs} ${hidden ? 'hidden' : ''}><span class="field-label q-label">${safe(labelText)}</span><input name="${safe(name)}" id="${safe(fid)}" maxlength="200" value="${safe(value ?? '')}" placeholder="Optional" ${disabled ? 'disabled' : ''} aria-describedby="${safe(fid)}-err"><span class="q-error" id="${safe(fid)}-err" aria-live="polite"${err ? ` data-error-for="${safe(key)}" role="alert"` : ''}>${errorHtml(err, safe)}</span></label>`;
  }
  const hint = range ? (key === 'height_cm' ? safe(rangeText(range[0], range[1])) : `${range[0]}–${range[1]} ${safe(STAT_UNITS[key] || '')}`.trim()) : '';
  return stepper({name, label: labelText, value, min: range?.[0] ?? '', max: range?.[1] ?? '', unit: STAT_UNITS[key] || '', safe, id: id || `q-${name}`, error: err,
    attrs: `${disabled ? 'disabled' : ''}${err ? ' aria-invalid="true"' : ''}`, helper: hint, extra,
    wrapAttrs: `${wrapAttrs}${hidden ? ' hidden' : ''}`, errorFor: key});
}

// The "yours to change" editor alone — reused by both entry points, which
// only ever need the open fields, never the held/verified section.
// round3-fixes-spec.md §3: a field can now be editable AND carry a
// `warning` (a previously-verified field — editing it re-opens
// verification) — shown right under the input, before the person saves.
// dec3 phone fixes D: grouped section cards ("3 of 5 answered" each), the overall bar (the same count as
// Home's Stats ring), chips / steppers, the error under each field and a sticky Save bar.
export function editableFieldsForm(data, safe, formId, review=null) {
  const { rows = [], options = {}, ranges = {} } = data;
  const open = rows.filter((r) => r.editable && !['profession','share_verification_summary'].includes(r.key));
  // round4-fixes-spec.md §4: the BGV-verified fields (the server's own
  // `group`, not a list kept here) sit together under one "Verified"
  // treatment, apart from self-declared ones, and share ONE short
  // re-verification line instead of a warning under each field.
  const verified = open.filter((r) => r.group === 'verified' && !MULTI_STATS.includes(r.key));
  const declared = open.filter((r) => !verified.includes(r));
  if (!open.length && !review) return '<div class="hint">Nothing is editable right now. These open again after the date.</div>';
  const value = (key) => rows.find((x) => x.key === key)?.value;
  const neverMarried = value('marital_history') === NEVER_MARRIED && !data._fieldErrors?.has_children;
  // bug-children: "Number of children" only after "Yes". Hidden AND disabled otherwise, so
  // it is never submitted; a field with an error is never hidden.
  const childrenHidden = (neverMarried || value('has_children') !== 'Yes') && !data._fieldErrors?.children_count;
  const question = (r) => {
    const kids = r.key === 'children_count', has = r.key === 'has_children';
    const html = statQuestion({key: r.key, value: r.value, options: options[r.key], range: ranges[r.key], safe, error: data._fieldErrors?.[r.key],
      id: `${formId}-${r.key}`, hidden: (kids && childrenHidden) || (has && neverMarried), disabled: (kids && childrenHidden) || (has && neverMarried),
      wrapAttrs: kids ? 'data-children-count' : has ? 'data-has-children' : '', extra: r.key === 'height_cm' ? ftInInputs(r.value, safe) : ''});
    return has ? `${html}<p class="q-note" data-never-married-note ${neverMarried ? '' : 'hidden'}>${safe(neverMarriedNote)}</p>` : html;
  };
  const answered = (list) => list.filter((r) => !((r.key === 'children_count' && childrenHidden) || (r.key === 'has_children' && neverMarried)))
    .reduce((acc, r) => [acc[0] + (chosenOf(r.value).length ? 1 : 0), acc[1] + 1], [0, 0]);
  const card = (id, title, helper, list, attrs = '') => {
    if (!list.length) return '';
    const [n, total] = answered(list);
    return sectionCard({id: `${formId}-${id}`, title: safe(title), helper, tag:'details', open:true, body: list.map(question).join(''), answered: n, total, safe, attrs});
  };
  const reverifyNote = verified.map((r) => r.warning).find(Boolean);
  if (review) {
    const {groups, labels, health, values} = review;
    const field = key => {
      const row = open.find(r => r.key === key);
      if (row) return `<div data-group="${verified.includes(row)?'verified':'declared'}">${question(row)}</div>`;
      const v = value(key) ?? values[key];
      const answer = Array.isArray(v) ? v.join(', ') : v;
      return `<div class="p-fact-tile"><div class="p-fact-key">${safe(labels[key]||label(key))}</div><div class="p-fact-value">${safe(String(answer??'')||'Not provided')}</div></div>`;
    };
    const group = (id, title, keys, extra='') => {
      const list = open.filter(r=>keys.includes(r.key));
      const [n,total] = answered(list);
      const warning = list.some(r=>verified.includes(r)) ? 'Verified details' : '';
      return sectionCard({id:`${formId}-${id}`, title:safe(title), tag:'details',
        helper:warning?safe(warning):'', safe, answered:total?n:null,total:total||null,
        open:keys.some(key=>data._fieldErrors?.[key]) || (id==='lifestyle' && !!data._health),
        body:keys.map(field).join('')+extra});
    };
    return `<form id="${formId}" class="stats-form signup-stats-modern" data-multi-open novalidate>
      ${reverifyNote?`<p class="hint">${safe(reverifyNote)}</p>`:''}
      ${group('basics','Basics',['age','gender','city'])}
      ${group('date','Date preferences',groups.date)}
      ${group('work','Work & education',groups.work)}
      ${group('background','Background & family',groups.background.flatMap(k=>k==='has_children'?[k,'children_count']:[k]))}
      ${group('lifestyle','Lifestyle',groups.lifestyle,health)}
      <div class="form-savebar" data-savebar>${formStatus(data,safe)}
        <button class="btn-save primary" type="submit">Save changes</button>
      </div></form>`;
  }
  const placed = new Set(STAT_SECTIONS.flatMap((s) => s.keys));
  const done = statsCompletion(data);   // the same count Home's Stats ring shows
  return `<form id="${formId}" class="stats-form" data-multi-open novalidate>

    ${verified.length ? `<div class="stats-group is-verified" data-group="verified">${card('verified', 'Verified', `${reverifyNote ? `<span class="verified-mark"><i class="icon-slot" data-icon="verified" aria-hidden="true"></i></span> ${safe(reverifyNote)}` : 'Checked during verification.'}`, verified)}</div>` : ''}
    ${declared.length ? `<div class="stats-group" data-group="declared">
      ${STAT_SECTIONS.map((s) => card(s.id, s.title, s.helper, declared.filter((r) => s.keys.includes(r.key)).sort((a, b) => s.keys.indexOf(a.key) - s.keys.indexOf(b.key)))).join('')}
      ${card('more', 'More about you', 'Anything else you can change.', declared.filter((r) => !placed.has(r.key)))}
    </div>` : ''}
    <div class="form-savebar" data-savebar>
      ${formStatus(data, safe)}
      <button class="btn-save primary" type="submit">Save changes</button>
    </div>
  </form>`;
}

// bug-reach: the outcome of a save sits right above the Save button (not higher up the
// screen): what to correct, a server refusal, or "Saved." once the server confirmed it.
export function formStatus(data, safe) {
  if (data._fieldErrors) return `<p role="alert" class="warn form-status" data-form-status>Please correct ${Object.keys(data._fieldErrors).map((k) => safe(label(k))).join(', ')}: see the message next to each field.</p>`;
  if (data._error) return `<p role="alert" class="warn form-status" data-form-status>${safe(data._error)}</p>`;
  if (data._saved) return '<p role="status" class="save-note form-status is-saved" data-form-status>Saved.</p>';   // dec3 D: a tick shows before it (forms.css)
  // vis-reached: the area is reserved even when empty, so Save does not jump when a message appears.
  return '<p class="form-status form-status-empty" data-form-status aria-live="polite"></p>';
}

// Wires one rendered stats form: the "Number of children" switch follows "Already has
// children" live, and after a failed save the first error is scrolled to and focused.
// dec3 phone fixes D: also the form kit (filters, steppers, tap-to-clear chips, live counts), and
// "Never married" hides "Already have children?" (answered No by the server) with a short note.
export function bindStatsForm(form) {
  if (!form) return;
  bindFormKit(form);
  const children = form.querySelector('[data-children-count]');
  const hasWrap = form.querySelector('[data-has-children]');
  const note = form.querySelector('[data-never-married-note]');
  const pick = (name) => { const els = [...form.querySelectorAll(`[name="${name}"]`)]; const el = els.find((e) => (e.type === 'radio' ? e.checked : true)); return el && el.type !== 'radio' ? el.value : el?.value ?? ''; };
  const toggle = (wrap, on, clear) => {
    if (!wrap) return;
    wrap.hidden = !on;
    if (wrap.tagName === 'FIELDSET') wrap.disabled = !on;
    wrap.querySelectorAll('input,select').forEach((input) => { input.disabled = !on; if (!on && clear) { if (input.type === 'radio' || input.type === 'checkbox') input.checked = false; else input.value = ''; } });
    wrap.querySelectorAll('[data-stepper] input').forEach((input) => input.dispatchEvent(new Event('input')));   // − / + keys follow (not bubbling: no "edited" mark)
  };
  const sync = (clearCount) => {
    const never = pick('marital_history') === NEVER_MARRIED;
    if (hasWrap) { toggle(hasWrap, !never, false); if (note) note.hidden = !never; }
    toggle(children, !never && pick('has_children') === 'Yes', clearCount);
    refreshCounts(form);
  };
  form.addEventListener('change', (e) => { if (['has_children', 'marital_history'].includes(e.target?.name)) sync(true); });
  if (hasWrap) sync(false);
  const firstField = form.querySelector('[data-error-for]');
  const target = firstField ? firstField.closest('label,.multi-field,fieldset') : form.querySelector('[data-form-status][role="alert"]');
  if (target) {
    target.scrollIntoView?.({block: 'center'});
    const control = firstField ? target.querySelector('input:not([type=hidden]):not([type=search]),select') : form.querySelector('.btn-save');
    control?.focus?.({preventScroll: true});
  }
}

// FormData → {field: value|values[]} for editableFieldsForm's own inputs.
function isRendered(form, key) {
  if (form?.elements?.namedItem) return form.elements.namedItem(key) != null;   // real <form>
  if (Array.isArray(form?.names)) return form.names.includes(key);              // test stand-in
  return true;                                                                   // unknown shape: old behaviour
}

function readForm(form) {
  const fields = {};
  for (const [key, value] of formValues(form).entries()) {
    if (MULTI_STATS.includes(key)) { (fields[key] ??= []).push(value); }
    else fields[key] = value;
  }
  return fields;
}

// round4-fixes-spec.md §1: send ONLY what the person changed, correctly
// typed. The old code PATCHed every input — untouched Age included — and
// FormData hands numbers back as strings ("38"), which the API's strict
// whole-number check refuses. That blocked every save, whatever was edited.
// Returns {fields, errors}: `fields` holds only changed values (numeric
// stats as real integers, multi-selects as arrays, cleared → null), and
// `errors` maps a field key to an inline message when an edited value
// can't be sent as-is. Untouched fields are never validated at all.
export function changedFields(form, statsData) {
  const submitted = readForm(form);
  const { rows = [], ranges = {} } = statsData;
  const fields = {}, errors = {};
  for (const r of rows.filter((x) => x.editable)) {
    const multi = MULTI_STATS.includes(r.key);
    // Input not rendered on this form: never sent. A multi-select with no box
    // ticked submits nothing, so it is only treated as "cleared" when its boxes
    // ARE on this form — otherwise saving any stat silently erased a multi-select
    // that lives on another form (ethnicity moved to Background & health).
    if (!(r.key in submitted) && (!multi || !isRendered(form, r.key))) continue;
    let value = multi ? (submitted[r.key] || []) : submitted[r.key];
    if (r.key === 'height_cm') {
      // Client answer 6: cm or feet/inches, stored in cm, same range in both units. When cm
      // still shows the saved value but feet/inches were changed, feet/inches win.
      const original = 'orig' in r ? r.orig : r.value;
      let cm = submitted.height_cm, ft = submitted.height_ft, inch = submitted.height_in;
      if (original != null && String(cm ?? '').trim() === String(original) && (ft || inch)) {
        const [of, oi] = cmToFtIn(original);
        if (Number(ft || 0) !== of || Number(inch || 0) !== oi) cm = '';
      }
      const height = readHeight({cm, ft, inch}, ...(ranges.height_cm || []));
      if (height.error) { errors[r.key] = height.error; continue; }
      if (fieldsEqual(height.cm, original)) continue;
      fields[r.key] = height.cm;
      continue;
    }
    if (multi) { if (!value.length) value = null; }
    else if (typeof value === 'string') value = value.trim() === '' ? null : value.trim();
    if (value !== null && !multi && ranges[r.key]) {
      const n = Number(value);
      const [lo, hi] = ranges[r.key];
      if (!Number.isFinite(n) || !Number.isInteger(n)) { errors[r.key] = `${label(r.key)} must be a whole number.`; continue; }
      if (n < lo || n > hi) { errors[r.key] = `${label(r.key)} must be between ${lo} and ${hi}.`; continue; }
      value = n;
    }
    if (multi && MULTI_CAPS[r.key] && value && value.length > MULTI_CAPS[r.key]) {
      errors[r.key] = `${label(r.key)}: pick at most ${MULTI_CAPS[r.key]}.`; continue;
    }
    // Compare with what the SERVER last confirmed (`orig`, kept by
    // withSubmittedValues), not with a value we re-rendered after a failed
    // save — otherwise a rejected entry looks "unchanged" on the retry and
    // is silently never sent.
    if (fieldsEqual(value, 'orig' in r ? r.orig : r.value)) continue;   // untouched
    fields[r.key] = value;
  }
  return { fields, errors: Object.keys(errors).length ? errors : null, entered: submitted };
}

// A server refusal names its field(s) in prose ("age has to be between…");
// attach each part to the matching field so it shows next to that input.
// Anything that matches no field stays a general message.
export function fieldErrorsFromServer(message, statsData) {
  const keys = (statsData.rows || []).filter((r) => r.editable).map((r) => r.key);
  const byField = {}, rest = [];
  for (const part of String(message || '').split('; ')) {
    const low = part.toLowerCase();
    const key = keys.find((k) => low.includes(k) || low.includes(k.replace(/_/g, ' ')) || low.includes(label(k).toLowerCase()));
    if (key) byField[key] = part; else rest.push(part);
  }
  return { byField: Object.keys(byField).length ? byField : null, general: rest.join('; ') || null };
}

// Overlay just-submitted field values onto a stats payload's rows, so a
// failed save can re-render with what the person actually picked instead
// of reverting to the last-confirmed server values (the same "preserve
// the user's selections on failure" requirement chemistry.js's PUT/GET
// pair already applies).
export function withSubmittedValues(statsData, fields) {
  return { ...statsData, rows: (statsData.rows || []).map((r) => (r.key in fields ? { ...r, orig: 'orig' in r ? r.orig : r.value, value: fields[r.key] } : r)) };
}

// Shallow, order-independent value equality — good enough for stats
// values, which are strings, numbers or flat arrays of strings.
export function fieldsEqual(a, b) {
  const blank = (v) => v == null || v === '';
  const av = Array.isArray(a) ? a : (blank(a) ? [] : [a]);
  const bv = Array.isArray(b) ? b : (blank(b) ? [] : [b]);
  if (av.length !== bv.length) return false;
  const as = [...av].map(String).sort(), bs = [...bv].map(String).sort();
  return as.every((v, i) => v === bs[i]);
}
