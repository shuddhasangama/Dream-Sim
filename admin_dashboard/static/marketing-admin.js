'use strict';
// bgv-results "Marketing polish" (owner, 2 Dec 12:13). Loaded after dashboard.js, called from render() (one-line
// hook); uses its globals: el, iel, table, select, openCohort, exportButton, load, applyChrome, F, countUp,
// reduceMotion, page, payFilter, marketingFilter. Two sections with one-line explanations: App sign-ups (accounts)
// and Website waitlist (interest). Summary cards, compact bar charts (by city, by IST day) each with its table
// under "Show table", page filters (7/30/90 days or all, city) kept in the address, Export CSV (owner).
(function () {
  const DAY = new Intl.DateTimeFormat('en-IN', {day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC'});
  const dayLabel = (iso) => { const d = new Date(String(iso) + 'T00:00:00Z'); return Number.isNaN(d.valueOf()) ? '—' : DAY.format(d); };
  const cityName = (c) => (c === 'Not set' ? 'City not chosen yet' : c);
  const INTEGRATIONS = {'App downloads': 'Needs Play Console and App Store access.', 'Campaign attribution': 'Needs UTM links or an analytics connection.',
    'Acquisition cost': 'Needs the ad spend entered each month.', 'Brand Meadows invoice count': 'Needs the contract’s definition of a billable registration.'};

  function grow(fill, pct) {
    if (reduceMotion()) { fill.style.width = pct + '%'; return; }
    fill.style.width = '0%'; requestAnimationFrame(() => requestAnimationFrame(() => { fill.style.width = pct + '%'; }));
  }
  function cityBars(rows, key, label) {
    const top = Math.max(1, ...rows.map((r) => r[key] || 0));
    const list = el('ol', undefined, 'hbars'); list.setAttribute('aria-label', label);
    for (const r of rows.slice(0, 12)) {
      const li = el('li'); const bar = el('div', undefined, 'bar'); const fill = el('span'); bar.append(fill); grow(fill, (100 * (r[key] || 0)) / top);
      bar.setAttribute('role', 'img'); bar.setAttribute('aria-label', `${cityName(r.city)}: ${F.num(r[key])}`);
      li.append(el('span', cityName(r.city), 'hbar-label'), bar, countUp(el('strong', undefined, 'hbar-value'), r[key]));
      list.append(li);
    }
    if (rows.length > 12) list.append(el('li', `+${F.num(rows.length - 12)} more cities in the table`, 'muted'));
    return list;
  }
  function dayBars(rows, label) {
    const days = [...rows].reverse().slice(-30);                    // oldest left, the last 30 days of the range
    const top = Math.max(1, ...days.map((d) => d.registrations || 0));
    const chart = el('div', undefined, 'daybars'); chart.setAttribute('role', 'img');
    const total = days.reduce((n, d) => n + (d.registrations || 0), 0);
    chart.setAttribute('aria-label', `${label}: ${F.num(total)} in the ${days.length} days from ${dayLabel(days[0]?.day)} to ${dayLabel(days.at(-1)?.day)} (IST)`);
    for (const d of days) {
      const col = el('span', undefined, 'daybar'); col.title = `${dayLabel(d.day)}: ${F.num(d.registrations)}`;
      const fill = el('span'); col.append(fill);
      const h = (100 * (d.registrations || 0)) / top;
      if (reduceMotion()) fill.style.height = h + '%'; else { fill.style.height = '0%'; requestAnimationFrame(() => requestAnimationFrame(() => { fill.style.height = h + '%'; })); }
      chart.append(col);
    }
    const axis = el('div', undefined, 'daybars-axis'); axis.append(el('span', dayLabel(days[0]?.day)), el('span', dayLabel(days.at(-1)?.day)));
    const wrap = el('div', undefined, 'daychart'); wrap.append(chart, axis); return wrap;
  }
  function showTable(title, rows) {
    const d = el('details', undefined, 'show-table'); const s = el('summary', 'Show table'); s.setAttribute('aria-label', 'Show table: ' + title); d.append(s);
    const report = document.getElementById('report'); const before = report.children.length;
    table('', rows); d.append(...[...report.children].slice(before));
    return d;
  }
  function card(label, value, note, onClick) {
    const c = el(onClick ? 'button' : 'div', undefined, 'card mkt-card'); if (onClick) { c.type = 'button'; c.addEventListener('click', onClick); }
    c.append(el('span', label, 'metric-label'), countUp(el('strong', undefined, 'metric'), value)); if (note) c.append(el('span', note, 'note'));
    return c;
  }
  function paidModes(data) {
    const by = Object.fromEntries((data.payments || []).map((p) => [p.mode, p.users]));
    const test = Object.entries(by).filter(([m]) => m !== 'live').reduce((n, [, v]) => n + v, 0), live = by.live || 0;
    return {test, live};
  }

  window.renderMarketingPage = function (data) {
    const root = document.getElementById('report'); const w = data.waitlist || null; const sum = data.summary || {};
    // Filters: date range and city, kept in the address (?mdays=…&mcity=…).
    const form = el('form', undefined, 'filters filter-row mkt-filters'); form.setAttribute('aria-label', 'Marketing filters');
    const rangeL = el('label', undefined, 'filter-field'); rangeL.append(el('span', 'Joined'));
    const range = el('select'); range.name = 'mkt_days';
    for (const [v, t] of [['7', 'Last 7 days'], ['30', 'Last 30 days'], ['90', 'Last 90 days'], ['all', 'All time']]) { const o = el('option', t); o.value = v; o.selected = String(marketingFilter.days) === v; range.append(o); }
    rangeL.append(range);
    const cityL = el('label', undefined, 'filter-field'); cityL.append(el('span', 'City'));
    const city = el('select'); city.name = 'mkt_city';
    for (const c of ['', ...(data.city_options || [])]) { const o = el('option', c ? cityName(c) : 'All cities'); o.value = c; o.selected = c === marketingFilter.city; city.append(o); }
    cityL.append(city);
    for (const s of [range, city]) s.addEventListener('change', () => { marketingFilter = {days: range.value, city: city.value}; page = 1; load(); });
    form.addEventListener('submit', (e) => e.preventDefault()); form.append(rangeL, cityL);
    const top = el('div', undefined, 'page-actions'); top.append(form); root.append(top);
    exportButton('marketing', {days: marketingFilter.days, ...(marketingFilter.city ? {city: marketingFilter.city} : {})});const exp=root.querySelector(':scope > .export-line');if(exp)top.append(exp);
    if (data.rule) root.append(el('p', data.rule, 'rule-line muted'));
    // Summary cards.
    const modes = paidModes(data);
    const cards = el('div', undefined, 'cards mkt-cards');
    cards.append(card('App sign-ups', sum.app_signups, 'Enabled accounts'));
    cards.append(card('Waitlist people', w && !w.unavailable ? w.people : null, w && !w.unavailable ? `${F.num(w.registrations)} registrations` : 'Not available'));
    cards.append(card('Paid verifications', sum.paid_verifications, 'Members'));
    const paid = el('button', undefined, 'card mkt-card mkt-paid'); paid.type = 'button';
    paid.append(el('span', 'Members who paid', 'metric-label'), el('strong', `Test ${F.num(modes.test)} · Live ${F.num(modes.live)}`, 'metric'), el('span', 'Open Payments', 'note'));
    paid.addEventListener('click', () => { payFilter = modes.live && !modes.test ? {mode: 'live'} : {mode: 'test'}; section = 'payments'; page = 1; applyChrome(); load(); });
    cards.append(paid); root.append(cards);
    // App sign-ups (accounts).
    const app = el('section', undefined, 'card mkt-section'); app.id = 'app-signups';
    app.append(el('h2', 'App sign-ups (accounts)'), el('p', 'Members who created an account in the app, by the city they chose. One per account.', 'muted'));
    if (!(data.cities || []).length) app.append(el('p', 'No app sign-ups in this range.', 'empty'));
    else {
      app.append(cityBars(data.cities, 'registrations', 'App sign-ups by city'));
      root.append(app);
      app.append(showTable('App sign-ups by city', data.cities.map((c) => ({city: c.city, registrations: c.registrations}))));
      app.querySelectorAll('td[data-field="city"]').forEach((td) => { if (td.textContent === 'Not set') td.textContent = 'City not chosen yet'; });
    }
    if (data.by_day?.length) {
      app.append(el('h3', 'By day (IST)'), dayBars(data.by_day, 'App sign-ups by day'));
      app.append(showTable('App sign-ups by day', data.by_day.filter((d) => d.registrations).map((d) => ({day: dayLabel(d.day), sign_ups: d.registrations}))));
    }
    root.append(app);
    // Website waitlist (interest).
    const web = el('section', undefined, 'card mkt-section'); web.id = 'website-waitlist';
    web.append(el('h2', 'Website waitlist (interest)'), el('p', 'People who joined the waitlist on the website. Someone who registered twice counts once.', 'muted'));
    if (!w) web.append(el('p', 'Shown on the first page.', 'muted'));
    else if (w.unavailable) web.append(el('p', w.unavailable, 'warn-line'));
    else {
      const dup = w.duplicates ? ` (${F.num(w.duplicates)} duplicate${w.duplicates === 1 ? '' : 's'})` : '';
      web.append(el('p', `${F.num(w.registrations)} registration${w.registrations === 1 ? '' : 's'} · ${F.num(w.people)} ${w.people === 1 ? 'person' : 'people'}${dup}`, 'mkt-total'));
      if (w.test_entries) web.append(el('p', `${F.num(w.test_entries)} test entr${w.test_entries === 1 ? 'y' : 'ies'} not counted`, 'muted'));
      if (w.by_city?.length) { web.append(cityBars(w.by_city, 'people', 'Waitlist people by city')); root.append(web); web.append(showTable('Waitlist by city', w.by_city.map((c) => ({city: c.city, people: c.people, website_registrations: c.registrations})))); }
      if (w.by_day?.length) { web.append(el('h3', 'By day (IST)'), dayBars(w.by_day, 'Waitlist registrations by day')); root.append(web); web.append(showTable('Waitlist by day', w.by_day.filter((d) => d.registrations).map((d) => ({day: dayLabel(d.day), website_registrations: d.registrations})))); }
    }
    root.append(web);
    // Integrations still needed: a compact checklist.
    if (data.unavailable?.length) {
      const need = el('section', undefined, 'card mkt-section'); need.append(el('h2', 'Integrations still needed'));
      const ul = el('ul', undefined, 'checklist');
      for (const name of data.unavailable) { const li = el('li'); li.append(el('strong', name), el('span', INTEGRATIONS[name] || 'Needs a connection.', 'muted'), el('span', 'Not connected', 'chip warn')); ul.append(li); }
      need.append(ul); root.append(need);
    }
    const notes = el('div', undefined, 'notes'); for (const n of data.notes || []) notes.append(el('p', n)); root.append(notes);
  };
})();
