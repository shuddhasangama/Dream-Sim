'use strict';
// markets-admin: Admin › City readiness as ONE compact table (owner, 2 Dec 12:15). Replaces the 11 big
// cards with 6 switches and a "Save readiness" button each. Business rule unchanged: weekly matches and
// dates need Discovery + Verification + Payments + Restaurants + Support on and the city not Paused;
// pausing stops new allocations, existing dates continue (the server decides: discovery.status).
// Turning a city Live, Pausing and un-pausing ask for a confirm with a reason (optional, up to 1,000 characters);
// every other switch saves at once with a 5-second Undo. Uses dashboard.js globals (el, iel, api, toast,
// fail, date, F, countUp, reduceMotion) at call time; loaded before dashboard.js.
const MARKET_SWITCHES = [
  ['discovery', 'Discovery', 'Members here can browse REACH.'],
  ['verification', 'Verification', 'Identity and background checks work here.'],
  ['payments', 'Payments', 'Payments are ready here.'],
  ['restaurants', 'Restaurants', 'Partner restaurants set up for dates (simulation in test).'],
  ['support', 'Support', 'A support team is ready for members.'],
  ['paused', 'Paused', 'Emergency stop: no new matches or dates; existing dates continue.'],
];
const MARKET_NEEDED = ['discovery', 'verification', 'payments', 'restaurants', 'support'];
const MARKET_UNDO_REASON = 'Undo: restored the previous setting.';
let marketFilter = '';

function marketFlags(item) { const f = {}; for (const [k] of MARKET_SWITCHES) f[k] = !!item[k]; return f; }
function marketStatus(item) {
  const f = marketFlags(item);
  if (f.paused) return {state: 'paused', needs: []};
  const needs = MARKET_NEEDED.filter((k) => !f[k]);
  return {state: needs.length ? 'not_ready' : 'live', needs};
}
// Mirrors discovery.impactful: starting (Live) or stopping (Pause / un-pause) weekly matches and dates.
function marketImpact(before, after) {
  if (!!before.paused !== !!after.paused) return after.paused ? 'pause' : 'unpause';
  if (marketStatus(after).state === 'live' && marketStatus(before).state !== 'live') return 'live';
  return '';
}
function marketQuestion(kind, name) {
  return kind === 'live' ? `${name} will start weekly matches and dates. Continue?`
    : kind === 'pause' ? `Pause ${name}? No new matches or dates start; existing dates continue.`
      : `Un-pause ${name}? New matches and dates can start again.`;
}
function marketLabel(key) { return (MARKET_SWITCHES.find((s) => s[0] === key) || [key, key])[1]; }
function marketStatusText(item) {
  const s = marketStatus(item);
  return s.state === 'live' ? 'Live' : s.state === 'paused' ? 'Paused' : 'Not ready: needs ' + s.needs.map(marketLabel).join(', ');
}

