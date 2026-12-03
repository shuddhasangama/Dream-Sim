'use strict';
// Access audit (owner, 2 Dec 12:17): plain sentences instead of raw codes, "Changes only" by default so page
// views do not bury real actions, repeated views grouped, filters kept in the address, one row's detail in a
// side panel (masked target, reason preview, before -> after), CSV export. Data: GET /api/audit (+ /<id>,
// /api/audit-export). Loaded after dashboard.js; uses its globals (el, iel, api, toast, fail, countUp, writeURL).
(function () {
  const state = {type: 'changes', views: false, person: '', member: '', from: '', to: '', page: 1};

  function fromURL() {
    const u = new URLSearchParams(location.search);
    state.type = u.get('atype') || 'changes';
    state.views = u.get('aviews') === '1';
    state.person = (u.get('aperson') || '').slice(0, 120);
    state.member = (u.get('amember') || '').slice(0, 128);
    state.from = (u.get('afrom') || '').slice(0, 10);
    state.to = (u.get('ato') || '').slice(0, 10);
    state.page = Math.max(1, parseInt(u.get('ap') || '1', 10) || 1);
  }

  // dashboard.js stateParams() calls this so the audit filters stay in the address (Back/Refresh keep them).
  function params(o) {
    if (state.type !== 'changes') o.atype = state.type;
    if (state.views) o.aviews = '1';
    if (state.person) o.aperson = state.person;
    if (state.member) o.amember = state.member;
    if (state.from) o.afrom = state.from;
    if (state.to) o.ato = state.to;
    if (state.page > 1) o.ap = String(state.page);
  }

  function query() {
    const q = {type: state.type, page: String(state.page)};
    if (state.views) q.views = '1';
    if (state.person) q.person = state.person;
    if (state.member) q.member = state.member;
    if (state.from) q.from = state.from;
    if (state.to) q.to = state.to;
    return new URLSearchParams(q).toString();
  }

  function chips(summary) {
    summary = summary || {};   // an older or partial answer: show "—", never throw (every-page check)
    const box = el('div', undefined, 'audit-chips');
    box.setAttribute('role', 'list');
    for (const [key, label] of [['changes_today', 'Changes today'], ['signins_today', 'Sign-ins today'], ['exports_week', 'Exports this week']]) {
      const chip = el('span', undefined, 'audit-chip');
      chip.setAttribute('role', 'listitem');
      chip.append(typeof summary[key] === 'number' ? countUp(el('strong'), summary[key]) : el('strong', '—'), el('span', ' ' + label));
      box.append(chip);
    }
    return box;
  }

  function filters(data, reload) {
    const form = el('form', undefined, 'audit-filters');
    form.setAttribute('aria-label', 'Filter the access audit');
    const field = (label, control) => { const l = el('label', undefined, 'audit-field'); l.append(el('span', label), control); return l; };
    const type = el('select'); type.name = 'type';
    for (const t of data.types) { const o = el('option', t.label); o.value = t.key; o.selected = t.key === state.type; type.append(o); }
    const person = el('select'); person.name = 'person';
    const anyone = el('option', 'Everyone'); anyone.value = ''; person.append(anyone);
    for (const p of data.people || []) { const o = el('option', p); o.value = p; o.selected = p.toLowerCase() === state.person.toLowerCase(); person.append(o); }
    const member = el('input'); member.name = 'member'; member.value = state.member; member.placeholder = 'Member id'; member.maxLength = 128; member.autocomplete = 'off';
    const from = el('input'); from.type = 'date'; from.name = 'from'; from.value = state.from;
    const to = el('input'); to.type = 'date'; to.name = 'to'; to.value = state.to;
    const views = el('input'); views.type = 'checkbox'; views.name = 'views'; views.checked = state.views;
    const viewsLabel = el('label', undefined, 'audit-toggle'); viewsLabel.append(views, el('span', ' Include page views'));
    const clear = el('button', 'Clear filters', 'quiet'); clear.type = 'button';
    form.append(field('Type', type), field('Person', person), field('Member', member), field('From', from), field('To', to), viewsLabel, clear);
    const apply = () => { state.type = type.value; state.person = person.value; state.member = member.value.trim(); state.from = from.value; state.to = to.value; state.views = views.checked; state.page = 1; reload(); };
    for (const c of [type, person, from, to, views]) c.addEventListener('change', apply);
    member.addEventListener('change', apply);
    form.addEventListener('submit', (e) => { e.preventDefault(); apply(); });
    clear.addEventListener('click', () => { Object.assign(state, {type: 'changes', views: false, person: '', member: '', from: '', to: '', page: 1}); reload(); });
    return form;
  }

  function closePanel() { document.querySelector('.audit-detail')?.remove(); }

  async function openDetail(id, opener) {
    closePanel();
    const panel = el('aside', undefined, 'audit-detail');
    panel.setAttribute('role', 'dialog');
    panel.setAttribute('aria-label', 'Audit entry');
    panel.setAttribute('aria-busy', 'true');
    // dec3 item 5: a skeleton while the entry loads, never "Loading…" text.
    const sk = el('div', undefined, 'panel-skeleton'); sk.setAttribute('aria-hidden', 'true');
    for (const w of ['w40', 'w90', 'w75', 'w90', 'w60']) sk.append(el('div', undefined, 'skeleton ' + w));
    panel.append(sk);
    document.body.append(panel);
    try {
      const d = await api('/api/audit/' + encodeURIComponent(id));
      panel.removeAttribute('aria-busy');
      panel.replaceChildren();
      const close = iel('button', 'back', 'Close', 'quiet'); close.type = 'button';
      close.addEventListener('click', () => { closePanel(); opener?.focus(); });
      const h = el('h2', d.text); h.tabIndex = -1;
      const dl = el('dl', undefined, 'audit-fields');
      for (const [k, v] of [['Who', d.who], ['When', d.when], ['Action', d.text], ['Page', d.section], ['Member', d.target], ['Reason', d.reason], ['Before', d.before], ['After', d.after]]) dl.append(el('dt', k), el('dd', v || '—'));
      panel.append(close, h, dl, el('p', d.recorded, 'muted'));
      h.focus();
    } catch (error) { panel.removeAttribute('aria-busy'); panel.replaceChildren(el('p', error.message, 'error')); }
  }
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && document.querySelector('.audit-detail')) { e.stopPropagation(); closePanel(); } }, true);

  function table(data) {
    data.rows = data.rows || [];
    if (!data.rows.length) return el('p', state.type === 'changes' && !state.views ? 'No changes match these filters. Tick "Include page views" or choose All to see page views too.' : 'Nothing matches these filters.', 'empty');
    const wrap = el('div', undefined, 'table-wrap');
    const t = el('table', undefined, 'audit-table');
    const head = el('tr');
    for (const h of ['When (IST)', 'Admin', 'Action', 'Page']) { const th = el('th', h); th.scope = 'col'; head.append(th); }
    const thead = el('thead'); thead.append(head); t.append(thead);
    const body = el('tbody');
    const dash = (v) => (v === undefined || v === null || v === '' ? '—' : String(v));
    for (const raw of data.rows) {
      const r = {...raw, text: dash(raw.text), when: dash(raw.when), who: dash(raw.who), section: dash(raw.section), type: raw.type || 'other'};
      const tr = el('tr', undefined, 'audit-' + r.type);
      tr.dataset.type = r.type;
      const action = el('td');
      const b = el('button', r.text, 'link audit-open'); b.type = 'button';
      b.setAttribute('aria-label', `${r.text}, ${r.when}: show details`);
      b.addEventListener('click', () => openDetail(r.id, b));
      action.append(b);
      tr.append(el('td', r.when), el('td', r.who), action, el('td', r.section));
      body.append(tr);
    }
    t.append(body); wrap.append(t);
    return wrap;
  }

  function pager(data, reload) {
    if (!(data.pages > 1)) return null;                     // one page: no pager
    const nav = el('nav', undefined, 'audit-pager'); nav.setAttribute('aria-label', 'Audit pages');
    const prev = el('button', 'Previous', 'quiet'); prev.type = 'button'; prev.disabled = state.page <= 1;
    const next = el('button', 'Next', 'quiet'); next.type = 'button'; next.disabled = !data.has_more;
    prev.addEventListener('click', () => { state.page -= 1; reload(); });
    next.addEventListener('click', () => { state.page += 1; reload(); });
    nav.append(prev, el('span', `Page ${state.page} of ${data.pages}`), next);
    return nav;
  }

  function exportLink(data) {
    if (!data.can_export) return null;
    const b = iel('button', 'receipt', 'Export CSV', 'quiet audit-export'); b.type = 'button';
    b.addEventListener('click', async () => {
      b.disabled = true;
      try {
        const r = await fetch('/api/audit-export?' + query(), {credentials: 'same-origin'});
        if (!r.ok) { let m = 'Export failed.'; try { m = (await r.json()).error || m; } catch { /* not json */ } throw new Error(m); }
        const blob = await r.blob();
        const name = (r.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/)?.[1] || 'audit.csv';
        const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; document.body.append(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 1000); toast('Export downloaded');
      } catch (error) { fail(error); } finally { b.disabled = false; }
    });
    return b;
  }

  async function render() {
    const root = $('report');
    const box = el('section', undefined, 'audit-page');
    box.setAttribute('aria-busy', 'true');
    box.append(el('div', undefined, 'skeleton-line'), el('div', undefined, 'skeleton-line'), el('div', undefined, 'skeleton-line'));
    root.append(box);
    $('pagination').hidden = true;
    const reload = async () => { closePanel(); try { writeURL(); } catch { /* address is optional */ } await fill(box, reload); };
    await fill(box, reload);
  }

  async function fill(box, reload) {
    let data;
    box.setAttribute('aria-busy', 'true');
    try { data = await api('/api/audit?' + query()); data = {rows: [], types: [], people: [], summary: {}, ...data}; }   // a partial answer shows "—", never throws
    catch (error) { box.removeAttribute('aria-busy'); box.replaceChildren(el('p', error.message, 'error')); return; }
    box.removeAttribute('aria-busy');
    const top = el('div', undefined, 'audit-top');
    top.append(chips(data.summary));
    const ex = exportLink(data); if (ex) top.append(ex);
    const count = el('p', `${(data.total ?? (data.rows || []).length).toLocaleString('en-IN')} ${(data.total ?? (data.rows || []).length) === 1 ? 'entry' : 'entries'} · ${(data.types || []).find((t) => t.key === data.type)?.label || ''}${data.include_views ? ' + page views' : ''}. Repeated page views by the same person within 10 minutes are grouped.`, 'muted audit-count');
    const parts = [top, filters(data, reload), count, table(data)];
    const p = pager(data, reload); if (p) parts.push(p);
    parts.push(el('p', data.retention, 'muted audit-retention'));
    box.replaceChildren(...parts);
    $('updated').textContent = 'Updated ' + date(data.generated_at);
  }

  // The address is read when the page loads and on every readURL() (Refresh, Back/Forward) — before
  // dashboard.js writes the address again — never at render, so a re-render keeps the current filters.
  fromURL();
  window.AuditAdmin = {render, params, state, closePanel, fromURL};
})();
