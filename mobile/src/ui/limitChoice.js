import {areaFilter} from './areaFilter.js';

// dec3 phone fixes D (owner, 3 Dec): this is also the small form kit the Stats screens (sign-up and Home's
// editor), date preferences and Vision share, so every answer looks and behaves the same:
//   chipGroup   chips for small sets; a radio-style chip group for one choice (tap again to clear); a
//               filter box over long lists; "1 of 2 chosen" for capped lists; the error under the field.
//   stepper     a number with − / + and its unit.
//   sectionCard a titled card with a helper line and "3 of 5 answered".
//   progressBar the overall "x of y answered" bar.
//   bindFormKit wires all of the above on the live DOM (filter, steppers, tap-to-clear, live counts).
// Layout root cause of the broken "Where would you like to meet?" chips on the phone: the chip <label>s
// were styled by page rules meant for ordinary field labels (".date-preferences label {display:block;
// margin:14px 0}", ".signup-stats-modern label input {margin-top:7px}", an ID rule painting checked chips
// with :has()), so each chip became a full-width block with a 14 px margin and a box pushed off its text.
// The chips now carry their own classes, styled in forms.css with selectors that outrank those rules,
// wrap with margins (no flex gap needed) and grow in height with a large system font.
export function countText(n, max) { return `${n} of ${max} chosen`; }
export const limitText = (max) => `You can choose up to ${max === 3 ? 'three' : max === 2 ? 'two' : max}. Untick one to choose another.`;

export const SEARCH_FROM = 8;    // a list this long gets a filter box
export const CHIPS_UP_TO = 5;    // one choice from this many or fewer shows as chips; more as a list (select)
const plain = (html) => String(html).replace(/<[^>]*>/g, '').replace(/\s+/g, ' ').trim();
const ERROR_ICON = '<i class="icon-slot q-error-icon" data-icon="warning" aria-hidden="true"></i>';   // the shared icon set (icons.js)
export const errorHtml = (message, safe) => (message ? `${ERROR_ICON}<span>${safe(message)}</span>` : '');

