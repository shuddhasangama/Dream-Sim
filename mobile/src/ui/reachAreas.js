import {debounce} from './rangeSlider.js';

export function visionLine(vision, safe) {
  if (!vision) return '';
  const intent = {want:'Wants children', no:'Doesn’t want children', undecided:'Children undecided'};
  return `<details class="reach-vision"><summary><strong>Vision · ${safe(vision.plan)}</strong>
    <span>${safe(intent[vision.kids_intent] || intent.undecided)}</span></summary>
    <p class="hint">${(vision.pillars || []).map(safe).join(' · ')}</p>
    <p class="hint">Home → Vision sets future plans. Kids refers to existing children.</p>
  </details>`;
}

const count = n => `${n} ${n === 1 ? 'person' : 'people'}`;

export function areaDropdown(area, data, safe) {
  const city = ['Bangalore','BLR'].includes(data.city) ? 'Bengaluru' : data.city || 'your city';
  const names = area.selected.map(id=>area.places.find(p=>p.id===id)?.name).filter(Boolean);
  const summary = area.ignored ? `Any · ${city}` :
    names.length ? names[0] + (names.length > 1 ? ` +${names.length-1}` : '') : 'Choose date areas';
  const off = area.unavailable_names || [];
  const places = [...area.places].sort((a,b)=>a.name.localeCompare(b.name));
  return `<details class="reach-areas" data-chip="neighbourhoods">
    <summary><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="3"/></svg>
      <span><strong>Neighbourhoods</strong><small>${safe(summary)}</small></span>
      </summary>
    <form id="reach-area-form">
      ${area.unavailable ? '<p role="alert">Some areas are unavailable.</p>' : ''}
      ${places.length ? `<input type="search" placeholder="Search areas" aria-label="Search date areas">
      <label>Any · ${safe(city)}<input type="checkbox" data-area-any ${area.ignored?'checked':''}></label>` : '<p>No bookable areas yet.</p>'}
      <div class="reach-area-list">
        ${places.map(p=>`<label>${safe(p.name)}<small>${safe(p.zone||'')}</small><input type="checkbox" name="area" data-label="${safe(p.name)}" value="${safe(p.id)}" ${!area.ignored&&area.selected.includes(p.id)?'checked':''}></label>`).join('')}
        <p class="hint" data-no-results hidden>No areas found.</p>
        ${off.length ? `<details><summary>${off.length} unavailable</summary><p class="hint">${off.map(safe).join(' · ')}</p></details>` : ''}
      </div>
      <div><button type="button" data-area-cancel class="p-text-link">Cancel</button><span class="hint" data-area-count aria-live="polite"></span><button class="primary" type="submit">Apply</button></div>
    </form></details>`;
}

export function bindAreaDropdown(root, {session,run,patch,data}) {
  const drop = root.querySelector('.reach-areas');
  if (!drop) return;
  const form = drop.querySelector('form'), any = form.querySelector('[data-area-any]');
  const apply = form.querySelector('button[type=submit]'), countEl = form.querySelector('[data-area-count]');
  const boxes = [...form.querySelectorAll('input[name=area]')];
  const search = form.querySelector('input[type=search]');
  const selected = () => boxes.filter(b=>b.checked).map(b=>b.value);
  const initialTitle = drop.querySelector('summary small').textContent;
  let revision = 0;
  const preview = debounce(async (values, ticket, label) => {
    try {
      const {counts} = await session.post('/api/v1/reach/preview-areas',{selected_values:values});
      if (ticket===revision) countEl.textContent = label + ' · ' + count(counts.mutual_open);
    } catch { /* Keep the draft usable if preview is temporarily unavailable. */ }
  },250);
  function sync(changed) {
    revision++;
    preview.cancel();
    const ids = selected();
    const title = drop.querySelector('summary small');
    const place = boxes.find(b=>b.checked)?.dataset.label;
    if (changed) {
      title.textContent = any?.checked ? any.parentElement.textContent.trim() : place ?
        place + (ids.length>1 ? ' +'+(ids.length-1) : '') : 'Choose date areas';
    } else title.textContent = initialTitle;
    apply.disabled = !any?.checked && !ids.length;
    const label = any?.checked ? 'All areas' : ids.length ? `${ids.length} ${ids.length===1?'area':'areas'}` : 'Select areas';
    countEl.textContent = label;
    if (apply.disabled) return;
    if (changed) preview(any.checked ? ['Any'] : ids, revision, label);
    else if (data.counts) countEl.textContent += ' · ' + count(data.counts.mutual_open);
  }
  function filter() {
    const q = search?.value.trim().toLowerCase() || '';
    for (const box of boxes) box.parentElement.hidden = !box.parentElement.textContent.toLowerCase().includes(q);
    form.querySelector('[data-no-results]').hidden = !boxes.length || boxes.some(box=>!box.parentElement.hidden);
  }
  form.addEventListener('change', e=>{
    if (e.target.type !== 'checkbox') return;
    if (e.target === any && any.checked) boxes.forEach(b=>{ b.checked=false; });
    if (e.target !== any && e.target.checked) any.checked=false;
    sync(true); filter();
  });
  search?.addEventListener('input', filter);
  search?.addEventListener('keydown',e=>{ if(e.key==='Enter') e.preventDefault(); });
  form.querySelector('[data-area-cancel]').addEventListener('click',()=>{drop.open=false;});
  drop.addEventListener('toggle',()=>{
    if (!drop.open) { form.reset(); filter(); sync(false); }
    else {
      const bottom = root.querySelector('.p-tabbar')?.getBoundingClientRect().top || window.innerHeight;
      if (drop.getBoundingClientRect().bottom > bottom) drop.scrollIntoView({block:'start'});
    }
  });
  form.addEventListener('submit',e=>{
    e.preventDefault();
    if (apply.disabled) return;
    const values = any.checked ? ['Any'] : selected();
    if (!values.length) return;
    preview.cancel();
    run(async()=>patch(await session.post('/api/v1/reach/set-choices',{field:'neighbourhoods',selected_values:values})));
  });
  sync(false);
}
