'use strict';
// guru-admin (owner, 2 Dec 12:11): Admin › Guru. Subscriptions status (from the last cached Provider
// status check), the Paid / Free
// switch, counts-only usage with a 14-day chart, subscribers, members with Guru access (masked,
// searchable, CSV) and free-access gifts. Owner only; the server audits every write. Never message
// text. Uses the shared helpers from dashboard.js (el, iel, api, toast, fail, busyButton, countUp,
// date, openMember) and window.AdminFormat. Loaded after dashboard.js (classic deferred script).
(function () {
  const F = () => window.AdminFormat;
  const byId = (id) => document.getElementById(id);
  // A day on its own ("19 Nov 2026"): the shared admin formatter when it has one, else the same en-IN / IST rule.
  // Accepts an IST calendar day ('2026-11-19') or epoch seconds. Never prints an ISO date.
  const DAY = new Intl.DateTimeFormat('en-IN', {timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', year: 'numeric'});
  function dayText(value) {
    if (value === null || value === undefined || value === '') return F().NOTHING;
    if (typeof F().date === 'function') { const out = F().date(value); if (out && out !== F().NOTHING) return out.split(',')[0].replace(/ IST$/, ''); }
    const d = typeof value === 'number' ? new Date(value * 1000) : /^\d{4}-\d{2}-\d{2}$/.test(String(value)) ? new Date(value + 'T12:00:00+05:30') : new Date(value);
    return Number.isNaN(d.valueOf()) ? F().NOTHING : DAY.format(d).replace(/-/g, ' ');
  }
  const reduce = () => window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const STATUS_TONE = {active: 'ok', 'free access': 'ok', grace: 'warn', cancelled: 'warn', 'verification pending': 'warn', locked: 'bad', ended: 'muted'};
  let query = '', page = 1, reportRoot = null;   // the #report element the panel lives in

  function chip(text, tone) { return el('span', text, 'chip guru-chip ' + (tone || '')); }

  // quick-fixes bug 3: the shared reason confirm (optional reason with a default, up to 1,000 characters, busy
  // Confirm, error under the box). action picks the default: guru_mode / guru_grant / guru_revoke.
  function confirmBox(host, text, confirmLabel, onConfirm, extra, action) {
    return reasonConfirm(host, {action: action || 'guru_mode', cls: 'guru-confirm', question: text, confirmLabel, extra, label: confirmLabel + ': reason (optional)', run: onConfirm});
  }

  function statusStrip(root, data) {
    const s = data.status;
    const card = el('section', undefined, 'card guru-strip'); card.setAttribute('aria-label', 'Subscriptions status');
    const chips = el('div', undefined, 'guru-chips');
    chips.append(chip(s.subscriptions === null ? 'Razorpay Subscriptions: not checked' : `Razorpay Subscriptions: ${s.subscriptions ? 'on' : 'off'}${!s.subscriptions && s.subscriptions_detail && /401/.test(s.subscriptions_detail) ? ' (plans API 401)' : ''}`,
      s.subscriptions === null ? 'muted' : s.subscriptions ? 'ok' : 'warn'));
    chips.append(chip(`Guru plan: ${s.plan_set ? 'set' : 'not set (RAZORPAY_GURU_PLAN_ID)'}`, s.plan_set ? 'ok' : 'warn'));
    chips.append(chip(`Billing mode: ${s.billing_mode}`, s.billing_mode === 'live' ? 'ok' : 'muted'));
    chips.append(chip(s.guru_mode === 'free_for_all' ? 'Guru: free for everyone' : `Guru: paid (${data.price_label})`, s.guru_mode === 'free_for_all' ? 'warn' : 'ok'));
    const why = el('p', s.reason, 'guru-why'); why.setAttribute('role', 'status');
    const when = el('p', s.checked_at ? 'Last checked ' + date(s.checked_at) : 'Not checked yet.', 'note');
    const head = el('div', undefined, 'guru-head'); head.append(el('h2', 'Subscriptions'));
    card.append(head, chips, why, when, el('p', 'To refresh an existing subscription, select its transaction in Provider status under Razorpay.', 'note'));
    root.append(card);
  }

  function modeSwitch(root, data) {
    const card = el('section', undefined, 'card guru-mode');
    card.append(el('h2', 'Guru for members'));
    const group = el('div', undefined, 'guru-radios'); group.setAttribute('role', 'radiogroup'); group.setAttribute('aria-label', 'Guru for members');
    const options = [['paid', `Paid (${data.price_label})`], ['free_for_all', 'Free for everyone']];
    const inputs = [];
    for (const [value, label] of options) {
      const row = el('label', undefined, 'guru-radio'); const input = el('input'); input.type = 'radio'; input.name = 'guru-mode'; input.value = value;
      input.checked = data.mode === value; inputs.push(input); row.append(input, el('span', label)); group.append(row);
    }
    const slot = el('div');
    group.addEventListener('change', () => {
      const chosen = inputs.find((i) => i.checked)?.value;
      if (!chosen || chosen === data.mode) { slot.replaceChildren(); return; }
      const free = chosen === 'free_for_all';
      const text = free
        ? `Make Guru free for every verified member. ${F().num(data.active_subscribers)} active subscriber${data.active_subscribers === 1 ? '' : 's'} will NOT be cancelled or refunded: their subscriptions carry on and renew unless you handle them separately in Razorpay.`
        : 'Make Guru paid again. Members without a subscription or free access see the subscribe offer; anyone mid-chat finishes their conversation, and members who used Guru while it was free get one note.';
      confirmBox(slot, text, free ? 'Confirm: free for everyone' : 'Confirm: paid', async (reason) => {
        const r = await api('/api/guru/mode', {method: 'POST', body: JSON.stringify({mode: chosen, reason})});
        toast(free ? 'Guru is free for everyone' : `Guru is paid again${r.notified ? ` · ${r.notified} member${r.notified === 1 ? '' : 's'} told` : ''}`);
        await load(root);
      });
      slot.querySelector('.guru-confirm button.quiet')?.addEventListener('click', () => { for (const i of inputs) i.checked = i.value === data.mode; });
    });
    card.append(group, slot);
    if ((data.mode_history || []).length) {
      const fold = el('details', undefined, 'guru-history'); fold.append(el('summary', `Changes (${data.mode_history.length})`));
      const list = el('ul');
      for (const h of data.mode_history) list.append(el('li', `${date(h.changed_at)} · ${h.mode === 'free_for_all' ? 'Free for everyone' : 'Paid'}${h.by ? ' · ' + h.by : ''} · ${h.reason}`));
      fold.append(list); card.append(fold);
    }
    root.append(card);
  }

  // next-fixes item 7: every number card is the shared statCard (dashboard.js): a two-line title area, so every number
  // sits on the same line, and a short one-line note.
  function metric(label, value, format) {
    const number = el('p', '', 'metric'); countUp(number, value, format || F().num);
    const card = statCard(label, number); card.classList.add('guru-metric'); return card;
  }

  function costCard(u) {
    // next-fixes item 7: with no cost per reply set, a calm "Not set" and one short hint. The setting's name only
    // appears in a small wrapping code line and the tooltip, never overflowing the card.
    const unset = u.cost_per_reply_inr === null || u.cost_per_reply_inr === undefined;
    const value = el('p', unset ? 'Not set' : (u.cost_estimate_30d_inr === null ? F().NOTHING : '₹' + F().num(u.cost_estimate_30d_inr, 2)), 'metric' + (unset ? ' is-unset' : ''));
    const note = el('p', unset ? 'Set a cost per AI reply in settings to see an estimate.' : `${F().num(u.ai_replies_30d)} AI replies × ₹${u.cost_per_reply_inr} each. An estimate, not a bill.`, 'note');
    const card = statCard('OpenAI cost, 30 days (estimate)', value, note); card.classList.add('guru-metric', 'guru-cost');
    if (unset) {
      card.title = 'Setting: DHASHU_GURU_REPLY_COST_INR (₹ per AI reply)';
      card.append(el('code', 'DHASHU_GURU_REPLY_COST_INR', 'stat-code'));
    }
    return card;
  }

  const SVG = 'http://www.w3.org/2000/svg';
  function svg(tag, attrs, text) {
    const node = document.createElementNS(SVG, tag);
    for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, String(v));
    if (text !== undefined) node.textContent = text;
    return node;
  }
  // Four round whole-number y-axis ticks (0, step, 2·step, 3·step); 3·step always covers the biggest day.
  function ticks(max) {
    const raw = Math.max(1, max) / 3;
    const mag = 10 ** Math.floor(Math.log10(raw));
    const step = Math.max(1, [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw && Number.isInteger(s)));
    return [0, step, 2 * step, 3 * step];
  }
  window.guruChartTicks = ticks;   // read by the admin spec

  function chartSvg(days) {
    const W = 700, H = 220, left = 40, right = 8, top = 20, bottom = 28;
    const plotH = H - top - bottom, slot = (W - left - right) / days.length, barW = Math.min(28, slot * 0.6);
    const max = Math.max(0, ...days.map((d) => d.messages)); const marks = ticks(max); const yMax = marks[marks.length - 1];
    const y = (v) => top + plotH - (v / yMax) * plotH;
    const root = svg('svg', {viewBox: `0 0 ${W} ${H}`, class: 'guru-svg', role: 'list', 'aria-label': 'Messages per day, last 14 days'});
    const axis = svg('g', {class: 'guru-axis', 'aria-hidden': 'true'});
    for (const v of marks) {
      axis.append(svg('line', {x1: left, x2: W - right, y1: y(v), y2: y(v), class: v === 0 ? 'guru-grid is-base' : 'guru-grid'}));
      axis.append(svg('text', {x: left - 8, y: y(v) + 4, 'text-anchor': 'end', class: 'guru-tick'}, F().num(v)));
    }
    root.append(axis);
    const bars = svg('g', {class: 'guru-bars'});
    days.forEach((d, i) => {
      const cx = left + slot * i + slot / 2;
      const label = `${dayText(d.day)}: ${F().num(d.messages)} message${d.messages === 1 ? '' : 's'}, ${F().num(d.members)} member${d.members === 1 ? '' : 's'}`;
      const g = svg('g', {class: 'guru-bar', role: 'listitem', tabindex: 0, 'aria-label': label});
      g.append(svg('title', {}, label));
      g.append(svg('rect', {x: cx - slot / 2, y: top, width: slot, height: plotH, class: 'guru-bar-hit'}));   // the whole column hovers
      if (d.messages > 0) {
        const h = Math.max(2, (d.messages / yMax) * plotH);
        g.append(svg('rect', {x: cx - barW / 2, y: top + plotH - h, width: barW, height: h, rx: 4, class: 'guru-bar-fill'}));
        g.append(svg('text', {x: cx, y: top + plotH - h - 6, 'text-anchor': 'middle', class: 'guru-bar-value'}, F().num(d.messages)));
      } else {
        // A zero day is a faint baseline mark, never an empty gap.
        g.append(svg('rect', {x: cx - barW / 2, y: top + plotH - 2, width: barW, height: 2, rx: 1, class: 'guru-bar-fill is-zero'}));
      }
      g.append(svg('text', {x: cx, y: H - 8, 'text-anchor': 'middle', class: 'guru-bar-day'}, String(d.day).slice(8)));
      bars.append(g);
    });
    root.append(bars);
    return root;
  }

  function usage(root, u) {
    root.append(el('h2', 'Usage (counts only, never message text)'));
    const cards = el('div', undefined, 'cards guru-metrics');
    cards.append(metric('Members today', u.members_today), metric('Members, 7 days', u.members_7d), metric('Members, 30 days', u.members_30d),
      metric('Messages today', u.messages_today), metric('Messages, 7 days', u.messages_7d), metric('AI replies, 7 days', u.ai_replies_7d),
      metric('Guided replies, 7 days', u.guided_replies_7d), metric('Talk together, 7 days', u.together_7d),
      metric('Helpful, 30 days', u.helpful_30d), metric('Not helpful, 30 days', u.not_helpful_30d), costCard(u));
    root.append(cards);
    const chart = el('figure', undefined, 'card guru-chart');
    chart.append(el('figcaption', 'Messages per day, last 14 days'));
    const days = u.chart || [];
    if (!days.some((d) => d.messages > 0)) {
      chart.append(el('p', 'No Guru messages in the last 14 days. The chart fills in as members use Guru.', 'empty guru-chart-empty'));
    } else {
      const plot = chartSvg(days); chart.append(plot);
      // Bars grow from the baseline once (instantly with reduced motion).
      if (!reduce()) requestAnimationFrame(() => plot.classList.add('is-growing'));
    }
    chart.append(el('p', u.counting_since ? `Counted since ${dayText(u.counting_since)}.` : 'No Guru messages counted yet. Counting started with this release.', 'note'));
    root.append(chart);
  }

  function subscribers(root, s) {
    const card = el('section', undefined, 'card guru-subs'); card.append(el('h2', 'Subscribers'));
    const chips = el('div', undefined, 'guru-chips');
    chips.append(chip(`Active ${F().num(s.active)}`, 'ok'), chip(`In grace ${F().num(s.grace)}`, 'warn'), chip(`Cancelled (access until end) ${F().num(s.cancelled)}`, 'muted'),
      chip(`Locked ${F().num(s.locked)}`, 'bad'), chip(`New this month ${F().num(s.new_this_month)}`), chip(`Cancelled this month ${F().num(s.cancelled_this_month)}`),
      chip(`Renewals in the next 7 days ${F().num(s.renewals_next_7_days)}`));
    const m = s.money_paise;
    const money = el('p', `This month: ${F().money(m.this_month.live)} live · ${F().money(m.this_month.test)} test. Last month: ${F().money(m.last_month.live)} live · ${F().money(m.last_month.test)} test.`);
    card.append(chips, money, el('p', s.note + ' Test payments are not real money.', 'note'));
    root.append(card);
  }

  function giveForm(host, uid, data, after) {
    const form = el('form', undefined, 'guru-give'); form.noValidate = true;
    const who = el('input'); who.name = 'user_id'; who.placeholder = 'Member id (su_…)'; who.setAttribute('aria-label', 'Member id'); who.maxLength = 128; who.autocomplete = 'off';
    if (uid) { who.value = uid; who.readOnly = true; }
    const days = el('input'); days.type = 'number'; days.min = '1'; days.max = String(data.max_days || 365); days.value = String(data.default_days || 30); days.setAttribute('aria-label', 'Days of free access');
    const open = el('label', undefined, 'checkbox-row'); const until = el('input'); until.type = 'checkbox'; open.append(until, el('span', 'Until removed'));
    until.addEventListener('change', () => { days.disabled = until.checked; });
    const go = el('button', 'Give free Guru access'); go.type = 'submit';
    const slot = el('div');
    form.append(el('label', 'Member', 'guru-field-label'), who, el('label', `Days (1–${data.max_days || 365})`, 'guru-field-label'), days, open, go, slot);
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      const id = who.value.trim(); const n = Number(days.value);
      if (!/^[A-Za-z0-9_-]{1,128}$/.test(id)) { fail(new Error('Enter the member id.')); who.focus(); return; }
      if (!until.checked && !(Number.isInteger(n) && n >= 1 && n <= (data.max_days || 365))) { fail(new Error(`Choose 1 to ${data.max_days || 365} days.`)); days.focus(); return; }
      confirmBox(slot, `Give ${id} free Guru access ${until.checked ? 'until you remove it' : `for ${n} day${n === 1 ? '' : 's'}`}. It is a gift: no payment, no receipt, not revenue.`, 'Confirm free access', async (reason) => {
        await api('/api/guru/grants', {method: 'POST', body: JSON.stringify(until.checked ? {user_id: id, reason, until_removed: true} : {user_id: id, reason, days: n})});
        toast('Free access given'); await after();
      }, null, 'guru_grant');
    });
    host.append(form);
  }

  function removeButton(host, uid, after) {
    const b = el('button', 'Remove free access', 'danger outline'); b.type = 'button';
    b.addEventListener('click', () => confirmBox(host, `Remove ${uid}'s free Guru access now. They will see the normal subscribe offer.`, 'Confirm removal', async (reason) => {
      await api('/api/guru/grants/revoke', {method: 'POST', body: JSON.stringify({user_id: uid, reason})});
      toast('Free access removed'); await after();
    }, null, 'guru_revoke'));
    host.append(b);
  }

  function members(root, data) {
    const m = data.members;
    const card = el('section', undefined, 'card guru-members');
    const head = el('div', undefined, 'guru-head'); head.append(el('h2', `Members with Guru access (${F().num(m.total)})`));
    const exportB = iel('button', 'receipt', 'Export CSV', 'quiet'); exportB.type = 'button';
    exportB.addEventListener('click', async () => {
      const done = busyButton(exportB, 'Preparing…');
      try {
        const r = await fetch('/api/guru/members/export', {credentials: 'same-origin'});
        if (!r.ok) { let msg = 'Export failed.'; try { msg = (await r.json()).error || msg; } catch { /* not JSON */ } throw new Error(msg); }
        const url = URL.createObjectURL(await r.blob()); const a = el('a'); a.href = url; a.download = (r.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/)?.[1] || 'dhashu-guru-members.csv';
        document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000); toast('Exported');
      } catch (error) { fail(error); } finally { done(); }
    });
    head.append(exportB); card.append(head);
    const search = el('form', undefined, 'guru-search'); search.setAttribute('role', 'search');
    const input = el('input'); input.type = 'search'; input.value = query; input.placeholder = 'Search member id'; input.setAttribute('aria-label', 'Search members with Guru access'); input.maxLength = 64;
    const go = el('button', 'Search', 'quiet'); go.type = 'submit'; search.append(input, go);
    search.addEventListener('submit', (e) => { e.preventDefault(); query = input.value.trim(); page = 1; load(root); });
    card.append(search);
    if (!m.rows.length) card.append(el('p', query ? `No members match '${query}'.` : 'Nobody has Guru access through a subscription, a gift or the tester list yet.', 'empty'));
    else {
      const table = el('table', undefined, 'guru-table'); const thead = el('thead'); const tr = el('tr');
      for (const h of ['Member', 'Access', 'Status', 'Last used', 'Messages', '']) tr.append(el('th', h));
      thead.append(tr); table.append(thead); const body = el('tbody');
      for (const r of m.rows) {
        const row = el('tr'); const who = el('td'); const link = el('button', r.user_id + (r.phone ? ' · ' + r.phone : ''), 'link'); link.type = 'button';
        link.addEventListener('click', () => openMember(r.user_id)); who.append(link);
        const access = el('td', r.access_label + (r.access === 'free_access' && r.ends_at ? ` until ${dayText(r.ends_at)}` : r.gift_active ? ' (until removed)' : ''));
        const status = el('td'); status.append(chip(r.status, STATUS_TONE[r.status] || 'muted'));
        const actions = el('td'); if (r.gift_active) removeButton(actions, r.user_id, () => load(root));
        row.append(who, access, status, el('td', r.last_used_at ? date(r.last_used_at) : F().NOTHING), el('td', F().num(r.messages)), actions);
        body.append(row);
      }
      table.append(body); card.append(table);
      if (m.testers_env) card.append(el('p', `${m.testers_env} member${m.testers_env === 1 ? '' : 's'} come from DHASHU_GURU_TESTERS (test mode only). Give them free access here, then empty that setting.`, 'note'));
    }
    const pager = el('div', undefined, 'guru-pager');
    const prev = el('button', 'Previous', 'quiet'); prev.type = 'button'; prev.disabled = page <= 1; prev.addEventListener('click', () => { page -= 1; load(root); });
    const next = el('button', 'Next', 'quiet'); next.type = 'button'; next.disabled = !m.has_more; next.addEventListener('click', () => { page += 1; load(root); });
    pager.append(prev, el('span', `Page ${page}`), next); card.append(pager);
    const give = el('details', undefined, 'guru-give-fold'); give.append(el('summary', 'Give free Guru access'));
    giveForm(give, null, data, () => load(root)); card.append(give);
    root.append(card);
  }

  function render(root, data) {
    const mount = root.querySelector('.guru-admin') || el('div', undefined, 'guru-admin');
    if (!mount.isConnected) root.prepend(mount);
    mount.removeAttribute('aria-busy'); mount.replaceChildren();
    if (data.guided) {
      const card = el('section', undefined, 'card');
      card.append(el('h2', 'Guru is free for every verified member'),
        el('p', 'Members can choose a question, try a conversation starter or complete Date Debrief. Chat, AI replies and new subscriptions are off.'),
        el('p', 'Support · hello@dhashu.com'));
      if (data.active_subscribers) card.append(el('p', 'Existing subscriptions to review in Payments · ' + data.active_subscribers));
      mount.append(card);
      return;
    }
    statusStrip(mount, data); modeSwitch(mount, data); usage(mount, data.usage); subscribers(mount, data.subscribers); members(mount, data);
  }

  function skeleton(root) {
    const mount = root.querySelector('.guru-admin') || el('div', undefined, 'guru-admin');
    if (!mount.isConnected) root.prepend(mount);
    if (mount.childElementCount) return;              // a refresh keeps the current view (no layout jump)
    mount.setAttribute('aria-busy', 'true'); mount.replaceChildren();
    for (const h of [120, 140, 260, 120, 320]) { const s = el('div', undefined, 'card skeleton guru-skeleton h' + h); s.setAttribute('aria-hidden', 'true'); mount.append(s); }
  }

  async function load(root) {
    root = root && !root.classList?.contains('guru-admin') && root.closest?.('.guru-admin') === null ? root : reportRoot;
    reportRoot = root;
    skeleton(root);
    try {
      const data = await api('/api/guru/admin?' + new URLSearchParams({q: query, page: String(page)}));
      render(root, data);
    } catch (error) {
      const mount = root.querySelector('.guru-admin'); if (mount) { mount.removeAttribute('aria-busy'); mount.replaceChildren(el('p', error.message, 'error')); }
    }
  }

  // Hook from dashboard.js renderGuru(): the Guru page.
  window.renderGuruAdmin = (root) => load(root);

  // Hook from dashboard.js renderMember(): Give / Remove free Guru access on a member page (owner only).
  window.guruMemberAccess = async (uid) => {
    if (byId('admin-role')?.textContent !== 'owner') return;
    const root = byId('report'); const card = el('section', undefined, 'card guru-member'); card.append(el('h2', 'Guru free access')); root.append(card);
    const refresh = async () => {
      card.replaceChildren(el('h2', 'Guru free access'));
      try {
        const a = await api('/api/guru/members/' + encodeURIComponent(uid) + '/access');
        if (a.guided) { card.replaceChildren(el('h2', 'Guru'), el('p', 'Free guide for all verified members.')); return; }
        if (a.free_access) { card.append(el('p', a.ends_at ? `Free access until ${dayText(a.ends_at)}.` : 'Free access until removed.')); removeButton(card, uid, refresh); }
        else giveForm(card, uid, {max_days: 365, default_days: 30}, refresh);
      } catch (error) { card.append(el('p', error.message, 'error')); }
    };
    await refresh();
  };
})();