// One question answered by chips. type 'radio' = one choice, 'checkbox' = several (max caps it).
export function chipGroup({name, legend, items = [], chosen = [], type = 'checkbox', max = 0, safe, id = '', helper = '', error = '', empty = '', extraClass = '', attrs = '', errorFor = name, dropdown = false}) {
  const gid = id || `q-${name}`;
  const selected = items.filter(x => chosen.includes(x.value));
  const picked = selected.length;
  const capped = type === 'checkbox' && max > 0;
  const areas = extraClass === 'area-picker';
  const anyArea = areas && items[0]?.value === 'Any';
  const choices = anyArea ? items.slice(1) : items;
  const search = areas ? choices.length > 1 : items.length >= SEARCH_FROM;
  const zoneSizes = new Map();
  if (anyArea) for (const item of choices) zoneSizes.set(item.zone, (zoneSizes.get(item.zone) || 0) + 1);
  function heading(zone) {
    if (!anyArea) return `<strong class="area-zone">${safe(zone)}</strong>`;
    return `<button type="button" class="area-zone" data-zone-all="${safe(zone)}" aria-pressed="false">
      <span>${safe(zone)}</span><span data-zone-count>All ${zoneSizes.get(zone)}</span></button>`;
  }
  const describe = [helper ? `${gid}-help` : '', capped ? `${gid}-count` : '', `${gid}-err`].filter(Boolean).join(' ');
  const compact = dropdown && items.length > 0;
  const selection = choiceText(selected.map(x => x.label),anyArea);
  const group = `<fieldset class="chip-group${capped ? ' limit-group' : ''}${type === 'radio' ? ' is-single' : ''}${extraClass ? ' ' + extraClass : ''}" id="${safe(gid)}" data-question data-chip-kind="${type}"${capped ? ` data-limit="${max}" data-limit-name="${safe(name)}"` : ''} ${attrs}>
    <legend class="q-label${compact ? ' visually-hidden' : ''}">${legend}</legend>
    ${helper ? `<p class="q-help" id="${safe(gid)}-help">${helper}</p>` : ''}
    ${items.length ? `${capped ? `<p class="limit-count" id="${safe(gid)}-count" aria-live="polite">${anyArea && chosen.includes('Any') ? 'Citywide' : countText(picked, max)}</p>` : ''}
    ${anyArea ? `<label class="area-any"><input type="checkbox" name="${safe(name)}" value="Any" data-area-any ${chosen.includes('Any')?'checked':''}><span class="chip-text">Any</span></label>` : ''}
    ${search ? `<div class="chip-search"><input type="search" class="chip-filter" data-chip-filter autocomplete="off" enterkeyhint="search" placeholder="${areas ? 'Areas, zones, landmarks' : 'Type to filter'}" aria-label="Filter: ${safe(plain(legend))}" aria-controls="${safe(gid)}-list"></div>` : ''}
    <div class="chip-wrap limit-chips" id="${safe(gid)}-list">${choices.map((x,i) => {
      const on = chosen.includes(x.value);
      const meta = areas ? ` data-zone="${safe(x.zone || '')}" data-label="${safe(x.label)}" data-landmark="${safe(x.hint || '')}"` : '';
      return `${x.group && x.group!==choices[i-1]?.group ? heading(x.group) : ''}<label class="chip-option limit-chip${on ? ' is-selected' : ''}"${meta}><input type="${type}" name="${safe(name)}" value="${safe(x.value)}" ${on ? 'checked' : ''} aria-describedby="${safe(describe)}"><span class="chip-text">${safe(x.label)}</span>${x.hint?`<small>${safe(x.hint)}</small>`:''}</label>`;
    }).join('')}</div>
    ${search ? '<p class="chip-none hint" data-chip-none hidden>Nothing matches. Clear the filter to see every option.</p>' : ''}
    ${capped ? `<p class="limit-note" id="${safe(gid)}-note" role="status" aria-live="polite"></p>` : ''}` : `<p class="hint limit-empty">${empty}</p>`}
    <p class="q-error" id="${safe(gid)}-err" aria-live="polite"${error ? ` data-error-for="${safe(errorFor)}" role="alert"` : ''}>${errorHtml(error, safe)}</p>
  </fieldset>`;
  if (!compact) return group;
  return `<details class="choice-dropdown has-chevron" ${error ? 'open' : ''}>
    <summary><span class="q-label">${legend}</span>
      <span class="choice-value" data-choice-value aria-live="polite">${safe(selection || 'Choose…')}</span>
    </summary>
    ${group}
  </details>`;
}

// Reuse the same checkbox names for drafts, validation and form submission.
export function foodDropdown({name, legend, options, value, ...rest}) {
  const chosen = Array.isArray(value) ? value : value ? [value] : [];
  const choices = options.includes('Any') ? ['Any', ...options.filter(v => v !== 'Any')] : options;
  const items = choices.map(v => ({value:v, label:v}));
  return chipGroup({name, legend, items, chosen, dropdown:true, ...rest});
}

// Run before a form records its draft. One explicit choice replaces Any and vice versa.
export function exclusiveAny(event) {
  const box = event.target;
  if (!box?.checked || !/^(s__)?(budget|cuisine|neighbourhoods)$/.test(box.name)) return;
  for (const peer of box.form.querySelectorAll(`input[name="${box.name}"]:checked`)) {
    if (peer !== box && (box.value === 'Any' || peer.value === 'Any')) {
      peer.checked = false;
      peer.closest('label')?.classList.remove('is-selected');
    }
  }
}

// "Choose up to N" (kept for its callers): a capped checkbox chip group.
export function limitGroup({name, legend, items, chosen = [], max = 3, safe, id = '', empty = '', helper = ''}) {
  return chipGroup({name, legend, items, chosen, max, safe, id: id || `limit-${name}`, empty, helper, type: 'checkbox'});
}

