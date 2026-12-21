// Admin › Payments, the control side. Four tabs: Payments (the list, dashboard.js), Payment links (the owner's
// test payment), Webhook log and Settings (PayU, the price list, the verification switch, PayU keys). PayU is the
// only gateway. Changing the switch or the keys needs a fresh authenticator code. A saved key is never shown
// again: only "Saved", who saved it and when. Payments from an earlier gateway are listed as legacy.
(function () {
  const TABS = [['list', 'Payments'], ['links', 'Payment links'], ['webhooks', 'Webhook log'], ['settings', 'Gateways & switches']];
  const GATEWAYS = {payu: 'PayU', google_play: 'Google Play', apple: 'App Store'};   // + legacy labels from the server (names)
  const LINK_STATE = {waiting: ['Not opened yet', 'warn'], opened: ['Opened, not paid', 'warn'], paid: ['Paid', 'ok'], expired: ['Expired', 'muted'], withdrawn: ['Withdrawn', 'muted']};
  const REFUND_STATE = {processed: ['Refunded', 'ok'], pending: ['With the gateway', 'warn'], requested: ['Waiting for the gateway', 'warn'], failed: ['Refund failed', 'bad']};
  let tab = 'list', hookFilter = {provider: '', outcome: ''}, newLink = null;

  const post = (path, body) => api(path, {method: 'POST', body: JSON.stringify(body)});
  const requestId = () => [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, '0')).join('');
  const button = (label, cls, run) => { const b = el('button', label, cls); b.type = 'button'; b.addEventListener('click', () => run(b)); return b; };
  const chip = (label, tone) => el('span', label, 'chip ' + (tone || ''));

  function field(label, input, hint) {
    const wrap = el('label', undefined, 'pay-field'); wrap.append(el('span', label, 'pay-field-label'), input);
    if (hint) wrap.append(el('small', hint, 'note')); return wrap;
  }
  function picker(label, name, options, value, onChange) {
    const wrap = el('label', undefined, 'filter-field'); const select = el('select'); select.name = name;
    for (const [v, t] of options) { const o = el('option', t); o.value = v; o.selected = String(v) === String(value); select.append(o); }
    if (onChange) select.addEventListener('change', () => onChange(select.value));
    wrap.append(el('span', label), select); return {wrap, select};
  }
  function codeField() {
    const input = el('input'); input.inputMode = 'numeric'; input.autocomplete = 'one-time-code'; input.maxLength = 6; input.className = 'rules-code';
    return {input, wrap: field('Authenticator code (6 digits)', input), problem: () => (/^\d{6}$/.test(input.value.trim()) ? null : 'Enter the 6-digit code from your authenticator app.')};
  }

  // The tab row. It is the first thing on the page whichever tab is open.
  function tabs(root) {
    const row = el('div', undefined, 'rules-tabs pay-tabs'); row.setAttribute('role', 'tablist'); row.setAttribute('aria-label', 'Payments');
    TABS.forEach(([key, label], i) => {
      const b = el('button', label, 'rules-tab'); b.type = 'button'; b.setAttribute('role', 'tab'); b.setAttribute('aria-selected', String(tab === key)); b.tabIndex = tab === key ? 0 : -1;
      b.addEventListener('click', () => open(key));
      b.addEventListener('keydown', (e) => {
        if (!['ArrowLeft', 'ArrowRight'].includes(e.key)) return; e.preventDefault();
        open(TABS[(i + (e.key === 'ArrowRight' ? 1 : TABS.length - 1)) % TABS.length][0]).then(() => document.querySelector('.pay-tabs [aria-selected="true"]')?.focus());
      });
      row.append(b);
    });
    root.prepend(row);
  }
  async function open(key) {
    tab = key; newLink = key === 'links' ? newLink : null;
    if (key === 'list') return load();
    const root = $('report'); root.replaceChildren(); tabs(root); $('pagination').hidden = true; $('report-error').hidden = true;
    const body = el('div', undefined, 'pay-tab-body'); body.setAttribute('role', 'tabpanel'); body.append(el('p', 'Loading…', 'muted')); root.append(body);
    const pages = {links: ['/api/payments/links', linksTab], webhooks: ['/api/payments/webhooks?' + new URLSearchParams(hookFilter), webhooksTab], settings: ['/api/payments/settings', settingsTab]};
    try {
      const data = await api(pages[key][0]); if (tab !== key || !body.isConnected) return;
      body.replaceChildren(); pages[key][1](body, data); $('updated').textContent = 'Updated ' + date(data.generated_at);
    } catch (error) {
      if (body.isConnected) body.replaceChildren(el('p', error.message, 'reason-error'), button('Try again', 'quiet', () => open(key)));
    }
  }

  // ── one payment: timeline, refunds, part refund, check with the gateway ─────────────────────
  async function showDetail(p, slot, opener) {
    if (slot.dataset.open === 'detail') { slot.replaceChildren(); delete slot.dataset.open; opener.setAttribute('aria-expanded', 'false'); return; }
    const done = busyButton(opener, 'Opening…');
    try { paintDetail(await api('/api/payments/detail/' + encodeURIComponent(p.id)), slot); slot.dataset.open = 'detail'; opener.setAttribute('aria-expanded', 'true'); }
    catch (error) { slot.replaceChildren(el('p', error.message, 'reason-error')); } finally { done(); }
  }
  function paintDetail(d, slot) {
    const box = el('section', undefined, 'receipt-panel pay-detail'); box.setAttribute('aria-label', 'Payment details');
    box.append(el('h3', `${d.provider_name} · ${rupees(d.amount)}`));
    if (d.duplicate) box.append(el('p', 'This member paid twice for the same step. Refund one of the two payments.', 'reason-error'));
    const facts = el('dl'); for (const [k, v] of [['Gateway order', d.provider_reference || '—'], ['Gateway payment', d.payment_reference || '—'], ['Refunded so far', rupees(d.refunded)], ['Can still be refunded', rupees(d.refundable)]]) facts.append(el('dt', k), el('dd', v));
    const list = el('ol', undefined, 'pay-timeline'); for (const e of d.events) { const li = el('li', undefined, 'is-' + e.tone); li.append(el('strong', e.what), el('span', date(e.at), 'muted')); list.append(li); }
    box.append(facts, el('h4', 'Timeline'), list);
    if (d.refunds.length) {
      box.append(el('h4', 'Refunds')); const refunds = el('ul', undefined, 'pay-refunds');
      for (const r of d.refunds) { const li = el('li'); const [label, tone] = REFUND_STATE[r.status] || [human(r.status), '']; li.append(el('strong', rupees(r.amount)), chip(label, tone), el('span', `${r.reason || 'No reason given'} · ${r.by || 'an administrator'} · ${date(r.created_at)}`, 'muted')); refunds.append(li); }
      box.append(refunds);
    }
    const holder = el('div'); const actions = el('div', undefined, 'reason-actions');
    if (d.can_refresh) actions.append(button('Check with ' + d.provider_name, 'quiet', async (b) => {
      const done = busyButton(b, 'Checking…');          // a read at PayU: payment status and refunds; nothing is charged
      try { paintDetail(await post('/api/payments/check', {purchase_id: d.id}), slot); toast('Checked with ' + d.provider_name); }
      catch (error) { done(); holder.replaceChildren(el('p', error.message, 'reason-error')); }
    }));
    if (d.check_note) holder.append(el('p', d.check_note, 'muted'));
    if (d.refundable > 0) actions.append(button('Refund a part', 'danger-outline', (b) => partRefund(d, holder, b, slot)));
    box.append(actions, holder); slot.replaceChildren(box);
  }
  function partRefund(d, holder, opener, slot) {
    opener.disabled = true; const key = requestId();          // the same request sent twice is one refund
    const amount = el('input'); amount.inputMode = 'decimal'; amount.autocomplete = 'off'; amount.placeholder = String(d.refundable / 100);
    const paise = () => { const m = /^(\d{1,7})(?:\.(\d{1,2}))?$/.exec(amount.value.trim().replace(/[₹,\s]/g, '')); return m ? Number(m[1]) * 100 + Number((m[2] || '').padEnd(2, '0')) : null; };
    reasonConfirm(holder, {action: 'refund', danger: true, confirmLabel: 'Refund this amount', label: 'Reason for the refund (optional, kept in the audit log)',
      question: `Refund part of this payment to member ${d.member}. The step stays open until everything is refunded.`, extra: field(`Amount in rupees (up to ${rupees(d.refundable)})`, amount),
      check: () => { const v = paise(); return v === null || v < 100 || v > d.refundable ? `Enter an amount from ₹1 to ${rupees(d.refundable)}.` : null; },
      onClose: () => { opener.disabled = false; },
      run: async (reason) => {
        await post('/api/payments/refund', {purchase_id: d.id, amount: paise(), request_id: key, reason});
        toast('Refund sent'); paintDetail(await api('/api/payments/detail/' + encodeURIComponent(d.id)), slot);
      }});
    amount.focus();
  }

  // ── payment links ───────────────────────────────────────────────────────────────────────────
  function linksTab(root, data) {
    const form = el('form', undefined, 'card pay-form'); form.append(iel('h2', 'mail', 'New payment link'), el('p', 'The member opens the link and pays on the normal secure page. The amount always comes from the price list.', 'note'));
    if (!data.ready) form.append(el('p', 'Set DHASHU_PAY_PUBLIC_ORIGIN on dhashu-admin (the app server address) to make links.', 'reason-error'));
    const member = plainInput('pay_member', 'text'); member.maxLength = 128; member.placeholder = 'Member id';
    const product = picker('For', 'pay_product', data.products.filter((p) => p.product !== 'guru').map((p) => [p.product, `${p.label} · ${rupees(p.amount)}`]), 'verification');
    const hours = picker('Works for', 'pay_hours', data.hours.map((h) => [h, h < 24 ? `${h} hour` : `${h / 24} day${h === 24 ? '' : 's'}`]), 24);
    const error = el('p', '', 'reason-error'); error.setAttribute('role', 'alert'); error.hidden = true;
    const make = el('button', 'Create link', 'primary'); make.type = 'submit'; make.disabled = !data.ready;
    const row = el('div', undefined, 'filter-row'); row.append(field('Member', member, 'Copy the id from the member page.'), product.wrap, hours.wrap, make); form.append(row, error);
    form.addEventListener('submit', async (e) => {
      e.preventDefault(); error.hidden = true;
      if (!member.value.trim()) { error.textContent = 'Enter the member id.'; error.hidden = false; member.focus(); return; }
      const done = busyButton(make, 'Creating…');
      try { newLink = await post('/api/payments/links', {member: member.value.trim(), product: product.select.value, hours: Number(hours.select.value)}); await open('links'); }
      catch (failure) { done(); error.textContent = failure.message; error.hidden = false; }
    });
    root.append(form);
    if (newLink) {
      const made = el('section', undefined, 'card pay-new-link'); made.setAttribute('role', 'status'); const link = el('input'); link.readOnly = true; link.value = newLink.url; link.setAttribute('aria-label', 'Payment link'); link.addEventListener('focus', () => link.select());
      const line = el('div', undefined, 'filter-row'); line.append(link, button('Copy link', 'primary', async () => { try { await navigator.clipboard.writeText(link.value); toast('Link copied'); } catch { link.focus(); toast('Press Ctrl+C to copy'); } }));
      made.append(iel('h2', 'success', `${newLink.label} · ${rupees(newLink.amount)}`), el('p', `Copy it now: it is shown only once. Works until ${date(newLink.expires_at)}.`), line); root.append(made);
    }
    root.append(el('h2', 'Recent links')); if (!data.links.length) root.append(emptyState('No payment links yet.'));
    for (const l of data.links) {
      const card = el('section', undefined, 'card pay-link'); const [label, tone] = LINK_STATE[l.status]; const head = el('h3', `${human(l.product)} · Member ${l.member} `); head.append(chip(label, tone));
      card.append(head, el('p', `Made ${date(l.created_at)} by ${l.by || 'an administrator'} · works until ${date(l.expires_at)}`, 'muted'));
      if (l.can_withdraw) { const slot = el('div'); card.append(button('Withdraw link', 'danger-outline', async (b) => {
        const done = busyButton(b, 'Withdrawing…'); try { await post('/api/payments/links/withdraw', {id: l.id}); toast('Link withdrawn'); await open('links'); } catch (failure) { done(); slot.replaceChildren(el('p', failure.message, 'reason-error')); } }), slot); }
      root.append(card);
    }
  }

  // ── webhook log ─────────────────────────────────────────────────────────────────────────────
  function webhooksTab(root, data) {
    const where = el('section', undefined, 'card'); where.append(iel('h2', 'info', 'Webhook addresses'));
    for (const e of data.endpoints) { const line = el('p', undefined, 'pay-endpoint'); line.append(el('strong', e.name + ' '), el('code', e.url)); where.append(line); }
    where.append(el('p', 'Every payment message is checked with the gateway before it changes anything. The log keeps codes only, for 180 days: no payload and no member details.', 'note'));
    const form = el('div', undefined, 'card filters filter-row');
    form.append(picker('Gateway', 'hook_provider', [['', 'All'], ...(data.providers || []).map((p) => [p.value, p.label])], hookFilter.provider, (v) => { hookFilter.provider = v; open('webhooks'); }).wrap,
      picker('Result', 'hook_outcome', [['', 'All'], ['ok', 'Accepted'], ['refused', 'Refused']], hookFilter.outcome, (v) => { hookFilter.outcome = v; open('webhooks'); }).wrap);
    root.append(where, form);
    if (!data.events.length) { root.append(emptyState('No webhook messages recorded.')); return; }
    const wrap = el('div', undefined, 'table-wrap'); const t = el('table'); const head = el('tr'); for (const h of ['Received', 'Gateway', 'Event', 'Result', 'Payment']) head.append(el('th', h));
    const thead = el('thead'); thead.append(head); const body = el('tbody');
    for (const e of data.events) {
      const r = el('tr'); const result = el('td'); result.append(chip(`${human(e.outcome)} · ${e.http_status}`, e.http_status < 400 ? 'ok' : 'bad'));
      r.append(el('td', date(e.received_at)), el('td', e.provider_name || GATEWAYS[e.provider] || e.provider), el('td', e.kind), result, el('td', e.purchase_id ? 'DS-' + e.purchase_id.slice(0, 10).toUpperCase() : '—')); body.append(r);
    }
    t.append(thead, body); wrap.append(t); root.append(wrap); if (data.events.length >= data.limit) root.append(el('p', `The latest ${data.limit} messages are shown.`, 'muted'));
  }

  // ── gateways and switches ───────────────────────────────────────────────────────────────────
  function confirmChange(holder, opener, {action, question, confirmLabel, danger, run}) {
    opener.disabled = true; const code = codeField();
    reasonConfirm(holder, {action, question, confirmLabel, danger, extra: code.wrap, check: code.problem, onClose: () => { opener.disabled = false; },
      run: async (reason) => { await run(code.input.value.trim(), reason); await open('settings'); }});
    code.input.focus();
  }
  function historyOf(rows, words) {
    const list = el('ul', undefined, 'pay-refunds'); for (const h of rows) { const li = el('li'); li.append(el('strong', words[h.value] || h.value), el('span', `${h.reason || ''} · ${h.by || 'an administrator'} · ${date(h.changed_at)}`, 'muted')); list.append(li); }
    return explainer('Earlier changes', [rows.length ? list : el('p', 'No changes yet.', 'muted')]);
  }
  function settingsTab(root, data) {
    if (!data.payments_enabled) root.append(el('p', 'New payments are paused on the server (DHASHU_PAYMENTS_ENABLED). Started payments and refunds still finish.', 'reason-error'));
    const grid = el('div', undefined, 'rules-grid pay-switches');
    const gate = el('section', undefined, 'card rules-card');
    gate.append(iel('h3', 'payment', 'Payment gateway: PayU'), el('p', 'Every payment goes through PayU. Payments made earlier with another gateway stay in the list, marked legacy.', 'note'),
      el('p', `Billing mode: ${human(data.mode)} (${data.environment} keys).`, 'muted'));
    // The price list exactly as members are charged (DHASHU_BILLING_PRICES_JSON applies; read on the server).
    const prices = el('dl', undefined, 'pay-key-list');
    for (const p of data.prices || []) prices.append(el('dt', p.label), el('dd', `${rupees(p.charged)}${p.charged !== p.amount ? ` (price ${rupees(p.amount)}; this mode charges testers ₹1)` : ''}${p.overridden ? ` · set on the server (list price ${rupees(p.catalogue_amount)})` : ''}`));
    gate.append(el('h4', 'Prices'), prices);

    const bgv = el('section', undefined, 'card rules-card'); const bgvHolder = el('div'); const BGV = {
      on: ['On', 'Members verify with Aadhaar and the checks before they match.', 'Switch verification on? Members marked Skipped must verify before they can match again.'],
      paused: ['Paused', 'Members can finish sign-up, but matching stays locked until checks are back on and they are approved.', 'Pause verification? New sign-ups are saved and wait. Members marked Skipped cannot match while it is paused.'],
      skip: ['Off', 'Members finish sign-up without verification and can match. They are marked Skipped, never Verified.', 'Switch verification off? Members who finished sign-up are let in now without checks.']};
    const bgvSeg = el('div', undefined, 'rules-seg'); bgvSeg.setAttribute('role', 'radiogroup'); bgvSeg.setAttribute('aria-label', 'Background verification');
    for (const [mode, [label, , question]] of Object.entries(BGV)) {
      const b = el('button', label, 'rules-seg-btn'); b.type = 'button'; b.setAttribute('role', 'radio'); b.setAttribute('aria-checked', String(mode === data.bgv_mode));
      b.addEventListener('click', () => { if (mode !== data.bgv_mode) confirmChange(bgvHolder, b, {action: 'bgv_switch', danger: mode !== 'on', confirmLabel: {on: 'Switch verification on', paused: 'Pause verification', skip: 'Switch verification off'}[mode], question,
        run: async (code, reason) => { const r = await post('/api/payments/bgv', {mode, code, reason}); toast({on: 'Verification is on', paused: 'Verification is paused', skip: `Verification is off. ${r.members_admitted} member(s) let in.`}[mode]); }}); });
      bgvSeg.append(b);
    }
    bgv.append(iel('h3', 'verified', 'Background verification (BGV)'), el('p', BGV[data.bgv_mode][1], 'note'), bgvSeg, el('p', data.bgv_source === 'admin' ? 'Chosen here.' : 'Server default, not changed here yet.', 'muted'), bgvHolder, historyOf(data.bgv_history, {on: 'On', paused: 'Paused', skip: 'Off'}));
    grid.append(gate, bgv, screenCard()); root.append(grid, el('h2', 'Gateway keys'));
    if (!data.storage_ready) root.append(el('p', 'To save keys here, set DHASHU_GATEWAY_ENCRYPTION_KEY (the same value) on the admin, app and worker services. Keys in server settings keep working without it.', 'reason-error'));
    const keys = el('div', undefined, 'rules-grid'); for (const g of data.gateways) for (const s of g.slots) keys.append(keyCard(g, s, data)); root.append(keys);
  }
  // Owner switch: block screenshots and screen recording in the member app (default on). The app reads it
  // at launch and on every resume; an app that cannot read it keeps the block on.
  function screenCard() {
    const card = el('section', undefined, 'card rules-card'); const holder = el('div');
    card.dataset.setting = 'screen-protection';
    card.append(iel('h3', 'lock', 'Block screenshots & screen recording'), el('p', 'Loading…', 'muted'));
    api('/api/settings/screen-protection').then((data) => {
      const on = !!data.screen_protection;
      const seg = el('div', undefined, 'rules-seg'); seg.setAttribute('role', 'radiogroup'); seg.setAttribute('aria-label', 'Block screenshots and screen recording');
      for (const [value, label] of [[true, 'On'], [false, 'Off']]) {
        const b = el('button', label, 'rules-seg-btn'); b.type = 'button'; b.setAttribute('role', 'radio'); b.setAttribute('aria-checked', String(value === on));
        b.addEventListener('click', () => { if (value !== on) confirmChange(holder, b, {action: 'screen_protection', danger: !value,
          confirmLabel: value ? 'Block screenshots' : 'Allow screenshots',
          question: value ? 'Block screenshots and screen recording in the app again? Members see it on their next app launch or return to the app.'
            : 'Allow screenshots and screen recording on every screen of the app? Members see it on their next app launch or return to the app.',
          run: async (code, reason) => { await post('/api/settings/screen-protection', {enabled: value, code, reason}); toast(value ? 'Screenshots are blocked in the app' : 'Screenshots are allowed in the app'); }}); });
        seg.append(b);
      }
      card.replaceChildren(iel('h3', 'lock', 'Block screenshots & screen recording'),
        el('p', on ? 'On: members cannot take screenshots or record the screen while signed in (Android). On iPhone the app is covered in the app switcher.' : 'Off: members can take screenshots and record the screen on every page.', 'note'),
        seg, el('p', data.source === 'admin' ? 'Chosen here.' : 'Default (on), not changed here yet.', 'muted'), holder, historyOf(data.history || [], {on: 'On', off: 'Off'}));
    }).catch((error) => { card.replaceChildren(iel('h3', 'lock', 'Block screenshots & screen recording'), el('p', error.message, 'reason-error')); });
    return card;
  }
  function keyCard(g, slot, data) {
    const live = slot.environment === 'live'; const card = el('section', undefined, 'card rules-card pay-keys'); card.dataset.gateway = g.gateway; card.dataset.environment = slot.environment;
    const head = el('div', undefined, 'rules-head'); head.append(iel('h3', 'lock', `${g.name} · ${live ? 'Live' : 'Test'}`), chip(slot.ready ? 'Ready' : 'Incomplete', slot.ready ? 'ok' : 'warn')); if (slot.in_use) head.append(chip('In use', ''));
    const list = el('dl', undefined, 'pay-key-list');
    for (const f of slot.fields) list.append(el('dt', f.label + (f.required ? '' : ' (optional)')), el('dd', f.source === 'admin' ? `Saved ${date(f.updated_at)} by ${f.updated_by || 'an administrator'}` : f.source === 'server' ? 'Set on the server' : 'Not set'));
    const holder = el('div'); holder.setAttribute('role', 'status'); const actions = el('div', undefined, 'reason-actions');
    actions.append(button('Test connection', 'quiet', async (b) => {
      const done = busyButton(b, 'Testing…');
      try { const r = await post('/api/payments/test-connection', {gateway: g.gateway, environment: slot.environment}); holder.replaceChildren(iel('p', r.status === 'ok' ? 'success' : 'warning', r.message, 'provider-status is-' + (r.status === 'ok' ? 'ok' : 'problem'))); }
      catch (error) { holder.replaceChildren(el('p', error.message, 'reason-error')); } finally { done(); }
    }));
    if (data.storage_ready) actions.append(button('Enter keys', 'quiet', (b) => keyForm(g, slot, holder, b)));
    if (slot.fields.some((f) => f.source === 'admin')) actions.append(button('Remove saved keys', 'danger-outline', (b) => removeKeys(g, slot, holder, b)));
    card.append(head, list, actions, holder, el('p', 'Webhook: ' + (g.webhook_url || g.webhook_path), 'note pay-endpoint')); return card;
  }
  function codeForm(holder, opener, {title, inputs, confirmLabel, danger, body, path, saved}) {
    opener.disabled = true; const form = el('form', undefined, 'refund-confirm pay-key-form'); form.autocomplete = 'off'; form.dataset.confirmOpen = 'true'; const code = codeField();
    const error = el('p', '', 'reason-error'); error.setAttribute('role', 'alert'); error.hidden = true;
    const ok = el('button', confirmLabel, danger ? 'danger' : 'primary'); ok.type = 'submit'; const close = () => { form.remove(); opener.disabled = false; opener.focus(); };
    const actions = el('div', undefined, 'reason-actions'); actions.append(ok, button('Cancel', 'quiet', close)); form.append(el('p', title), ...inputs, code.wrap, error, actions); holder.replaceChildren(form);
    const say = (message) => { error.textContent = message; error.hidden = false; };
    form.addEventListener('submit', async (e) => {
      e.preventDefault(); error.hidden = true; const problem = code.problem(); if (problem) { say(problem); code.input.focus(); return; }
      const done = busyButton(ok, 'Saving…'); try { await post(path, {...body(), code: code.input.value.trim()}); form.reset(); toast(saved); await open('settings'); } catch (failure) { done(); code.input.value = ''; say(failure.message); }
    });
    form.querySelector('input')?.focus();
  }
  function keyForm(g, slot, holder, opener) {
    const inputs = slot.fields.map((f) => { const i = plainInput('gateway_' + f.field, 'password'); i.autocomplete = 'new-password'; i.maxLength = 4096; i.dataset.field = f.field; return [f, i]; });
    codeForm(holder, opener, {title: `Paste the ${slot.environment} keys from the ${g.name} dashboard. Leave a box empty to keep what is there. They are encrypted and never shown again.`, confirmLabel: 'Save keys', path: '/api/payments/credentials', saved: 'Keys saved',
      inputs: inputs.map(([f, i]) => field(f.label + (f.required ? '' : ' (optional)'), i)),
      body: () => ({gateway: g.gateway, environment: slot.environment, values: Object.fromEntries(inputs.filter(([, i]) => i.value.trim()).map(([f, i]) => [f.field, i.value.trim()]))})});
  }
  function removeKeys(g, slot, holder, opener) {
    codeForm(holder, opener, {title: `Remove the ${g.name} ${slot.environment} keys saved here? Keys set on the server, if any, are used again.`, inputs: [], confirmLabel: 'Remove saved keys', danger: true, path: '/api/payments/credentials/remove', saved: 'Saved keys removed',
      body: () => ({gateway: g.gateway, environment: slot.environment})});
  }

  window.PaymentsAdmin = {tabs, showDetail, gateway: (name) => GATEWAYS[name] || name, names: (map) => { Object.assign(GATEWAYS, map || {}); },
    showList: () => { tab = 'list'; }, openTab: open, current: () => tab};
})();
