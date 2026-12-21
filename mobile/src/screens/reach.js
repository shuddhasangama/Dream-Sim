// REACH — design_handoff_app_ui_pulse/README.md ("Pulse", option 1a):
// the same GET /api/v1/reach shape and the same set of mutations
// (ignore/set-range/show-all) reach.js has always used, now presented as
// a hero ring plus tap-to-loosen filter chips instead of one accordion
// row per filter. Every rule from the older row-based screen still
// applies structurally, not just by care:
//   - nationality/religion never appear as a "widen this" suggestion —
//     `deltas` (the auto-suggested widen list) is never rendered at all;
//     they only ever show up in `filters`, the person's own deliberate
//     choice.
//   - every mutation (widen/set-range/ignore/show-all) returns the FULL
//     fresh state already (the server's own _reach_state()), so a
//     successful call patches ctx directly instead of a second round-trip.
//   - a chip TAP toggles Any/Set — the exact behaviour the old Any-switch
//     checkbox had (matching.set_ignored() keeps the saved value either
//     way, "Nothing was deleted"). A chip's small "…" (sliders and the
//     Kids-style paired choice only — the two kinds that ever had a real
//     picker) opens a bottom sheet with that SAME picker markup, just
//     moved off the main screen per the spec's own instruction.
import {areaChoices} from '../ui/areas.js';
import {bindFilters,bindLimits} from '../ui/limitChoice.js';
import { skeleton } from '../ui/skeleton.js';
import { editableFieldsForm, changedFields, fieldErrorsFromServer, fieldsEqual, withSubmittedValues, bindStatsForm } from '../statsFields.js';
import { QUICK_PICKS, fmt, readout, chipValue, valueText, quickRange, nextStop, impactLine, debounce, previewCache, bindRangeSlider, toPct, scaleFor } from '../ui/rangeSlider.js';
import { createHaptics } from '../ui/haptics.js';

// Position of a value along a min..max track, as a percentage clamped to
// the track (round4-fixes-spec.md §3: 38 on the 21–80 age track is 28.8%).
export function trackPct(min, max, value) {
  const span = max - min;
  if (!(span > 0)) return 0;
  return Math.min(100, Math.max(0, ((value - min) / span) * 100));
}

// round3-fixes-spec.md §4.2: two answers to one question are one merged
// control (matching.py's _OPPOSITES/`opposite` field) — a chip per
// filter, not per row of the API's own list. Sliders are their own group;
// `sensitive` (nationality/religion) chips carry no visible "yours" tag in
// Pulse's clean chip design, only an aria-label, matching the spec's plain
// chip look while keeping the information available to assistive tech.
function groupChoices(choices) {
  const byName = new Map(choices.map((f) => [f.name, f]));
  const seen = new Set();
  const groups = [];
  for (const f of choices) {
    if (seen.has(f.name)) continue;
    const opp = f.opposite ? byName.get(f.opposite) : null;
    seen.add(f.name);
    if (opp) { seen.add(opp.name); groups.push({ kind: 'paired', options: [f, opp] }); }
    else groups.push({ kind: 'single', filter: f });
  }
  return groups;
}

const PAIR_GROUP_LABELS = { wants_kids: 'Kids', no_kids_wanted: 'Kids', no_existing_children: 'Kids', has_existing_children: 'Kids' };

// One "unit" per chip: a slider, a single ignore-only choice, or a paired
// group — whatever kind, a chip only ever needs {chipKey, label, active,
// valueText, hasSheet}. `hasSheet` is true only for the two kinds that
// ever had a real picker beyond Any/Set (round3-fixes-spec.md §4.1's
// slider, §4.2's paired 3-way choice) — nothing is lost by NOT giving the
// rest a sheet, since Any/Set (the chip tap itself) is all they ever had.
function sliderUnit(s) {
  const [lo, hi] = s.current || [s.min, s.max];
  return { kind: 'slider', chipKey: s.key, label: s.label, active: !s.ignored,
    valueText: chipValue(s, lo, hi), hasSheet: true, raw: s };
}
function singleUnit(f) {
  return { kind: 'single', chipKey: f.name, label: f.label, active: !f.ignored,
    valueText: f.ignored ? 'Any' : f.on_label, hasSheet: false, raw: f, sensitive: f.sensitive };
}
function pairedUnit(a, b) {
  const selected = !a.ignored ? a : (!b.ignored ? b : null);
  return { kind: 'paired', chipKey: `${a.name}|${b.name}`, label: PAIR_GROUP_LABELS[a.name] || a.label,
    active: !!selected, valueText: selected ? selected.on_label : 'Any', hasSheet: true, raw: [a, b] };
}