// A number with − / + buttons and its unit. `extra` (e.g. feet/inches) sits under it.
export function stepper({name, label, value, min = '', max = '', unit = '', safe, id = '', attrs = '', extra = '', helper = '', error = '', wrapAttrs = '', errorFor = name}) {
  const fid = id || `q-${name}`;
  return `<label class="field-cell stepper-field" data-question ${wrapAttrs}>
    <span class="field-label q-label">${safe(label)}</span>
    <span class="stepper" data-stepper>
      <button type="button" class="stepper-btn" data-step="-1" aria-label="Less ${safe(label)}" tabindex="-1">−</button>
      <input type="number" inputmode="numeric" name="${safe(name)}" id="${safe(fid)}" value="${safe(value ?? '')}" min="${safe(min)}" max="${safe(max)}" step="1" ${attrs} aria-describedby="${safe(fid)}-err${helper ? ` ${safe(fid)}-help` : ''}">
      ${unit ? `<span class="stepper-unit" aria-hidden="true">${safe(unit)}</span>` : ''}
      <button type="button" class="stepper-btn" data-step="1" aria-label="More ${safe(label)}" tabindex="-1">+</button>
    </span>
    <span class="sr-only stepper-live" aria-live="polite" data-stepper-live></span>
    ${extra}
    ${helper ? `<small class="hint q-help" id="${safe(fid)}-help">${helper}</small>` : ''}
    <span class="q-error" id="${safe(fid)}-err" aria-live="polite"${error ? ` data-error-for="${safe(errorFor)}" role="alert"` : ''}>${errorHtml(error, safe)}</span>
  </label>`;
}

export const answeredText = (n, total) => `${n} of ${total} answered`;

// A titled section card. tag 'details' makes it collapsible (summary = the header).
export function sectionCard({id = '', title, helper = '', body, answered = null, total = null, safe, tag = 'section', open = false, attrs = '', eyebrow = ''}) {
  const count = total ? `<span class="form-section-count" data-section-count aria-live="polite">${answeredText(answered || 0, total)}</span>` : '<span class="form-section-count" data-section-count aria-live="polite"></span>';
  const head = `${eyebrow ? `<span class="form-eyebrow">${safe(eyebrow)}</span>` : ''}<span class="form-section-title"${id ? ` id="${safe(id)}-title"` : ''}>${title}</span>${count}`;
  if (tag === 'details') {
    return `<details class="form-section"${id ? ` id="${safe(id)}"` : ''} data-form-section ${open ? 'open' : ''} ${attrs}><summary class="form-section-head">${head}</summary>
      ${helper ? `<p class="form-section-helper">${helper}</p>` : ''}<div class="form-section-body">${body}</div></details>`;
  }
  return `<section class="form-section"${id ? ` id="${safe(id)}" aria-labelledby="${safe(id)}-title"` : ''} data-form-section ${attrs}><div class="form-section-head">${head}</div>
    ${helper ? `<p class="form-section-helper">${helper}</p>` : ''}<div class="form-section-body">${body}</div></section>`;
}

export function progressBar({answered, total, safe = String, label = 'Your answers', text = true}) {
  const p = total ? Math.min(1, answered / total) : 0;
  return `<div class="form-progress" data-form-progress>
    ${text ? `<p class="form-progress-text"><span>${safe(label)}</span> <strong data-progress-text>${answeredText(answered, total)}</strong></p>` : ''}
    <div class="form-progress-track" role="progressbar" aria-label="${safe(label)}" aria-valuemin="0" aria-valuemax="${total}" aria-valuenow="${answered}" aria-valuetext="${answeredText(answered, total)}"><span class="form-progress-fill" style="--p:${p.toFixed(3)}"></span></div>
  </div>`;
}

