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
import { skeleton } from '../ui/skeleton.js';
import { editableFieldsForm, changedFields, fieldErrorsFromServer, fieldsEqual, withSubmittedValues, bindStatsForm } from '../statsFields.js';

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
    valueText: s.ignored ? 'Any' : `${lo}–${hi} ${s.unit}`, hasSheet: true, raw: s };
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
  const choiceGroups = groupChoices(filters.filter((f) => f.control === 'choice'));
  return [
    ...sliders.map(sliderUnit),
    ...choiceGroups.map((g) => (g.kind === 'paired' ? pairedUnit(...g.options) : singleUnit(g.filter))),
  ];
}

// vis-reachov (Dec): ONE status headline (the exact zero reason when there is one), and ONE main
// button that changes with the member's state.
function headline(data, mutual, ctx) {
  if (ctx.onboarding) return 'Potential matches right now';
  if (data.zero_reason?.message) return data.zero_reason.message;
  const where = data.city ? ` in ${data.city}` : '';
  const who = mutual === 1 ? '1 person fits' : `${mutual} people fit`;
  return data.counting_unverified ? `${who} you${where} · verify to start matching` : `${who} you${where}`;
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
// The count moves to its new value (150–250 ms); instant with reduced motion.
let shownCount = null;

export function render(ctx) {
  const { data, safe } = ctx;
  if (!data) return skeleton('reach');   // vis-reachov: the REACH skeleton, never a bare "Loading…"
  const { counts, ignored_count = 0, all_ignored } = data;
  const mutual = counts?.mutual_open ?? 0;
  const fit = counts?.fits_user_filters ?? 0;
  const units = chipUnits(data);

  const zero=data.zero_reason;   // bug-zero: the server's own reason for a zero, with one-tap fixes
  const status=ctx.onboarding ? (ctx.signupStep<3?'Setup incomplete':'Verification not complete') : data.counting_unverified?'Explore before verification':mutual===0?'No matches with current filters':'Potential matches right now';
  const guidance=ctx.onboarding ? (ctx.signupStep<3?'Finish your profile to continue. You can explore potential compatibility here first.':'Complete any outstanding verification steps. If a check is pending, your progress is saved while it finishes.') : mutual===0?'Review your filters or return as more people join. A zero here does not mean your signup failed.':'These profiles fit your preferences. A date requires mutual interest and confirmation.';
  return `<section class="reach-review-heading"><span class="p-eyebrow">REACH</span><p class="reach-status">${safe(status)}</p><div class="reach-count" data-count="${safe(mutual)}" aria-hidden="true">${safe(mutual)}</div><h1 class="reach-headline" data-reach-headline>${safe(headline(data, mutual, ctx))}</h1><p>${safe(fit)} fit your filters · ${data.counting_unverified?'Includes unverified profiles':'Verified profiles only'}</p></section>
    ${zero&&!ctx.onboarding?`<section class="card zero-reason" role="status" data-zero-reason="${safe(zero.code)}"><p>${safe(zero.message)}</p><div class="zero-fixes">${(zero.fixes||[]).map(f=>`<button type="button" class="secondary" data-zero-fix="${safe(f.action)}" data-zero-filter="${safe(f.filter||'')}">${safe(f.label)}</button>`).join('')}</div></section>`:`<p class="reach-guidance" role="status">${safe(guidance)}</p>`}
    ${ctx.onboarding ? '' : primaryAction(data, mutual, safe)}
    <p class="hint">REACH shows potential compatibility, not a reserved date. New Wednesday–Sunday entrants join matching next week.</p>
    <p class="hint reach-stats-only">REACH filters use your Stats only.</p>
    ${data.discovery?`<section class="card"><h2>Available to explore</h2><p>${safe(data.discovery.message)}</p>${data.discovery.profiles.map(p=>`<div class="stat-row"><strong>${safe(p.age)} years · ${safe(p.city)}</strong><span>${safe(p.verification)}</span><p>${p.pillars.map(safe).join(' · ')}</p></div>`).join('')||`<p>${safe(data.discovery.empty_message)}</p>`}<p class="hint">Private preview only. No identity documents or background-check details are shared. After verification, use Week to express interest.</p></section>`:''}
    <div class="p-reach-hint"><span>Tap a filter to loosen it</span>
      <button type="button" class="p-text-link" id="show-all" data-ignore="${all_ignored ? 'false' : 'true'}">${all_ignored ? 'Put them back' : 'Any for everything'}</button>
    </div>
    ${ignored_count ? `<p class="hint">${safe(ignored_count)} set to Any. Nothing was deleted — tap one back and it returns as you left it.</p>` : ''}

    <div class="p-chip-row">${units.map((u) => chip(u, safe)).join('')}</div>

    <div class="p-card" style="margin-top:20px;">
      <div class="p-detail-title" style="font-size:15px;">Missing a filter you expected?</div>
      <div class="hint">A filter only appears once you've told us the matching stat — add it here without leaving REACH.</div>
      ${(data.locked_levers || []).length ? `<ul class="locked-levers">${data.locked_levers.map((l) => `<li><span>${safe(l.label)} <span class="hint">— add ${safe(l.needs)} to filter on it</span></span>${l.stat ? `<button type="button" class="secondary" data-lever-stat="${safe(l.stat)}">Add ${safe(l.needs)}</button>` : ''}</li>`).join('')}</ul>` : ''}
      ${data._stats ? `${editableFieldsForm(data._stats, safe, 'inline-stats-form')}
        <button id="cancel-stats-edit" class="secondary" type="button" style="margin-top:8px;">Cancel</button>`
        : `${data._statsSaved ? '<p class="save-note" role="status">Saved. REACH is updated.</p>' : ''}<button id="edit-stats-toggle" class="p-outline-cta" type="button">Edit your stats</button>`}
    </div>

    ${sheetKey ? renderSheet(sheetKey, units, safe) : ''}

    <section class="card guru-card" style="margin-top:20px;"><div class="guru-avatar">G</div><div>Nationality and religion are yours to explore — I'll never suggest widening them.</div></section>`;
}

function chip(u, safe) {
  return `<div class="filter-chip ${u.active ? 'is-active' : ''}" data-chip="${safe(u.chipKey)}">
    <button type="button" class="chip-tap" data-toggle="${safe(u.chipKey)}" aria-label="${safe(u.label)}${u.sensitive ? ' (yours — never suggested)' : ''}, ${u.active ? safe(u.valueText) : 'Any'}">
      ${u.active ? '<i class="icon-slot chip-check" data-icon="check" data-filled aria-hidden="true"></i>' : ''}<span class="chip-label">${safe(u.label)}</span><span class="chip-value">${safe(u.valueText)}</span>
    </button>
    ${u.hasSheet ? `<button type="button" class="chip-more" data-open-sheet="${safe(u.chipKey)}" aria-expanded="${sheetKey === u.chipKey}" aria-label="Adjust ${safe(u.label)}"><i class="icon-slot" data-icon="chevron" aria-hidden="true"></i></button>` : ''}
  </div>`;
}

// Which chip's sheet is open — module-level, like the old `moreFiltersOpen`
// (every mutation re-renders the whole app; this is purely a client-side
// selection, never server state).
let sheetKey = null;
let sheetFocus = null;   // signup-pay: the filter a zero-reason fix opened, shown highlighted

function renderSheet(key, units, safe) {
  const unit = units.find((u) => u.chipKey === key);
  if (!unit) return '';
  const body = unit.kind === 'slider' ? sliderSheetBody(unit.raw) : pairedSheetBody(unit.raw, safe);
  return `<div class="p-chip-sheet-backdrop" data-close-sheet></div>
    <div class="p-chip-sheet${sheetFocus ? ' is-highlighted' : ''}" role="dialog" aria-label="Adjust your ${safe(unit.label.toLowerCase())} filter" ${sheetFocus ? `data-highlight-filter="${safe(sheetFocus)}" tabindex="-1"` : ''}>
      <div class="p-sheet-handle" aria-hidden="true"></div>
      <div class="p-detail-title" style="margin-bottom:10px;">Your ${safe(unit.label.toLowerCase())} filter</div>
      ${sheetFocus ? '<p class="hint zero-focus-note" role="status">This is the filter that stops your matches. Set it to Any or widen it.</p>' : ''}
      ${body}
      <button type="button" class="secondary" data-close-sheet style="margin-top:14px;">Done</button>
    </div>`;
}

function sliderSheetBody(s) {
  const [lo, hi] = s.current || [s.min, s.max];
  return `<div class="filter${s.ignored ? ' is-any' : ''}" data-lever="${s.key}" data-min="${s.min}" data-max="${s.max}" data-step="${s.step}">
    <div class="filter-head">
      <span class="filter-readout"><span class="sv-min">${lo}</span>–<span class="sv-max">${hi}</span> ${s.unit}</span>
      <label class="any-switch"><input type="checkbox" class="filter-any" data-filter="${s.key}" ${s.ignored ? 'checked' : ''}><span>Any</span></label>
    </div>
    <div class="slider-track-wrap">
      <div class="slider-rail">
      <div class="slider-track"></div>
      ${s.suggested ? '<div class="slider-suggested"></div>' : ''}
      <div class="slider-selected"></div>
      ${s.self_value != null ? `<div class="slider-self" title="You: ${s.self_value} ${s.unit}"></div>` : ''}
      </div>
      <input type="range" class="range-min" aria-label="Minimum ${s.label}" min="${s.min}" max="${s.max}" step="${s.step}" value="${lo}">
      <input type="range" class="range-max" aria-label="Maximum ${s.label}" min="${s.min}" max="${s.max}" step="${s.step}" value="${hi}">
    </div>
    <div class="slider-scale" aria-label="${s.label} scale ${s.min} to ${s.max}"><span class="scale-min">${s.min}</span><span class="scale-max">${s.max}</span></div>
    <div class="filter-foot">
      <span>${s.self_value != null ? `You: ${s.self_value} ${s.unit}` : ''}${s.suggested ? ` · suggested ${s.suggested[0]}–${s.suggested[1]}` : ''}</span>
      <span class="filter-delta">${s.ignored ? (s.delta_if_ignored > 0 ? `−${s.delta_if_ignored} if you set a range` : '') : (s.delta_if_ignored > 0 ? `+${s.delta_if_ignored} on Any` : '')}</span>
    </div>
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
  const units = chipUnits(data);
  const unitByKey = new Map(units.map((u) => [u.chipKey, u]));

  root.querySelectorAll('[data-toggle]').forEach((btn) => btn.addEventListener('click', () => run(async () => {
    const unit = unitByKey.get(btn.dataset.toggle);
    if (!unit) return;
    if (unit.kind === 'paired') {
      const [a, b] = unit.raw;
      if (unit.active) { patch(await session.post('/api/v1/reach/ignore', { filter: unit.raw.find((f) => !f.ignored).name, ignore: true })); }
      else { patch(await session.post('/api/v1/reach/ignore', { filter: a.name, ignore: false })); }
      return;
    }
    patch(await session.post('/api/v1/reach/ignore', { filter: unit.chipKey, ignore: unit.active }));
  })));

  root.querySelectorAll('[data-open-sheet]').forEach((btn) => btn.addEventListener('click', () => run(async () => { sheetKey = btn.dataset.openSheet; sheetFocus = null; })));
  root.querySelectorAll('[data-close-sheet]').forEach((el) => el.addEventListener('click', () => run(async () => { sheetKey = null; sheetFocus = null; })));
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
      field.closest('label, .stat-field, .field')?.classList.add('is-focus-field');
      field.focus?.({preventScroll: false});
      field.scrollIntoView?.({block: 'center', behavior: matchMedia?.('(prefers-reduced-motion: reduce)')?.matches ? 'auto' : 'smooth'});
    }
  }
  bindStatsForm(root.querySelector('#inline-stats-form'));   // bug-reach / bug-children
  root.querySelector('[data-reach-primary]')?.addEventListener('click', (e) => {
    const kind = e.currentTarget.dataset.reachPrimary;
    if (kind === 'verify') { ctx.navigateTo?.('verify'); return; }
    if (kind === 'fix') { root.querySelector('[data-zero-fix]')?.click(); return; }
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
      sheetFocus = unit ? filter : null;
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

  // Dual overlaid range inputs, sheet-only now: dragging redraws the bar
  // locally (no request per pixel); releasing (the "change" event) commits.
  root.querySelectorAll('.p-chip-sheet .filter[data-lever]').forEach((card) => {
    const minInput = card.querySelector('.range-min');
    const maxInput = card.querySelector('.range-max');
    const min = parseFloat(card.dataset.min), max = parseFloat(card.dataset.max);
    const redraw = () => {
      const lo = parseFloat(minInput.value), hi = parseFloat(maxInput.value);
      const loPct = ((lo - min) / (max - min)) * 100, hiPct = ((hi - min) / (max - min)) * 100;
      const selected = card.querySelector('.slider-selected');
      selected.style.left = loPct + '%';
      selected.style.width = Math.max(0, hiPct - loPct) + '%';
      card.querySelector('.sv-min').textContent = lo;
      card.querySelector('.sv-max').textContent = hi;
    };
    const clampAndDraw = (active) => {
      if (parseFloat(minInput.value) > parseFloat(maxInput.value)) {
        if (active === minInput) maxInput.value = minInput.value; else minInput.value = maxInput.value;
      }
      redraw();
    };
    minInput.addEventListener('pointerdown', () => { minInput.style.zIndex = 3; maxInput.style.zIndex = 2; });
    maxInput.addEventListener('pointerdown', () => { maxInput.style.zIndex = 3; minInput.style.zIndex = 2; });
    minInput.addEventListener('input', () => clampAndDraw(minInput));
    maxInput.addEventListener('input', () => clampAndDraw(maxInput));
    const commit = () => {
      if (card.classList.contains('is-any')) return;
      run(async () => {
        patch(await session.post('/api/v1/reach/set-range', { lever: card.dataset.lever, min: parseFloat(minInput.value), max: parseFloat(maxInput.value) }));
      });
    };
    minInput.addEventListener('change', commit);
    maxInput.addEventListener('change', commit);
    // Property assignments work under the installed app's strict CSP. Inline
    // style attributes in HTML strings were blocked outside Vite preview.
    redraw();
    const slider = data.sliders.find((s) => s.key === card.dataset.lever);
    const self = card.querySelector('.slider-self');
    if (self) self.style.left = trackPct(min, max, slider.self_value) + '%';
    const suggested = card.querySelector('.slider-suggested');
    if (suggested) {
      const left = trackPct(min, max, slider.suggested[0]);
      suggested.style.left = left + '%';
      suggested.style.width = (trackPct(min, max, slider.suggested[1]) - left) + '%';
    }
  });
}