function chipUnits(data) {
  const { sliders = [], filters = [] } = data;
  const explicit=new Set((data.partner_choices||[]).map(f=>f.name));
  const choiceGroups = groupChoices(filters.filter((f) => f.control === 'choice' && !explicit.has(f.name)));
  const ranges = sliders.map(sliderUnit);
  const area = data.partner_choices?.find(f=>f.field==='neighbourhoods');
  if(area){
    const label = area.selected.map(id=>area.places.find(p=>p.id===id)?.name).filter(Boolean).join(', ');
    ranges.splice(ranges.findIndex(s=>s.chipKey==='distance_km')+1,0,
      {kind:'multi',chipKey:area.name,label:area.label,active:!area.ignored,valueText:area.ignored?'Any':label||'Choose again',hasSheet:true,raw:area});
  }
  return [
    ...ranges,
    ...(data.partner_choices||[]).filter(f=>f!==area).map(f=>({kind:"multi",chipKey:f.name,label:f.label,active:!f.ignored,valueText:f.ignored?"Any":f.selected.map(v=>v==="Everything"?"Non-vegetarian":v).join(", "),hasSheet:true,raw:f})),
    ...choiceGroups.map((g) => (g.kind === 'paired' ? pairedUnit(...g.options) : singleUnit(g.filter))),
  ];
}

// vis-reachov (Dec): ONE status headline (the exact zero reason when there is one), and ONE main
// button that changes with the member's state.
function headline(data, mutual, ctx) {
  return `${mutual} ${mutual === 1 ? 'person' : 'people'} ${data.counting_unverified ? 'potentially available' : 'available'}`;
}
export function primaryState(data, mutual) {
  const code = data.zero_reason?.code;
  if (code === 'no_one_in_city') return {kind: 'waiting', label: 'Waiting for your city', reason: 'We will open matching here as more members join. Your filters are saved.'};
  if (data.counting_unverified) return {kind: 'verify', label: 'Verify to start matching'};
  if (data.zero_reason?.fixes?.length) return {kind: 'fix', label: 'Fix this'};
  return {kind: 'edit', label: 'Edit filters'};
}
function primaryAction(data, mutual, safe) {
  const state = primaryState(data, mutual);
  if (state.kind === 'waiting') return `<div class="reach-primary"><button type="button" class="primary" data-reach-primary="waiting" disabled aria-describedby="reach-primary-why">${safe(state.label)}</button><p class="hint" id="reach-primary-why">${safe(state.reason)}</p></div>`;
  return `<div class="reach-primary"><button type="button" class="primary" data-reach-primary="${state.kind}">${safe(state.label)}</button></div>`;
}
// dec3 (REACH count rule kept): one plain line says whose profiles the number counts.
export const VERIFIED_LINE = 'Only verified members are shown to you.';
export const UNVERIFIED_LINE = 'Unverified members are included while you explore. Once you are verified, only verified members are shown.';
// The count moves to its new value (150–250 ms); instant with reduced motion.
let shownCount = null;

export function render(ctx) {
  const { data, safe } = ctx;
  if (!data) return skeleton('reach');   // vis-reachov: the REACH skeleton, never a bare "Loading…"
  const { counts, ignored_count = 0, all_ignored } = data;
  const mutual = counts?.mutual_open ?? 0;
  const units = chipUnits(data);
  const lockedLevers=(data.locked_levers||[]).filter(l=>!(data.partner_choices||[]).some(f=>f.field===l.stat));

  const zero=data.zero_reason;   // bug-zero: the server's own reason for a zero, with one-tap fixes
  return `<section class="reach-review-heading"><span class="p-eyebrow">REACH — Reality Check</span><p>Who you want vs Who wants you back.</p><h1 class="reach-headline" data-reach-headline>${safe(headline(data, mutual, ctx))}</h1>${data.counting_unverified ? '<p class="hint">Includes unverified profiles</p>' : ''}</section>
    ${widenShown()}
    <details class="reach-filter-review" ${filtersOpen ? 'open' : ''}><summary>Review your filters</summary>
    ${data.discovery?`<section class="card"><h2>Available to explore</h2><p>${safe(data.discovery.message)}</p>${data.discovery.profiles.map(p=>`<div class="stat-row"><strong>${safe(p.age)} years · ${safe(p.city)}</strong><span>${safe(p.verification)}</span><p>${p.pillars.map(safe).join(' · ')}</p></div>`).join('')||`<p>${safe(data.discovery.empty_message)}</p>`}<p class="hint">Private preview only. No identity documents or background-check details are shared. After verification, use Week to express interest.</p></section>`:''}

    <div class="p-reach-hint"><span>Choose your preferences</span>
      <button type="button" class="p-text-link" id="show-all" data-ignore="${all_ignored ? 'false' : 'true'}">${all_ignored ? 'Put them back' : 'Any for everything'}</button>
    </div>

    <div class="p-chip-row">${units.map((u) => chip(u, safe)).join('')}</div>

    ${ctx.onboarding?'':'<button type="button" class="p-outline-cta" id="reach-date-preferences">Edit city &amp; neighbourhoods</button>'}
    <div class="p-card reach-missing">
      <div class="p-detail-title reach-missing-title">Missing a filter you expected?</div>
      <div class="hint">A filter only appears once you've told us the matching stat — add it here without leaving REACH.</div>
      ${lockedLevers.length ? `<ul class="locked-levers">${lockedLevers.map((l) => `<li><span>${safe(l.label)} <span class="hint">— add ${safe(l.needs)} to filter on it</span></span>${l.stat ? `<button type="button" class="secondary" data-lever-stat="${safe(l.stat)}">Add ${safe(l.needs)}</button>` : ''}</li>`).join('')}</ul>` : ''}
      ${data._stats ? `${editableFieldsForm(data._stats, safe, 'inline-stats-form')}
        <button id="cancel-stats-edit" class="secondary reach-cancel-stats" type="button">Cancel</button>`
        : `${data._statsSaved ? '<p class="save-note" role="status">Saved. REACH is updated.</p>' : ''}<button id="edit-stats-toggle" class="p-outline-cta" type="button">Edit your stats</button>`}
    </div>

    </details>
    ${sheetKey ? renderSheet(sheetKey, units, safe, data) : ''}

`;
}