// ── live behaviour ──────────────────────────────────────────────────────────────────────────

// Wire every limit group inside root (idempotent per render).
export function bindLimits(root) {
  root.querySelectorAll('fieldset.limit-group[data-limit]').forEach((group) => {
    if (group.dataset?.limitBound) return;
    if (group.dataset) group.dataset.limitBound = '1';
    const max = Number(group.dataset.limit), name = group.dataset.limitName;
    const boxes = () => [...group.querySelectorAll(`input[name="${name}"]`)];
    const count = group.querySelector('.limit-count'), note = group.querySelector('.limit-note');
    const any = group.querySelector('[data-area-any]');
    const zones = new Map();
    if (any) group.querySelectorAll('[data-zone-all]').forEach(toggle => {
      const members = boxes().filter(b => b.closest('label').dataset.zone === toggle.dataset.zoneAll);
      zones.set(toggle, members);
      toggle.addEventListener('click', () => {
        const add = !members.every(b => b.checked);
        const outside = boxes().filter(b => b !== any && b.checked && !members.includes(b)).length;
        if (add && outside + members.length > max) {
          note.textContent = 'Up to ' + max + ' areas. Pick individual areas or clear a selection.';
          return;
        }
        any.checked = false;
        for (const box of members) box.checked = add;
        members[0].dispatchEvent(new Event('change', {bubbles:true}));
      });
    });
    const sync = () => {
      const n = boxes().filter(b => b.checked).length;
      if (count) count.textContent = any?.checked ? 'Citywide' : countText(n, max);
      group.classList.toggle('is-full', n >= max);
      for (const [toggle, members] of zones) {
        const picked = members.filter(b => b.checked).length;
        toggle.setAttribute('aria-pressed', picked === members.length ? 'true' : picked ? 'mixed' : 'false');
        toggle.querySelector('[data-zone-count]').textContent = picked ? picked + '/' + members.length : 'All ' + members.length;
      }
    };
    group.addEventListener('change', (e) => {
      if (e.target.name !== name) return;
      if (e.target.checked && boxes().filter((b) => b.checked).length > max) {
        e.target.checked = false;
        if (note) { note.textContent = limitText(max); note.classList.remove('is-shown'); void note.offsetWidth; note.classList.add('is-shown'); }
      } else if (note) note.textContent = '';
      sync();
    });
    group._limitSync = sync;
    sync();
  });
}

// Is one question answered? (a ticked box, a chosen option, a typed value; hidden/disabled = not asked)
export function questionAnswered(q) {
  const inputs = [...q.querySelectorAll('input[name],select[name],textarea[name]')].filter((el) => !el.disabled && el.type !== 'hidden');
  return inputs.some((el) => (el.type === 'checkbox' || el.type === 'radio' ? el.checked : String(el.value ?? '').trim() !== ''));
}
export function asked(q) { return !q.hidden && !q.closest('[hidden]') && [...q.querySelectorAll('input[name],select[name],textarea[name]')].some((el) => !el.disabled); }

// Re-count "x of y answered" per section and the overall bar (when it counts live).
function choiceText(labels, compact) {
  return compact && labels.length>1 ? labels[0]+' +'+(labels.length-1) : labels.join(', ');
}