function renderMarkets(data) {
  const root = $('report');
  const items = data.markets.map((m) => ({...m}));
  const wrap = el('section', undefined, 'markets-admin');
  wrap.append(el('p', 'Weekly matches and dates need Discovery, Verification, Payments, Restaurants and Support on, and the city not paused. Pausing stops new allocations; existing dates continue.', 'note'));
  // Summary chips: click to filter the table (click again for all cities).
  const summary = el('div', undefined, 'market-summary-chips');
  summary.setAttribute('role', 'group'); summary.setAttribute('aria-label', 'Filter cities by status');
  const members = items.reduce((n, m) => n + (Number(m.members) || 0), 0);
  const chips = {};
  for (const [key, label, tone] of [['live', 'Live', 'ok'], ['not_ready', 'Not ready', 'warn'], ['paused', 'Paused', 'bad']]) {
    const b = el('button', undefined, 'market-chip ' + tone); b.type = 'button'; b.dataset.filter = key;
    const count = el('strong'); b.append(el('span', label + ': '), count); chips[key] = count;
    b.setAttribute('aria-pressed', String(marketFilter === key));
    b.addEventListener('click', () => { marketFilter = marketFilter === key ? '' : key; applyFilter(); });
    summary.append(b);
  }
  const total = el('span', undefined, 'market-members-total'); total.append(el('span', 'App members across cities: '), el('strong'));
  summary.append(total); wrap.append(summary);
  const live = el('p', '', 'market-live'); live.setAttribute('role', 'status'); live.setAttribute('aria-live', 'polite'); wrap.append(live);

  const table = el('table', undefined, 'market-table');
  const head = el('tr');
  const th = (text, tip, cls) => { const cell = el('th', undefined, cls); cell.scope = 'col'; cell.append(el('span', text));
    if (tip) { const info = el('button', undefined, 'market-info'); info.type = 'button'; info.setAttribute('aria-label', `${text}: ${tip}`); info.title = tip; info.append(icon('help'));
      const bubble = el('span', tip, 'market-tip'); bubble.setAttribute('role', 'tooltip');
      info.addEventListener('click', () => { const open = cell.classList.toggle('tip-open'); info.setAttribute('aria-expanded', String(open)); });
      info.setAttribute('aria-expanded', 'false'); cell.append(info, bubble); }
    head.append(cell); };
  th('City'); th('Members', 'App accounts with sign-in on whose chosen city is this one.', 'num');
  for (const [, label, tip] of MARKET_SWITCHES) th(label, tip, 'switch-col');
  th('Status');
  const thead = el('thead'); thead.append(head); const tbody = el('tbody'); table.append(thead, tbody);
  const scroller = el('div', undefined, 'market-table-wrap'); scroller.append(table); wrap.append(scroller);   // a wide table scrolls inside itself, never the page

  const rows = new Map();
  for (const item of items) { const tr = marketRow(item, data, live, refreshSummary); rows.set(item.id, tr); tbody.append(tr); }
  function refreshSummary() {
    const counts = {live: 0, not_ready: 0, paused: 0};
    for (const item of items) counts[marketStatus(item).state] += 1;
    for (const key of Object.keys(chips)) countUp(chips[key], counts[key]);
    countUp(total.lastChild, members);
    applyFilter();
  }
  function applyFilter() {
    for (const item of items) rows.get(item.id).hidden = !!marketFilter && marketStatus(item).state !== marketFilter;
    for (const b of summary.querySelectorAll('button')) b.setAttribute('aria-pressed', String(b.dataset.filter === marketFilter));
  }
  refreshSummary();

  // Recent changes (last 20): who, when, city, before -> after, reason.
  const history = data.history || [];
  const fold = el('details', undefined, 'market-history');
  const sum = el('summary', `Recent changes (${F.num(history.length)})`); fold.append(sum);
  if (!history.length) fold.append(el('p', 'No readiness changes recorded yet.', 'empty'));
  else {
    const list = el('ol', undefined, 'market-history-list');
    for (const h of history) {
      const li = el('li');
      const what = h.changes.map((c) => `${marketLabel(c.switch)} ${c.before ? 'on' : 'off'} → ${c.after ? 'on' : 'off'}`).join(', ');
      const words = {live: 'Live', not_ready: 'Not ready', paused: 'Paused'};
      li.append(el('strong', h.city), el('span', ` · ${what || 'No switch changed'}`), el('span', ` · ${words[h.status_before]} → ${words[h.status_after]}`, 'muted'));
      li.append(el('div', `${date(h.changed_at)} · by ${h.by}${h.reason ? ' · Reason: ' + h.reason : ''}`, 'note'));
      list.append(li);
    }
    fold.append(list);
  }
  wrap.append(fold);
  root.append(wrap);
}