function chip(u, safe) {
  return `<div class="filter-chip ${u.active ? 'is-active' : ''}" data-chip="${safe(u.chipKey)}">
    <button type="button" class="chip-tap" data-toggle="${safe(u.chipKey)}" aria-label="${safe(u.label)}${u.sensitive ? ' (yours — never suggested)' : ''}, ${u.active ? safe(u.valueText) : 'Any'}">
      ${u.active ? '<i class="icon-slot chip-check" data-icon="check" data-filled aria-hidden="true"></i>' : ''}<span class="chip-label">${safe(u.label)}</span><span class="chip-sep" aria-hidden="true"> · </span><span class="chip-value">${safe(u.valueText)}</span>
    </button>
    ${u.hasSheet ? `<button type="button" class="chip-more" data-open-sheet="${safe(u.chipKey)}" aria-expanded="${sheetKey === u.chipKey}" aria-label="Adjust ${safe(u.label)}"><i class="icon-slot" data-icon="chevron" aria-hidden="true"></i></button>` : ''}
  </div>`;
}

// Which chip's sheet is open — module-level, like the old `moreFiltersOpen`
// (every mutation re-renders the whole app; this is purely a client-side
// selection, never server state).
let filtersOpen = false;
let sheetKey = null;
let sheetFocus = null;   // signup-pay: the filter a zero-reason fix opened, shown highlighted

// quick-fixes item 16: the zero card says what stops the matches and offers exactly ONE primary action and at most
// one secondary. For distance: "Widen to <server suggested> km" (applies at once) + "Adjust" (opens the sheet).
// Before: the card's own fix button AND the page's "Fix this" both just opened the same sheet.
export function zeroButtons(zero) {
  const seen = new Set();
  const fixes = (zero?.fixes || []).filter((f) => { const k = `${f.action}|${f.filter || ''}`; if (seen.has(k)) return false; seen.add(k); return true; });
  const distance = fixes.find((f) => f.action === 'open_filters' && f.filter === 'distance_km');
  const out = [];
  if (zero?.widen_to && distance) {
    out.push({kind: 'widen', label: `Widen to ${fmt(zero.widen_to)} km`, to: zero.widen_to, primary: true});
    out.push({kind: 'fix', label: 'Adjust', action: distance.action, filter: 'distance_km', primary: false});
    for (const f of fixes) if (f !== distance) out.push({kind: 'fix', label: f.label, action: f.action, filter: f.filter || '', primary: false});
  } else {
    fixes.forEach((f, n) => out.push({kind: 'fix', label: f.label, action: f.action, filter: f.filter || '', primary: n === 0}));
  }
  return out;
}
function zeroCard(zero, safe) {
  const icon = (zero.fixes || []).some((f) => f.filter === 'distance_km') ? 'travel' : 'reach';
  const buttons = zeroButtons(zero).map((b) => b.kind === 'widen'
    ? `<button type="button" class="primary zero-widen" data-reach-primary="fix" data-zero-widen="${safe(b.to)}">${safe(b.label)}</button>`
    : (f => `<button type="button" class="${b.primary ? 'primary' : 'secondary'} zero-fix"${b.primary ? ' data-reach-primary="fix"' : ''} data-zero-fix="${safe(f.action)}" data-zero-filter="${safe(f.filter||'')}">${safe(b.label)}</button>`)(b)).join('');
  return `<section class="card zero-reason" role="status" data-zero-reason="${safe(zero.code)}"><div class="zero-head"><span class="zero-icon" aria-hidden="true"><i class="icon-slot" data-icon="${icon}"></i></span><p>${safe(zero.message)}</p></div><div class="zero-fixes">${buttons}</div></section>`;
}
// After "Widen to N km": a short success line ("+3 matches"), shown for a few seconds.
let widenNote = null;
function widenShown() {
  if (!widenNote || Date.now() - widenNote.at > 6000) { widenNote = null; return ''; }
  const {to, adds} = widenNote;
  return `<p class="reach-widened" role="status"><i class="icon-slot" data-icon="check" aria-hidden="true"></i>Widened to ${fmt(to)} km · ${adds > 0 ? `+${fmt(adds)} ${adds === 1 ? 'match' : 'matches'}` : 'no new matches yet'}</p>`;
}

// The sheet's local draft (dragging never saves); Apply saves once.
let draft = null;        // {key, lo, hi}
let sheetError = null;   // a calm inline message after a failed save, with Retry
function draftFor(s) {
  if (!draft || draft.key !== s.key) { const [lo, hi] = s.current || [s.min, s.max]; draft = {key: s.key, lo, hi}; }
  return draft;
}
function isDirty(s) { const [lo, hi] = s.current || [s.min, s.max]; return !!draft && draft.key === s.key && !s.ignored && (draft.lo !== lo || draft.hi !== hi); }

