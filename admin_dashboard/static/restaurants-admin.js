// Additive owner-only page. Shares the existing admin components, session and CSRF client.
(function () {
  let tab = 'inventory', city = 'BLR', area = '';
  const clone = value => JSON.parse(JSON.stringify(value));
  function select(options, value, change) {
    const node = el('select');
    for (const [key, label] of options) { const o = el('option', label); o.value = key; node.append(o); }
    node.value = value;
    if (change) node.addEventListener('change', () => change(node.value));
    return node;
  }
  function field(form, text, node) { const label = el('label', text); label.append(node); form.append(label); return node; }
  function input(type, value = '') { const node = el('input'); node.type = type; node.value = value; return node; }
  function button(text, run, cls = 'quiet') { const b = el('button', text, cls); b.type = 'button'; b.addEventListener('click', run); return b; }
  async function save(action, body, form) {
    const error = form.querySelector('[role="alert"]'); error.textContent = '';
    const buttons = [...form.querySelectorAll('button')]; buttons.forEach(b => b.disabled = true);
    try { const result = await api('/api/restaurants/' + action, {method: 'POST', body: JSON.stringify(body)}); renderRestaurantAdmin(result); toast('Saved'); }
    catch (e) { error.textContent = e.message; buttons.forEach(b => b.disabled = false); }
  }
  function errorLine(form) { const error = el('p', '', 'form-error'); error.setAttribute('role', 'alert'); form.append(error); }
  function checks(form, label, values, chosen) {
    const fs = el('fieldset'); fs.append(el('legend', label)); const controls = [];
    for (const [name, value] of Object.entries(values)) {
      const l = el('label', undefined, 'checkbox-row'), c = input('checkbox'); c.checked = chosen.includes(value); c.value = value;
      l.append(c, document.createTextNode(name === 'Everything' ? 'Unrestricted diet' : name)); fs.append(l); controls.push(c);
    }
    form.append(fs); return () => controls.filter(c => c.checked).map(c => c.value);
  }
  function placesPanel(u) {
    const body = el('div', undefined, 'places-usage');
    const day = u.as_of.slice(0,10), month = day.slice(0,7), hour = u.as_of.slice(0,13);
    const num = value => Number(value || 0).toLocaleString('en-IN');
    const levels = ['Normal','Monitor','Approaching limit','Limit reached'];
    const meters = el('div', undefined, 'places-meters');
    let worst = 0;
    for (const [key,label] of [['daily','Today · combined'],['search','Month · searches'],['details','Month · details']]) {
      const {used,limit,remaining} = u[key];
      const pct = limit ? used * 100 / limit : 100;
      const level = pct >= 100 ? 3 : pct >= 90 ? 2 : pct >= 70 ? 1 : 0;
      worst = Math.max(worst,level);
      const box = el('div', undefined, 'places-meter level-' + level);
      const bar = el('progress');
      bar.max = limit || 1; bar.value = limit ? Math.min(used, limit) : 1;
      bar.setAttribute('aria-label',label);
      box.append(el('strong',label),el('span',num(used) + ' / ' + num(limit) + ' · ' + num(remaining) + ' left'),bar,
        el('small',limit ? Math.floor(pct) + '% · ' + levels[level] : 'Paused'));
      meters.append(box);
    }
    body.append(el('p','All cities · ' + day + ' · ' + u.as_of.slice(11,16) + ' IST · Includes retries. Refresh report for the latest counts.', 'note'),meters);
    function grid(headers, rows) {
      const wrap = el('div',undefined,'places-grid'), t = el('table'), head = t.createTHead().insertRow();
      headers.forEach(label => {const h=el('th',label); h.scope='col'; head.append(h);});
      const tbody=t.createTBody();
      for (const row of rows) {
        const tr=tbody.insertRow();
        row.forEach((v,i)=>{const cell=el(i?'td':'th',i?num(v):v); if(!i)cell.scope='row';tr.append(cell);});
      }
      wrap.append(t);
      return wrap;
    }
    function row(label, r={}) {
      return [label,r.search,r.details,r.unknown,r.total ?? ((r.search||0)+(r.details||0))];
    }
    const headers = ['Period','Searches','Details','Unclassified','Total'];
    body.append(grid(headers,[row('Current hour',u.hours[hour]), row('Today',u.days[day]),
      row('This week · Mon–Sun',u.week),row('This month',u.months[month])]));
    body.append(el('p','Unclassified attempts predate separate counters. Limits reset at midnight IST, daily or on the first of the month. Google billing may differ.', 'note'));
    body.append(el('h3','Usage archive'));
    const filters=el('div',undefined,'filters'), history=el('div');
    const months=Object.keys(u.months).sort().reverse();
    const monthSelect=select(months.map(m=>[m,m]),month,()=>renderHistory());
    const daySelect=select([],day,()=>renderHour());
    field(filters,'Month',monthSelect);
    field(filters,'Day',daySelect);
    const yearly={};
    for(const m of months) {
      const y=m.slice(0,4), item=yearly[y] ||= {};
      for(const k of Object.keys(u.months[m])) item[k]=(item[k]||0)+u.months[m][k];
    }
    const all=el('details'), hourView=el('div');
    all.append(el('summary','All months and years'),grid(headers,months.map(m=>row(m,u.months[m]))),
      grid(headers,Object.keys(yearly).sort().reverse().map(y=>row(y,yearly[y]))));
    body.append(all,filters,history,hourView);
    function renderHistory() {
      const m=monthSelect.value, r=u.months[m];
      const days=Object.keys(u.days).filter(d=>d.startsWith(m)).sort().reverse();
      daySelect.replaceChildren();
      days.forEach(d=>{const o=el('option',d);o.value=d;daySelect.append(o);});
      history.replaceChildren(el('p',m + ' · ' + num(r.blocked) + ' blocked by limits · ' +
        num(r.provider_error) + ' provider errors · ' + num(r.empty) + ' empty searches · ' +
        num(r.invalid_input) + ' input or setup errors','note'),
        grid(['Day',...headers.slice(1),'Blocked','Errors','Empty','Input'],days.map(d=>{
          const s=u.days[d];return [...row(d,s),s.blocked,s.provider_error,s.empty,s.invalid_input];
        })));
      renderHour();
    }
    function renderHour() {
      const d=daySelect.value;
      const keys=Object.keys(u.hours).filter(h=>h.startsWith(d)).sort();
      hourView.replaceChildren(el('h3','Hourly activity · ' + d + ' IST'));
      if (keys.length) hourView.append(grid(['Hour','Searches','Details','Total'], keys.map(h=>{
        const r=u.hours[h]; return [h.slice(11)+':00',r.search,r.details,r.search+r.details];
      })));
      hourView.append(el('p', d < u.hourly_from ? 'Hourly history has expired. Daily totals are retained.' :
        'Only recorded hours appear. Hourly detail covers the last 90 days. Blocked requests do not count as Google attempts.', 'note'));
    }
    renderHistory();
    return explainer('Google Places usage', body, u.daily.limit ? levels[worst] + ' · ' + num(u.daily.remaining) + ' left today' : 'Paused');
  }
  window.renderRestaurantAdmin = function (data) {
    const root = $('report'); root.replaceChildren(); $('pagination').hidden = true; $('updated').textContent = 'Updated ' + date(data.generated_at);
    const current = data.cities.find(c => c.code === city) || data.cities[0]; city = current.code;
    root.append(explainer('How date bookings work', el('p', 'For Google suggestions, both members agree on the same restaurant and book directly. For team-managed tables, one unit is one table for two. Either member selects for the couple; the team then confirms with the restaurant. Published options are offered first-come-first-served. No automatic holds, releases, deposits or refunds run here. Closed dates remain allocated for manual follow-up.')));
    root.append(el('p', 'Service mode: ' + data.mode + ' · Rules apply to new selections. Existing selections keep their saved details.', 'note'));
    if (data.places_usage) root.append(placesPanel(data.places_usage));
    else if (data.places_attempts_today || data.mode.includes('suggest')) {
      root.append(el('p', 'Google Places requests today (IST) · ' + (data.places_attempts_today || 0) +
        '. Members book suggestions themselves. Only admin tables need confirmation here.', 'note'));
    }
    const filter = el('div', undefined, 'filters');
    filter.append(select(data.cities.map(c => [c.code, c.name]), city, v => { city = v; area = ''; renderRestaurantAdmin(data); }),
      select([['', 'All neighbourhoods'], ...current.neighbourhoods.map(p => [p.id, p.name])], area, v => { area = v; renderRestaurantAdmin(data); }));
    root.append(filter);
    const tabs = el('div', undefined, 'filters');
    for (const [key, name] of [['inventory', 'Restaurants & slots'], ['rules', 'Rules & priorities'], ['queue', 'Booking queue'], ['history', 'History']])
      tabs.append(button(name, () => { tab = key; renderRestaurantAdmin(data); }, tab === key ? 'primary' : 'quiet'));
    root.append(tabs);
    if (tab === 'rules') { rules(root, data, current); return; }
    if (tab === 'queue') { queue(root, data); return; }
    if (tab === 'history') {
      root.append(el('p', 'Latest 50 changes across cities. Each entry retains the saved values.', 'note'));
      for (const h of data.history) { const d = el('details', undefined, 'card'); d.append(el('summary', date(h.created_at) + ' · ' + h.scope_id + ' · v' + h.revision), el('p', 'Changed by ' + h.created_by), el('pre', JSON.stringify(JSON.parse(h.payload_json), null, 2))); root.append(d); }
      return;
    }
    const editor = el('div'); root.append(button('Add restaurant option', () => edit(editor, data, current)), editor);
    const slots = data.slots.filter(s => s.city === city && (!area || s.neighbourhood === area)).sort((a, b) => a.date_time.localeCompare(b.date_time));
    if (!slots.length) root.append(emptyState('No restaurant options in this area yet. Add one above.'));
    for (const s of slots) {
      const c = el('article', undefined, 'card');
      c.append(el('h3', s.name), el('p', s.date_time.replace('T', ' · ') + ' IST · ' + s.meal_slot),
        el('p', `${s.status} · ${s.capacity - s.allocated} available / ${s.capacity} tables · ₹${s.estimate_minor / 100} estimated per person`),
        button('Edit', () => edit(editor, data, current, s)), button('Copy to a new slot', () => edit(editor, data, current, {...s, id: '', revision: 0, allocated: 0, status: 'draft'})));
      root.append(c);
    }
  };
  function edit(box, data, current, existing = {}) {
    box.replaceChildren();
    const form = el('form', undefined, 'card restaurant-editor'); form.append(el('h3', existing.id ? 'Edit restaurant option' : 'Add restaurant option'));
    const name = field(form, 'Restaurant name', input('text', existing.name)); name.maxLength = 100; name.required = true;
    const neighbourhood = field(form, 'Neighbourhood', select(current.neighbourhoods.map(p => [p.id, p.name]), existing.neighbourhood || area || current.neighbourhoods[0].id));
    const address = field(form, 'Address', input('text', existing.address)); address.maxLength = 300; address.required = true;
    const maps = field(form, 'Google Maps link (HTTPS)', input('url', existing.maps_url)); maps.required = true;
    const day = field(form, 'Date (India time)', input('date', existing.date_time?.slice(0, 10))); day.required = true;
    const meal = field(form, 'Time slot', select([['breakfast', 'Breakfast · 09:00'], ['lunch', 'Lunch · 13:00'], ['coffee', 'Coffee · 17:00'], ['dinner', 'Dinner · 19:30']], existing.meal_slot || 'lunch'));
    const cuisines = checks(form, 'Cuisines served', data.cuisines, existing.cuisines || []);
    const diets = checks(form, 'Dietary needs the restaurant can accommodate', data.diets, existing.diets || []);
    const estimate = field(form, 'Estimated food spend per person (₹, including applicable charges)', input('number', existing.estimate_minor ? existing.estimate_minor / 100 : '')); estimate.min = '0.01'; estimate.step = '0.01'; estimate.required = true;
    const capacity = field(form, 'Tables for two available to DhaShu', input('number', existing.capacity || 1)); capacity.min = String(Math.max(1, existing.allocated || 0)); capacity.max = '1000';
    const rank = field(form, 'Restaurant priority (lower first)', input('number', existing.priority ?? 10)); rank.min = '0'; rank.max = '999';
    const status = field(form, 'Visibility', select([['draft', 'Draft · hidden'], ['published', 'Published · selectable']], existing.status || 'draft'));
    const notes = field(form, 'Short information for members (optional)', input('text', existing.notes)); notes.maxLength = 300;
    form.append(el('p', 'Publishing offers this table for selection; it does not claim a confirmed reservation. After a selection, restaurant details are locked. Capacity cannot fall below selected tables.', 'note'));
    errorLine(form); const submit = el('button', 'Save option', 'primary'); submit.type = 'submit'; form.append(submit);
    form.addEventListener('submit', e => { e.preventDefault(); save('slot', {id: existing.id || '', revision: existing.revision || 0, city, neighbourhood: neighbourhood.value, name: name.value, address: address.value, maps_url: maps.value, date: day.value, meal_slot: meal.value, cuisines: cuisines(), diets: diets(), estimate_minor: Math.round(Number(estimate.value) * 100), capacity: Number(capacity.value), priority: Number(rank.value), status: status.value, notes: notes.value}, form); });
    box.append(form); name.focus();
  }
  function rules(root, data, current) {
    const key = city + (area ? ':' + area : ''), own = data.rules.find(r => r.id === key), inherited = data.rules.find(r => r.id === city);
    const draft = clone(own?.rules || inherited?.rules || data.defaults);
    const form = el('form', undefined, 'card');
    form.append(el('h3', (area ? current.neighbourhoods.find(p => p.id === area).name : current.name) + ' booking rules'),
      el('p', area && !own ? 'Inheriting city defaults. Saving creates an override for this neighbourhood.' : 'City, shared time and dietary suitability always apply.', 'note'));
    const grid = el('div', undefined, 'rules-grid'); form.append(grid);
    for (const [key, title] of [['neighbourhood', 'Neighbourhood'], ['budget', 'Budget'], ['cuisine', 'Cuisine']]) {
      const card = el('section', undefined, 'card'); card.append(el('h3', title)); const row = el('div', undefined, 'rules-seg');
      for (const [value, label] of [['required', 'Required'], ['optional', 'Optional'], ['off', 'Off']]) {
        const b = button(label, () => { draft[key] = value; for (const child of row.children) { const on = child.dataset.value === value; child.setAttribute('aria-checked', String(on)); } });
        b.className = 'rules-seg-btn'; b.dataset.value = value; b.setAttribute('role', 'radio'); b.setAttribute('aria-checked', String(draft[key] === value)); row.setAttribute('role', 'radiogroup'); row.setAttribute('aria-label', title); row.append(b);
      }
      card.append(row); grid.append(card);
    }
    form.append(el('p', 'Required hides mismatches. Optional shows a “different” chip. Off shows “not checked”. Dietary requirements remain mandatory.', 'note'), el('h3', 'Weekend slot priority'));
    form.append(el('p', 'Slots with suitable available restaurants come first; lower priority numbers then rank higher. Lunch defaults ahead of dinner.', 'note'));
    const priorities = el('div', undefined, 'restaurant-priorities'); form.append(priorities);
    for (const key of Object.keys(draft.priorities)) { const rank = field(priorities, key.replace('|', ' · '), input('number', draft.priorities[key])); rank.min = '0'; rank.max = '999'; rank.required = true; rank.addEventListener('input', () => draft.priorities[key] = Number(rank.value)); }
    errorLine(form); const submit = el('button', 'Save rules', 'primary'); submit.type = 'submit'; form.append(submit);
    form.addEventListener('submit', e => { e.preventDefault(); save('rules', {city, neighbourhood: area, revision: own?.revision || 0, rules: draft}, form); }); root.append(form);
  }
  function queue(root, data) {
    const demand = (data.demand || []).filter(r => r.city === city && (!area || r.preferences.some(p => (p.neighbourhoods || []).includes(area))));
    if (demand.length) root.append(el('h3', 'Awaiting a restaurant choice'));
    for (const r of demand) {
      const card = el('article', undefined, 'card'); card.append(el('h3', r.date_time.replace('T', ' · ') + ' IST'),
        el('p', r.available_options ? r.available_options + ' suitable options available · waiting for either member to select' : 'No suitable options · add restaurant availability for this date'));
      r.preferences.forEach((p, i) => {
        const a = el('a', 'View member ' + (i + 1)); a.href = '?s=users&member=' + encodeURIComponent(r.members[i]);
        card.append(a, el('p', [p.neighbourhoods, p.cuisine, p.budget, p.diet].flat().filter(Boolean).join(' · '), 'note'));
      }); root.append(card);
    }
    const rows = data.allocations.filter(r => r.option.city === city && (!area || r.option.neighbourhood === area));
    if (!rows.length && !demand.length) root.append(emptyState('No dates awaiting a restaurant in this area yet.'));
    if (rows.length) root.append(el('h3', 'Selected tables'));
    for (const r of rows) {
      const form = el('form', undefined, 'card'); form.append(el('h3', r.option.name), el('p', r.option.date_time.replace('T', ' · ') + ' IST'), el('p', 'Booking: ' + r.state + ' · Date: ' + r.date_status), el('p', 'Date reference: ' + r.id));
      for (const uid of r.members || [r.selected_by]) { const a = el('a', uid === r.selected_by ? 'View selecting member' : 'View other member'); a.href = '?s=users&member=' + encodeURIComponent(uid); form.append(a, el('br')); }
      if (r.needs_followup) form.append(el('p', 'Date closed or changed. Contact the restaurant. Capacity remains allocated; no automatic refund or release.', 'warn'));
      else if (r.state === 'selected') {
        const reference = field(form, 'Restaurant confirmation reference', input('text')); reference.required = true; reference.maxLength = 100;
        errorLine(form); const submit = el('button', 'Mark restaurant confirmed', 'primary'); submit.type = 'submit'; form.append(submit);
        form.addEventListener('submit', e => { e.preventDefault(); save('confirm', {id: r.id, revision: r.revision, reference: reference.value}, form); });
      } else form.append(el('p', 'Confirmation: ' + r.reference));
      root.append(form);
    }
  }
})();