function marketRow(item, data, live, refreshSummary) {
  const tr = el('tr', undefined, 'market-row'); tr.dataset.code = item.id;
  const name = el('th', undefined, 'market-city'); name.scope = 'row'; name.append(el('span', item.name));
  const areas = el('button','Neighbourhoods','market-area-link');
  areas.type = 'button';
  areas.setAttribute('aria-label','Manage neighbourhoods in ' + item.name);
  areas.addEventListener('click',()=>openAreas(item,areas));
  name.append(areas);
  const members = el('td', undefined, 'num market-members'); members.dataset.label = 'Members'; countUp(members, item.members || 0);
  tr.append(name, members);
  const inputs = {};
  for (const [key, label] of MARKET_SWITCHES) {
    const td = el('td', undefined, 'switch-col'); td.dataset.label = label;
    const box = el('label', undefined, 'switch-row market-switch');
    const input = el('input'); input.type = 'checkbox'; input.setAttribute('role', 'switch'); input.name = key; input.checked = !!item[key];
    input.setAttribute('aria-label', key === 'paused' ? `${item.name} paused` : `${item.name} ${label.toLowerCase()} ready`);
    box.append(el('span', label, 'market-switch-label'), input);
    if (key === 'restaurants' && data.restaurant_simulation) box.append(el('span', 'Simulation', 'chip market-sim'));
    td.append(box); tr.append(td); inputs[key] = input;
    input.addEventListener('change', () => change(key));
  }
  const status = el('td', undefined, 'market-status'); status.dataset.label = 'Status'; tr.append(status);
  paint();

  function paint() {
    const s = marketStatus(item);
    status.replaceChildren(iel('span', s.state === 'live' ? 'success' : s.state === 'paused' ? 'pause' : 'warning', marketStatusText(item),
      'chip market-state ' + (s.state === 'live' ? 'ok' : s.state === 'paused' ? 'bad' : 'warn')));
    for (const [key] of MARKET_SWITCHES) inputs[key].checked = !!item[key];
  }
  function busy(on) {
    tr.classList.toggle('is-busy', on); on ? tr.setAttribute('aria-busy', 'true') : tr.removeAttribute('aria-busy');
    for (const input of Object.values(inputs)) input.disabled = on;
  }
  function values() { const v = {}; for (const [key] of MARKET_SWITCHES) v[key] = inputs[key].checked; return v; }
  async function save(next, reason, {undoable = true, strict = false} = {}) {   // strict: the confirm shows the error under its reason box
    const before = marketFlags(item);
    Object.assign(item, next); paint(); refreshSummary(); busy(true);              // optimistic
    try {
      const r = await api('/api/markets/readiness', {method: 'POST', body: JSON.stringify({code: item.id, values: next, ...(reason ? {reason} : {})})});
      if (r.market) Object.assign(item, marketFlags(r.market), {members: r.market.members});
      busy(false); paint(); refreshSummary();
      live.textContent = `${item.name}: ${marketStatusText(item)}.`;
      if (undoable) undoToast(`${item.name} saved`, () => save(before, MARKET_UNDO_REASON, {undoable: false}));
      else toast(strict ? `${item.name} saved` : `${item.name} restored`);
    } catch (error) {
      Object.assign(item, before); busy(false); paint(); refreshSummary();         // rolled back
      if (strict) throw error;
      fail(error);
    }
  }
  function change(key) {
    const next = values();
    const kind = marketImpact(marketFlags(item), next);
    if (!kind) { save(next); return; }
    inputs[key].checked = !!item[key];                                            // nothing changes until confirmed
    confirmRow(kind, next, key);
  }
  function confirmRow(kind, next, key) {
    document.querySelector('.market-confirm-row')?.querySelector('.market-cancel')?.click();
    const row = el('tr', undefined, 'market-confirm-row'); const td = el('td'); td.colSpan = 10;
    const box = el('div', undefined, 'refund-confirm market-confirm'); box.dataset.confirmOpen = 'true';
    box.setAttribute('role', 'group'); box.setAttribute('aria-label', 'Confirm change for ' + item.name);
    // quick-fixes bug 3: the shared reason field (optional, default prefilled, up to 1,000, error under the box).
    const field = reasonField('readiness', 'Reason (optional, kept in Recent changes)'); field.input.classList.add('market-reason');
    const reason = field.input;
    const ok = el('button', kind === 'live' ? 'Make live' : kind === 'pause' ? 'Pause city' : 'Un-pause city', kind === 'pause' ? 'danger' : ''); ok.type = 'button';
    const cancel = el('button', 'Cancel', 'quiet market-cancel'); cancel.type = 'button';
    const close = () => { row.remove(); for (const input of Object.values(inputs)) input.disabled = false; inputs[key].focus(); };
    cancel.addEventListener('click', close);
    reason.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); close(); } });
    ok.addEventListener('click', async () => {
      if (!field.check()) return;
      const done = busyButton(ok, 'Saving…'); cancel.disabled = true;
      try { await save(next, field.value(), {undoable: false, strict: true}); row.remove(); }
      catch (error) { done(); cancel.disabled = false; field.fail(error?.message); }
    });
    const actions = el('div', undefined, 'reason-actions'); actions.append(ok, cancel);
    box.append(el('p', marketQuestion(kind, item.name)), field.wrap, actions); td.append(box); row.append(td);
    for (const input of Object.values(inputs)) input.disabled = true;
    tr.after(row); reason.focus(); reason.select();
  }
  return tr;
}