function renderSheet(key, units, safe, data) {
  const unit = units.find((u) => u.chipKey === key);
  if (!unit) return '';
  const slider = unit.kind === 'slider' ? unit.raw : null;
  if(unit.kind==='multi') return multiSheet(unit,safe);
  const body = slider ? sliderSheetBody(slider, safe, data) : pairedSheetBody(unit.raw, safe);
  const title = slider?.key === 'distance_km' ? 'How far would you travel for a date?' : `Your ${unit.label.toLowerCase()} filter`;
  const dirty = slider && isDirty(slider);
  return `<div class="p-chip-sheet-backdrop" data-close-sheet></div>
    <div class="p-chip-sheet reach-sheet${sheetFocus ? ' is-highlighted' : ''}" role="dialog" aria-modal="true" aria-labelledby="reach-sheet-title" data-sheet-key="${safe(key)}" ${sheetFocus ? `data-highlight-filter="${safe(sheetFocus)}" tabindex="-1"` : ''}>
      <div class="p-sheet-handle" data-sheet-handle aria-hidden="true"></div>
      <h2 class="p-detail-title reach-sheet-title" id="reach-sheet-title">${safe(title)}</h2>
      ${sheetFocus ? '<p class="hint zero-focus-note" role="status">This is the filter that stops your matches. Set it to Any or widen it.</p>' : ''}
      ${body}
      <p class="reach-sheet-error" role="alert"${sheetError ? '' : ' hidden'}>${sheetError ? `${safe(sheetError)} <button type="button" class="text-button" data-sheet-retry>Retry</button>` : ''}</p>
      <div class="reach-sheet-actions">${slider ? `<button type="button" class="primary" data-sheet-apply>${dirty ? 'Apply' : 'Done'}</button>` : '<button type="button" class="secondary" data-close-sheet>Done</button>'}</div>
    </div>`;
}

function multiSheet(unit,safe){
 const f=unit.raw;
 if(f.field==='neighbourhoods'){
  return `<div class="p-chip-sheet-backdrop" data-close-sheet></div><section class="p-chip-sheet reach-sheet" role="dialog" aria-modal="true" aria-labelledby="reach-sheet-title">
    <h2 id="reach-sheet-title">Neighbourhoods</h2>
    <p class="hint">Choose up to 3. A match must have at least one of these meeting areas. Your own date preferences stay the same.</p>
    ${f.unavailable&&!f.ignored?'<p role="alert">A saved area is unavailable. Choose another area or select Any to remove the filter.</p>':''}
    <form id="reach-choice-form" data-field="neighbourhoods">
      <label class="checkbox-row"><input type="checkbox" data-area-any ${f.ignored?'checked':''}> Any neighbourhood</label>
      ${areaChoices({name:'values',legend:'Meeting areas',places:f.places,chosen:f.ignored?[]:f.selected,safe,id:'reach-areas',empty:'No areas available.'})}
      <div class="reach-sheet-actions"><button type="submit" class="primary">Apply</button><button type="button" class="secondary" data-close-sheet>Cancel</button></div>
    </form></section>`;
 }
 return `<div class="p-chip-sheet-backdrop" data-close-sheet></div><section class="p-chip-sheet reach-sheet" role="dialog" aria-modal="true" aria-labelledby="reach-sheet-title"><h2 id="reach-sheet-title">${safe(f.label)} preferences</h2><p class="hint">Choose who you’re open to. No selection means Any.</p><form id="reach-choice-form" data-field="${safe(f.field)}"><div class="reach-multi-options">${f.options.map(v=>`<label><input type="checkbox" name="values" value="${safe(v)}" ${!f.ignored&&f.selected.includes(v)?'checked':''}>${safe(v==='Everything'?'Non-vegetarian':v)}</label>`).join('')}</div><div class="reach-sheet-actions"><button type="submit" class="primary">Apply</button><button type="button" class="secondary" data-close-sheet>Cancel</button></div></form></section>`;
}