export function refreshCounts(form) {
  if (!form) return;
  form.querySelectorAll('details.choice-dropdown').forEach(dropdown => {
    const labels = [...dropdown.querySelectorAll('input:checked')].map(box => (box.closest('label').querySelector('.chip-text') || box.closest('label')).textContent.trim());
    const summary = dropdown.querySelector('[data-choice-value]');
    const value = choiceText(labels,dropdown.querySelector('[data-area-any]')) || 'Choose…';
    if (summary.textContent !== value) summary.textContent = value;
  });
  let all = 0, done = 0;
  form.querySelectorAll('[data-form-section]').forEach((section) => {
    const qs = [...section.querySelectorAll('[data-question]')].filter((q) => q.closest('[data-form-section]') === section && asked(q));
    const n = qs.filter(questionAnswered).length;
    const out = section.querySelector('[data-section-count]');
    if (out && qs.length && !section.hasAttribute('data-count-static')) out.textContent = form.id==='signup-stats-modern' ? n+'/'+qs.length : answeredText(n, qs.length);
    section.classList.toggle('is-complete', !!qs.length && n === qs.length);
    if (!section.hasAttribute('data-count-skip')) { all += qs.length; done += n; }
  });
  const bar = form.querySelector('[data-form-progress][data-live]');
  if (bar && all) {
    const text = bar.querySelector('[data-progress-text]'); if (text) text.textContent = answeredText(done, all);
    const track = bar.querySelector('[role=progressbar]');
    track?.setAttribute('aria-valuenow', String(done)); track?.setAttribute('aria-valuemax', String(all)); track?.setAttribute('aria-valuetext', answeredText(done, all));
    bar.querySelector('.form-progress-fill')?.style.setProperty('--p', (done / all).toFixed(3));
  }
  form.querySelectorAll('fieldset.limit-group').forEach((g) => g._limitSync?.());
}

// Filtering areas changes visibility only. Checked values stay in the form.
export function bindFilters(root) {
  root.querySelectorAll('[data-chip-filter]').forEach((box) => {
    if (box.dataset.filterBound) return; box.dataset.filterBound = '1';
    const group = box.closest('.chip-group');
    const areas = [...group.querySelectorAll('.chip-option[data-zone]')].map(chip => chip.dataset);
    const apply = () => {
      const q = box.value.trim().toLocaleLowerCase();
      const match = areas.length ? areaFilter(q, areas) : null;
      if (match) group.querySelector('.chip-wrap').scrollTop = 0;
      let shown = 0;
      group.querySelectorAll('.chip-option').forEach((chip) => {
        const input = chip.querySelector('input');
        const hit = match ? match(chip.dataset) : !q || chip.textContent.toLocaleLowerCase().includes(q) || input?.checked || input?.value === 'Any';
        chip.hidden = !hit; if (hit) shown++;
      });
      group.querySelectorAll('.area-zone').forEach(heading => {
        let item=heading.nextElementSibling;
        while (item?.hidden && !item.classList.contains('area-zone')) item=item.nextElementSibling;
        heading.hidden=!item || item.classList.contains('area-zone');
        if (heading.hasAttribute('data-zone-all')) {
          const members = areas.filter(p => p.zone === heading.dataset.zoneAll);
          heading.hidden = !members.every(match);
        }
      });
      const none = group.querySelector('[data-chip-none]'); if (none) none.hidden = shown > 0;
    };
    box.addEventListener('input', apply);
    box.addEventListener('keydown', (e) => { if (e.key === 'Enter') e.preventDefault(); });   // never submits the form
  });
}