// A toast with Undo for 5 seconds (simple switches only).
function undoToast(text, undo) {
  document.querySelector('.market-undo')?.remove();
  const t = el('div', undefined, 'admin-toast market-undo on-dark'); t.setAttribute('role', 'status');
  const b = el('button', 'Undo', 'quiet'); b.type = 'button';
  t.append(el('span', text), b); document.body.append(t);
  setTimeout(() => t.classList.add('is-on'), 10);
  const timer = setTimeout(() => { t.classList.remove('is-on'); setTimeout(() => t.remove(), 300); }, 5000);
  b.addEventListener('click', () => { clearTimeout(timer); t.remove(); undo(); });
}
if (typeof module !== 'undefined') module.exports = {marketStatus, marketImpact, marketStatusText, marketQuestion};


async function openAreas(city, trigger) {
  const url='/api/markets/'+encodeURIComponent(city.id)+'/neighbourhoods';
  const dialog=el('dialog',undefined,'area-dialog');
  dialog.setAttribute('aria-labelledby','area-heading');
  const heading=el('h2',city.name+' neighbourhoods'); heading.id='area-heading';
  const action=(label,handler)=>{
    const b=el('button',label); b.type='button'; b.addEventListener('click',handler); return b;
  };
  const header=el('div',undefined,'area-actions');
  header.append(heading,action('Close',()=>dialog.close()));
  const main=el('div','Loading neighbourhoods…');
  dialog.append(header,main);
  document.body.append(dialog);
  dialog.addEventListener('close',()=>{dialog.remove();trigger.focus();},{once:true});
  dialog.showModal();
  let data,query='',page=0;
  const switches={active:'Active',signup:'Signup',reach:'REACH',waitlist:'Waitlist',booking:'Booking'};
  function list(){
    const count=data.areas.filter(p=>p.active).length;
    const bookable=data.areas.filter(p=>p.active&&p.booking).length;
    const summary=el('p',data.areas.length+' listed · '+count+' active · '+bookable+' enabled for booking','note');
    const search=el('input');search.type='search';search.placeholder='Find an area or landmark';search.value=query;
    search.setAttribute('aria-label',search.placeholder);
    const bar=el('div',undefined,'area-actions');
    bar.append(search,action('+ Add neighbourhood',()=>edit({id:'',active:true,signup:true,reach:true,waitlist:true,booking:false})));
    const results=el('div',undefined,'area-results');
    const footer=el('div',undefined,'area-actions');
    main.replaceChildren(summary,bar,results,footer);
    function draw(){
      const matches=data.areas.filter(p=>[p.name,p.zone,p.landmark].join(' ').toLowerCase().includes(query.trim().toLowerCase()));
      const table=el('table'), head=el('tr');
      for(const label of ['Neighbourhood',...Object.values(switches),''])head.append(el('th',label));
      table.append(head);
      for(const p of matches.slice(page*6,page*6+6)){
        const row=el('tr'),name=el('td',p.name);
        name.append(el('small',[p.zone,p.landmark].filter(Boolean).join(' · ')));
        row.append(name);
        for(const key in switches){
          const yes=p.active&&p[key],cell=el('td',yes?'On':'Off',yes?'area-on':'area-off');
          row.append(cell);
        }
        const editCell=el('td'),button=action('Edit',()=>edit(p));
        button.setAttribute('aria-label','Edit '+p.name);editCell.append(button);row.append(editCell);table.append(row);
      }
      results.replaceChildren(matches.length?table:el('p','No matching neighbourhoods.'));
      const prev=action('Previous',()=>{page--;draw();}),next=action('Next',()=>{page++;draw();});
      prev.disabled=!page;next.disabled=(page+1)*6>=matches.length;
      footer.replaceChildren(prev,el('span',matches.length?(page*6+1)+'–'+Math.min(page*6+6,matches.length)+' of '+matches.length:'0 results'),next);
    }
    search.addEventListener('input',()=>{query=search.value;page=0;draw();});
    draw();search.focus();
  }
  function edit(place){
    const form=el('form'),fields=el('div',undefined,'area-fields');
    form.append(el('h3',place.id?'Edit '+place.name:'Add neighbourhood'),fields);
    const inputs={};
    for(const [key,label] of Object.entries({name:'Name',zone:'Zone',landmark:'Landmarks or alternate names',lat:'Latitude',lon:'Longitude'})){
      const wrap=el('label',label),input=el(key==='zone'?'select':'input');
      if(key==='zone'){
        for(const z of ['',...data.zones])input.add(new Option(z||'No zone',z));
      }else if(key==='lat'||key==='lon'){
        input.type='number';input.step='any';input.max=key==='lat'?90:180;input.min=-input.max;
      }else input.maxLength=key==='name'?80:150;
      input.required=key==='name'||(input.type==='number'&&(!place.id||place[key]!=null));input.value=place[key]??'';
      inputs[key]=input;wrap.append(input);fields.append(wrap);
    }
    const checks=el('div',undefined,'area-checks');
    for(const key in switches){
      const label=el('label'),input=el('input');input.type='checkbox';input.checked=!!place[key];
      inputs[key]=input;label.append(input,el('span',switches[key]));checks.append(label);
    }
    function toggle(){for(const key in switches)if(key!=='active')inputs[key].disabled=!inputs.active.checked;}
    inputs.active.addEventListener('change',toggle);toggle();
    const error=el('p');error.setAttribute('role','alert');
    const actions=el('div',undefined,'area-actions'),save=el('button','Save neighbourhood');
    save.type='submit';actions.append(action('Cancel',list),save);
    form.append(checks,el('p','Inactive areas stay on saved profiles and disappear from new choices. Booking controls which areas can be offered for dates.','note'),error,actions);
    form.addEventListener('submit',async event=>{
      event.preventDefault();if(save.disabled)return;
      const area={id:place.id};
      for(const [key,input] of Object.entries(inputs))area[key]=input.type==='checkbox'?input.checked:input.type==='number'?input.valueAsNumber:input.value.trim();
      save.disabled=true;
      try{
        data=await api(url,{method:'POST',body:JSON.stringify({area,revision:data.revision})});
        query='';page=Math.floor(data.areas.findIndex(x=>x.id===place.id||x.name===area.name)/6);
        page=Math.max(0,page);list();toast('Neighbourhood saved');
      }catch(e){error.textContent=e.message;save.disabled=false;}
    });
    main.replaceChildren(form);inputs.name.focus();
  }
  try {data=await api(url);if(dialog.open)list();}catch(e){main.textContent=e.message;}
}