function sliderSheetBody(s, safe, data) {
  const d = draftFor(s), isDistance = s.key === 'distance_km', unit = isDistance ? ' km' : '';
  const thumb = (which, label) => `<div class="rs-thumb" data-thumb="${which}" role="slider" tabindex="${s.ignored ? -1 : 0}" aria-label="${safe(label)} ${safe(s.label.toLowerCase())}" aria-valuemin="${s.min}" aria-valuemax="${s.max}" aria-valuenow="${d[which]}" aria-valuetext="${safe(valueText(s, d[which]))}"${s.ignored ? ' aria-disabled="true"' : ''}></div>`;
  const quick = isDistance ? `<div class="reach-quick" role="group" aria-label="Quick distances">${QUICK_PICKS.map((km) => { const on = !s.ignored && d.lo <= s.min && d.hi === km; return `<button type="button" class="reach-quick-chip${on ? ' is-active' : ''}" data-quick-km="${km}" aria-pressed="${on}">${fmt(km)} km</button>`; }).join('')}<button type="button" class="reach-quick-chip${s.ignored ? ' is-active' : ''}" data-quick-any aria-pressed="${s.ignored}">Anywhere in India</button></div>` : '';
  const anyHint = s.ignored ? (isDistance ? "Distance isn't used to count people. Switch this off to set a range." : "This filter isn't used. Switch it off to set a range.")
    : (s.delta_if_ignored > 0 ? `+${fmt(s.delta_if_ignored)} on Any` : '');
  const foot = `${s.self_value != null ? `You: ${s.self_value} ${s.unit}` : ''}${s.suggested ? ` · suggested ${s.suggested[0]}–${s.suggested[1]}` : ''}`;
  return `<div class="filter reach-range${s.ignored ? ' is-any' : ''}" data-lever="${safe(s.key)}" data-min="${s.min}" data-max="${s.max}" data-step="${s.step}">
    <div class="reach-readout"><strong class="reach-readout-value" data-readout>${safe(s.ignored ? (isDistance ? 'No distance limit' : 'Any') : readout(s, d.lo, d.hi))}</strong>${isDistance && data.city ? `<span class="reach-readout-from">from ${safe(data.city)}</span>` : ''}</div>
    <div class="slider-track-wrap range-slider${s.ignored ? ' is-disabled' : ''}" data-range="${safe(s.key)}">
      <div class="slider-track rs-track"><div class="slider-selected rs-fill"></div>${s.self_value != null ? `<div class="slider-self" title="You: ${safe(s.self_value)} ${safe(s.unit)}"></div>` : ''}</div>
      ${thumb('lo', 'Minimum')}${thumb('hi', 'Maximum')}
    </div>
    <div class="slider-scale" aria-hidden="true"><span class="scale-min">${fmt(s.min)}${unit}</span><span class="scale-max">${fmt(s.max)}${unit}</span></div>
    ${quick}
    <label class="reach-any"><span class="reach-any-copy"><strong>${isDistance ? 'No distance limit' : 'Any'}</strong>${anyHint ? `<span class="hint">${safe(anyHint)}</span>` : ''}</span><input type="checkbox" role="switch" class="filter-any" data-filter="${safe(s.key)}" ${s.ignored ? 'checked' : ''}></label>
    ${isDistance && !s.ignored ? '<p class="reach-impact" data-impact role="status" aria-live="polite"></p>' : ''}
    ${foot ? `<p class="hint filter-foot">${safe(foot)}</p>` : ''}
  </div>`;
}

// round3-fixes-spec.md §4.2's merged control — the same three-way radio
// (or, for the "existing children" pair, two independent checkboxes) as
// the old accordion row, just living in the sheet now.
function pairedSheetBody([a, b], safe) {
  const selected = !a.ignored ? a.name : (!b.ignored ? b.name : '');
  if (a.name === 'no_existing_children' || a.name === 'has_existing_children') {
    const choice = (f) => `<label class="paired-choice-option"><input type="checkbox" data-children-filter="${safe(f.name)}" value="${safe(f.name)}" ${!f.ignored ? 'checked' : ''}><span>${safe(f.on_label)}</span></label>`;
    return `<p class="muted">Children they already have. Future parenting preferences belong in Vision.</p>
      <div class="paired-choice-options" data-paired="${safe(a.name)}|${safe(b.name)}">${choice(b)}${choice(a)}</div>
      <p class="muted">Leave both unselected to include everyone.</p>`;
  }
  const groupName = `paired-${a.name}-${b.name}`;
  const option = (name, optLabel) => `<label class="paired-choice-option"><input type="radio" name="${safe(groupName)}" value="${safe(name)}" ${selected === name ? 'checked' : ''}><span>${safe(optLabel)}</span></label>`;
  return `<div class="paired-choice-options" data-paired="${safe(a.name)}|${safe(b.name)}">
    ${option(a.name, a.on_label)}${option(b.name, b.on_label)}${option('', 'Any')}
  </div>`;
}