// Wire a form built with the kit. Safe to call once per render.
export function bindFormKit(form) {
  if (!form || form.dataset.kitBound) return;
  form.dataset.kitBound = '1';
  form.addEventListener('change', exclusiveAny, true);
  // If closing a longer menu above shifts the next control off screen, bring
  // the newly opened question back below the fixed header.
  form.addEventListener('toggle', event => {
    const dropdown = event.target;
    if (dropdown.matches?.('details.choice-dropdown[open]') && dropdown.getBoundingClientRect().top < 80)
      dropdown.querySelector('summary').scrollIntoView({block:'start'});
  }, true);
  form.addEventListener('keydown', event => {
    const dropdown = event.target.closest?.('details.choice-dropdown[open]');
    if (event.key !== 'Escape' || !dropdown) return;
    event.stopPropagation();
    dropdown.open = false;
    dropdown.querySelector('summary').focus();
  });
  bindLimits(form);
  bindFilters(form);
  // One-choice chips: tapping the chosen one again clears the answer.
  form.querySelectorAll('.chip-group.is-single').forEach((group) => {
    let was = null;
    group.addEventListener('pointerdown', (e) => { const input = e.target.closest('label')?.querySelector('input[type=radio]'); was = input && input.checked ? input : null; });
    group.addEventListener('click', (e) => {
      const input = e.target.closest('label')?.querySelector('input[type=radio]');
      if (input && was === input && e.target === input) { input.checked = false; was = null; input.dispatchEvent(new Event('change', {bubbles: true})); }
    });
  });
  // − / + steppers: stay within min/max; an empty field starts from the middle of its range. A key that can do
  // nothing (at a bound, or a locked field) is disabled, never a silent no-op; the value attribute follows the value.
  form.querySelectorAll('[data-stepper]').forEach((wrap) => {
    const input = wrap.querySelector('input');
    const keys = [...wrap.querySelectorAll('[data-step]')];
    const bounds = () => [input.min === '' ? -Infinity : Number(input.min), input.max === '' ? Infinity : Number(input.max)];
    const sync = () => {
      const [lo, hi] = bounds(), n = Number(input.value), blank = input.value === '';
      keys.forEach((k) => { k.disabled = input.disabled || input.readOnly || (!blank && (Number(k.dataset.step) < 0 ? n <= lo : n >= hi)); });
    };
    keys.forEach((btn) => btn.addEventListener('click', (e) => {
      e.preventDefault();
      if (btn.disabled || input.disabled || input.readOnly) return;
      const [lo, hi] = bounds();
      const start = input.value === '' ? (Number.isFinite(lo) && Number.isFinite(hi) ? Math.round((lo + hi) / 2) : Number.isFinite(lo) ? lo : 0) : Number(input.value);
      const next = Math.min(hi, Math.max(lo, (Number.isFinite(start) ? start : 0) + (input.value === '' ? 0 : Number(btn.dataset.step))));
      input.value = String(next); input.setAttribute('value', String(next));
      input.dispatchEvent(new Event('input', {bubbles: true}));
      input.dispatchEvent(new Event('change', {bubbles: true}));
      const live = wrap.parentElement?.querySelector('[data-stepper-live]');   // screen readers hear the new value
      if (live) live.textContent = `${wrap.closest('[data-question]')?.querySelector('.q-label')?.textContent || ''} ${next}${wrap.querySelector('.stepper-unit') ? ' ' + wrap.querySelector('.stepper-unit').textContent : ''}`.trim();
      sync();
    }));
    input.addEventListener('input', sync);
    sync();
  });
  // Selected marks on chips (also for older WebViews without :has()).
  const mark = () => form.querySelectorAll('.chip-option').forEach((chip) => chip.classList.toggle('is-selected', !!chip.querySelector('input')?.checked));
  const update = () => { mark(); refreshCounts(form); };
  form.addEventListener('change', update);
  form.addEventListener('input', (e) => { if (e.target.matches?.('input[type=number],input[type=text],textarea,select')) refreshCounts(form); });
  // Save: a loading state on the button until the screen re-renders with the result.
  form.addEventListener('submit', () => {
    const save = form.querySelector('[data-savebar] button[type=submit]');
    if (!save) return;
    save.classList.add('is-saving'); save.setAttribute('aria-busy', 'true');
    // A blocked save (a required field missing) never re-renders: the button comes back by itself.
    setTimeout(() => { if (save.isConnected) { save.classList.remove('is-saving'); save.removeAttribute('aria-busy'); } }, 6000);
  });
  form.addEventListener('invalid', (event) => {
    // Reveal the invalid field before native validation tries to focus it.
    for (let d = event.target.closest('details'); d && form.contains(d); d = d.parentElement.closest('details')) d.open = true;
    const save = form.querySelector('[data-savebar] .is-saving'); save?.classList.remove('is-saving'); save?.removeAttribute('aria-busy'); }, true);
  update();
}