export function bind(root, ctx) {
  const { session, run, patch, data } = ctx;
  root.querySelector('#reach-date-preferences')?.addEventListener('click',()=>ctx.openDatePrefs?.());
  const anyArea = root.querySelector('[data-area-any]');
  if(anyArea){
    const form=anyArea.form;
    bindFilters(form);bindLimits(form);
    const apply = form.querySelector('button[type=submit]');
    apply.disabled=!anyArea.checked&&!form.querySelector('input[name=values]:checked');
    form.addEventListener('change',event=>{
      if(event.target===anyArea && anyArea.checked){
        for(const box of form.querySelectorAll('input[name=values]:checked')){
          box.checked=false;box.dispatchEvent(new Event('change',{bubbles:true}));
        }
      }
      apply.disabled=false;
      anyArea.checked=!form.querySelector('input[name=values]:checked');
    });
  }
  root.querySelector('#reach-choice-form')?.addEventListener('submit',e=>{e.preventDefault();const values=new FormData(e.currentTarget).getAll('values'),field=e.currentTarget.dataset.field;
    run(async()=>{const next=await session.post('/api/v1/reach/set-choices',{field,selected_values:values});patch(next);sheetKey=null;});
  });
  root.querySelector('.reach-filter-review')?.addEventListener('toggle', e => { filtersOpen = e.currentTarget.open; });
  const units = chipUnits(data);
  const unitByKey = new Map(units.map((u) => [u.chipKey, u]));

  root.querySelectorAll('[data-toggle]').forEach((btn) => btn.addEventListener('click', () => run(async () => {
    const unit = unitByKey.get(btn.dataset.toggle);
    if (!unit) return;
    if(unit.kind==='multi'){sheetKey=unit.chipKey;return;}
    if (unit.kind === 'paired') {
      const [a, b] = unit.raw;
      if (unit.active) { patch(await session.post('/api/v1/reach/ignore', { filter: unit.raw.find((f) => !f.ignored).name, ignore: true })); }
      else { patch(await session.post('/api/v1/reach/ignore', { filter: a.name, ignore: false })); }
      return;
    }
    patch(await session.post('/api/v1/reach/ignore', { filter: unit.chipKey, ignore: unit.active }));
  })));

  root.querySelectorAll('[data-open-sheet]').forEach((btn) => btn.addEventListener('click', () => run(async () => { sheetKey = btn.dataset.openSheet; sheetFocus = null; draft = null; sheetError = null; })));
  root.querySelectorAll('[data-close-sheet]').forEach((el) => el.addEventListener('click', () => run(async () => { sheetKey = null; sheetFocus = null; draft = null; sheetError = null; })));
  root.querySelector('.p-chip-sheet[data-highlight-filter]')?.focus?.({preventScroll: true});

  // Inside the sheet: the same ignore/paired/slider wiring the old
  // accordion rows used, just scoped to whichever sheet is open.
  root.querySelectorAll('.p-chip-sheet .filter-any').forEach((box) => box.addEventListener('change', () => run(async () => {
    patch(await session.post('/api/v1/reach/ignore', { filter: box.dataset.filter, ignore: box.checked }));
  })));
  root.querySelectorAll('.p-chip-sheet [data-children-filter]').forEach((box) => box.addEventListener('change', () => run(async () => {
    patch(await session.post('/api/v1/reach/ignore', { filter: box.dataset.childrenFilter, ignore: !box.checked }));
  })));
  root.querySelectorAll('.p-chip-sheet [data-paired] input[type="radio"]').forEach((radio) => radio.addEventListener('change', () => run(async () => {
    const [nameA, nameB] = radio.closest('[data-paired]').dataset.paired.split('|');
    if (radio.value) patch(await session.post('/api/v1/reach/ignore', { filter: radio.value, ignore: false }));
    else {
      const held = (data.filters || []).find((f) => (f.name === nameA || f.name === nameB) && !f.ignored);
      patch(held ? await session.post('/api/v1/reach/ignore', { filter: held.name, ignore: true }) : data);
    }
  })));

  root.querySelector('#show-all')?.addEventListener('click', (e) => run(async () => {
    patch(await session.post('/api/v1/reach/show-all', { ignore: e.target.dataset.ignore === 'true' }));
  }));

  root.querySelector('#edit-stats-toggle')?.addEventListener('click', () => run(async () => {
    patch({ ...data, _statsSaved: false, _stats: await session.get('/api/v1/profile/stats') });
  }));
  root.querySelector('#cancel-stats-edit')?.addEventListener('click', () => run(async () => patch({ ...data, _stats: null })));
  // bug-age: a locked filter's fix opens the inline Stats editor on exactly the field it needs.
  root.querySelectorAll('[data-lever-stat]').forEach((btn) => btn.addEventListener('click', () => run(async () => {
    patch({ ...data, _statsSaved: false, _focusStat: btn.dataset.leverStat, _stats: await session.get('/api/v1/profile/stats') });
  })));
  if (data._stats && data._focusStat) {
    const field = root.querySelector(`#inline-stats-form [name="${CSS.escape ? CSS.escape(data._focusStat) : data._focusStat}"]`);
    if (field) {
      const dropdown = field.closest('details.choice-dropdown');
      if (dropdown) dropdown.open = true;
      field.closest('label, .stat-field, .field')?.classList.add('is-focus-field');
      field.focus?.({preventScroll: false});
      field.scrollIntoView?.({block: 'center', behavior: matchMedia?.('(prefers-reduced-motion: reduce)')?.matches ? 'auto' : 'smooth'});
    }
  }
  bindStatsForm(root.querySelector('#inline-stats-form'));   // bug-reach / bug-children
  root.querySelector('[data-reach-primary]')?.addEventListener('click', (e) => {
    const kind = e.currentTarget.dataset.reachPrimary;
    if (kind === 'verify') { ctx.navigateTo?.('verify'); return; }
    // quick-fixes item 16: the card's own buttons are the main action now; never re-click a second one.
    if (kind === 'fix') { if (!e.currentTarget.matches?.('[data-zero-fix],[data-zero-widen]')) root.querySelector('[data-zero-fix]')?.click(); return; }
    if (kind === 'edit') run(async () => { const first = chipUnits(data).find((u) => u.hasSheet); sheetKey = first ? first.chipKey : null; sheetFocus = null; });
  });
  const countEl = root.querySelector('.reach-count[data-count]');
  if (countEl) {
    const to = Number(countEl.dataset.count), from = shownCount;
    shownCount = to;
    const still = matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
    if (from != null && from !== to && !still && typeof requestAnimationFrame === 'function') {
      const start = performance.now(), ms = 220;
      countEl.classList.add('is-changing');
      const step = (now) => {
        const t = Math.min(1, (now - start) / ms);
        countEl.textContent = String(Math.round(from + (to - from) * t));
        if (t < 1) requestAnimationFrame(step); else countEl.classList.remove('is-changing');
      };
      requestAnimationFrame(step);
    }
  }
  root.querySelectorAll('[data-zero-fix]').forEach((btn) => btn.addEventListener('click', () => {   // bug-zero one-tap fixes
    const action = btn.dataset.zeroFix;
    if (action === 'finish_verification') { ctx.navigateTo?.('verify'); return; }
    if (action === 'complete_profile') { ctx.navigateTo?.('stats'); return; }
    run(async () => {
      const filter = btn.dataset.zeroFilter;
      const unit = filter ? chipUnits(data).find((u) => u.chipKey.split('|').includes(filter)) : null;
      sheetKey = unit ? unit.chipKey : (chipUnits(data)[0]?.chipKey || null);
      sheetFocus = unit ? filter : null; draft = null; sheetError = null;
    });
  }));
  root.querySelector('#inline-stats-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    run(async () => {
      const { fields, errors, entered } = changedFields(e.target, data._stats);
      if (errors) {
        patch({ ...data, _stats: { ...withSubmittedValues(data._stats, entered), _saved: false, _error: null, _fieldErrors: errors } });
        return;
      }
      if (!Object.keys(fields).length) {
        patch({ ...data, _stats: { ...data._stats, _saved: false, _error: 'Nothing changed yet — edit a field, then save.', _fieldErrors: null } });
        return;
      }
      console.info('[reach] PATCH /api/v1/profile/stats request', { fields: Object.keys(fields) });  // sec-logs: names only
      try {
        await session.patch('/api/v1/profile/stats', { fields });
      } catch (err) {
        console.error('[reach] PATCH failed', err?.message);
        const parsed = fieldErrorsFromServer(err.message, data._stats);
        patch({ ...data, _stats: { ...withSubmittedValues(data._stats, entered), _saved: false, _fieldErrors: parsed.byField, _error: parsed.general || (parsed.byField ? null : 'Could not save — try again.') } });
        return;
      }
      let confirmed;
      try {
        confirmed = await session.get('/api/v1/profile/stats');
        console.info('[reach] confirmation GET response received');
      } catch (err) {
        console.error('[reach] confirmation GET failed', err?.message);
        patch({ ...data, _stats: { ...withSubmittedValues(data._stats, fields), _saved: false, _error: 'Saved, but could not confirm — reload to check.' } });
        return;
      }
      const byKey = Object.fromEntries((confirmed.rows || []).map((r) => [r.key, r.value]));
      const mismatched = Object.keys(fields).filter((k) => !fieldsEqual(byKey[k], fields[k]));
      if (mismatched.length) {
        console.error('[reach] MISMATCH: server read-back does not match what was submitted', { mismatched });  // field names only
        patch({ ...data, _stats: { ...withSubmittedValues(confirmed, fields), _saved: false, _error: "That didn't actually save — the server's own copy doesn't match. Try again, or reload to see what's really there." } });
        return;
      }
      // Confirmed by the server: refresh REACH's counts and keep the editor open with "Saved."
      patch({ ...(await session.get('/api/v1/reach')), _stats: null, _statsSaved: true });   // only after the server's read-back matched
    });
  });

  // quick-fixes item 16: the sheet's custom dual-thumb control. Dragging only redraws locally; after the member
  // stops for 300 ms ONE cached preview asks for the counts (never a request per pixel); Apply saves once with an
  // optimistic update and rolls back with a calm inline message + Retry on error.
  const sheet = root.querySelector('.p-chip-sheet[data-sheet-key]');
  const card = sheet?.querySelector('.reach-range[data-lever]');
  const slider = card ? (data.sliders || []).find((x) => x.key === card.dataset.lever) : null;
  const closeSheet = () => run(async () => { sheetKey = null; sheetFocus = null; draft = null; sheetError = null; });
  if (sheet) {
    sheet.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); closeSheet(); } });
    // Swipe down on the handle / title area closes the sheet.
    const grip = sheet.querySelector('[data-sheet-handle]');
    let startY = null;
    for (const el of [grip, sheet.querySelector('.reach-sheet-title')]) {
      el?.addEventListener('pointerdown', (e) => { startY = e.clientY; });
    }
    sheet.addEventListener('pointerup', (e) => { if (startY != null && e.clientY - startY > 70) closeSheet(); startY = null; });
  }
  if (card && slider) {
    const readoutEl = card.querySelector('[data-readout]');
    const impactEl = card.querySelector('[data-impact]');
    const applyBtn = sheet.querySelector('[data-sheet-apply]');
    const preview = previewCache(async (lever, lo, hi) => (await session.post('/api/v1/reach/preview-range', {lever, min: lo, max: hi})).counts);
    const showImpact = debounce(async (lo, hi) => {
      if (!impactEl) return;
      impactEl.classList.add('is-loading');
      try {
        const next = nextStop(hi);
        const [now, wider] = await Promise.all([preview(slider.key, lo, hi), next ? preview(slider.key, lo, next) : Promise.resolve(null)]);
        impactEl.textContent = impactLine(now?.mutual_open, hi, wider?.mutual_open, next);
      } catch { impactEl.textContent = ''; }
      finally { impactEl.classList.remove('is-loading'); }
    }, 300);
    const update = (lo, hi) => {
      draft = {key: slider.key, lo, hi};
      if (readoutEl) readoutEl.textContent = readout(slider, lo, hi);
      if (applyBtn) applyBtn.textContent = isDirty(slider) ? 'Apply' : 'Done';
      card.querySelectorAll('[data-quick-km]').forEach((b) => { const on = lo <= slider.min && hi === Number(b.dataset.quickKm); b.classList.toggle('is-active', on); b.setAttribute('aria-pressed', String(on)); });
    };
    const control = slider.ignored ? null : bindRangeSlider(card.querySelector('.range-slider'), slider, {lo: draftFor(slider).lo, hi: draftFor(slider).hi,
      onChange: (lo, hi) => update(lo, hi), onSettle: (lo, hi) => showImpact(lo, hi)});
    if (control) showImpact(draftFor(slider).lo, draftFor(slider).hi);
    else { const r = card.querySelector('.range-slider'); const [lo, hi] = slider.current || [slider.min, slider.max]; const sc = scaleFor(slider);
      r.querySelector('.rs-fill').style.left = toPct(lo, sc) + '%'; r.querySelector('.rs-fill').style.width = Math.max(0, toPct(hi, sc) - toPct(lo, sc)) + '%';
      r.querySelectorAll('[data-thumb]').forEach((t) => { t.style.left = toPct(t.dataset.thumb === 'lo' ? lo : hi, sc) + '%'; }); }
    const self = card.querySelector('.slider-self');
    if (self && slider.self_value != null) self.style.left = toPct(slider.self_value, scaleFor(slider)) + '%';
    const haptic = createHaptics({native: !!globalThis.Capacitor?.isNativePlatform?.()});
    card.querySelectorAll('[data-quick-km]').forEach((b) => b.addEventListener('click', () => {
      const [lo, hi] = quickRange(slider, Number(b.dataset.quickKm));
      if (slider.ignored) { draft = {key: slider.key, lo, hi}; run(async () => { patch(await session.post('/api/v1/reach/ignore', {filter: slider.key, ignore: false})); }); return; }
      control?.set(lo, hi); update(lo, hi); showImpact(lo, hi); haptic.tap?.();     // a soft tap at a quick stop only
    }));
    card.querySelector('[data-quick-any]')?.addEventListener('click', () => { if (!slider.ignored) run(async () => { patch(await session.post('/api/v1/reach/ignore', {filter: slider.key, ignore: true})); }); });
    // patch() only stores data; run() redraws when it starts (so the optimistic chip shows at once) and again
    // when the save finishes (the real count animates in, or the old filter comes back with Retry).
    const apply = () => {
      if (!isDirty(slider)) { closeSheet(); return; }
      const before = data, {lo, hi} = draft;
      const optimistic = {...data, sliders: data.sliders.map((x) => (x.key === slider.key ? {...x, current: [lo, hi]} : x))};
      sheetKey = null; sheetFocus = null; sheetError = null;
      patch(optimistic);                                                                 // the chip updates at once
      run(async () => {
        try {
          const fresh = await session.post('/api/v1/reach/set-range', {lever: slider.key, min: lo, max: hi});
          draft = null; patch(fresh);                                                    // the count animates to the real number
        } catch (err) {
          sheetKey = slider.key; draft = {key: slider.key, lo, hi};
          sheetError = "Couldn't save your distance. Your previous filter is still in place.";
          patch(before);                                                                 // rolled back, calm message + Retry
        }
      });
    };
    applyBtn?.addEventListener('click', apply);
    sheet.querySelector('[data-sheet-retry]')?.addEventListener('click', apply);
  } else if (sheet) {
    sheet.querySelector('[data-sheet-apply]')?.addEventListener('click', closeSheet);
  }

  // The zero card's primary: apply the server's suggested distance at once, then say what it added.
  root.querySelector('[data-zero-widen]')?.addEventListener('click', (e) => {
    const to = Number(e.currentTarget.dataset.zeroWiden);
    const dist = (data.sliders || []).find((x) => x.key === 'distance_km');
    if (!dist || !(to > 0)) return;
    const was = data.counts?.mutual_open ?? 0, lo = (dist.current || [dist.min])[0];
    run(async () => {
      const fresh = await session.post('/api/v1/reach/set-range', {lever: 'distance_km', min: lo, max: to});
      widenNote = {to, adds: Math.max(0, (fresh.counts?.mutual_open ?? 0) - was), at: Date.now()};
      patch(fresh);
    });
  });
}
