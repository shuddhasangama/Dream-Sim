'use strict';
// provider-levels (owner, 2 Dec 12:16): Provider status in four honest levels, always words + icon,
// never colour alone: OK (green) / Waiting for client (blue) / Restricted, expected (amber) / Problem (red).
// Nothing runs until Check now (same limit, same audit); the last known result per provider is read from
// the access audit (GET /api/providers/levels), so opening the page calls no provider. Keys never shown.
(function () {
  if (typeof ICON_PATHS === 'object' && !ICON_PATHS.clock) ICON_PATHS.clock = '<circle class="f" cx="12" cy="12" r="8.5"/><path class="cut" d="M12 7.5V12l3 2"/>';
  const LEVEL_ICON = {ok: 'success', waiting_client: 'clock', restricted: 'warning', problem: 'no'};
  const LEVEL_WORDS = {ok: 'OK', waiting_client: 'Waiting for client', restricted: 'Restricted, expected', problem: 'Problem'};
  const ITEM_ICON = (i) => (i.ok ? 'check' : i.kind === 'client' ? 'clock' : i.kind === 'whitelist' ? 'warning' : 'no');
  const ago = (s) => { s = Math.max(0, Math.floor(Date.now() / 1000) - s); return s < 7200 ? `${Math.max(1, Math.floor(s / 60))} min ago` : s < 172800 ? `${Math.floor(s / 3600)} h ago` : `${Math.floor(s / 86400)} days ago`; };

  function levelChip(level, label) {
    const lv = LEVEL_WORDS[level] ? level : 'problem';
    const chip = el('span', undefined, 'level-chip lvl-' + lv);
    chip.append(icon(LEVEL_ICON[lv]), el('span', label || LEVEL_WORDS[lv]));
    return chip;
  }

  function result(box, r) {
    box.replaceChildren();
    const level = r.level || (r.status === 'ok' ? 'ok' : 'problem');
    const head = el('div', undefined, 'provider-head');
    head.append(levelChip(level, r.status === 'not_configured' ? 'Problem · not configured' : r.level_label));
    box.append(head);
    if (r.summary) box.append(el('p', r.summary, 'provider-summary'));
    if (r.note) box.append(el('p', r.note, 'provider-note muted'));
    const list = el('ul', undefined, 'provider-items');
    for (const i of r.items || []) {
      const li = el('li', undefined, i.ok ? 'is-ok' : 'is-' + (i.kind || 'problem'));
      li.append(iel('strong', ITEM_ICON(i), i.label));
      if (i.detail) li.append(el('span', ' · ' + i.detail));
      if (i.fix) li.append(el('span', ' · Fix: ' + i.fix, 'provider-fix'));
      list.append(li);
    }
    box.append(list);
    if (r.latency_ms !== undefined) box.append(el('p', `${r.latency_ms} ms · checked ${date(r.checked_at || Math.floor(Date.now() / 1000))}`, 'muted'));
  }

  function legend() {
    const box = el('div', undefined, 'level-legend');
    box.setAttribute('role', 'list');
    box.setAttribute('aria-label', 'What the levels mean');
    const text = {ok: 'nothing to do', waiting_client: "the client must switch something on; what works today keeps working",
      restricted: 'the provider limits this check by design; the real use works', problem: 'something we must fix'};
    for (const k of Object.keys(LEVEL_WORDS)) { const item = el('span', undefined, 'level-legend-item'); item.setAttribute('role', 'listitem'); item.append(levelChip(k), el('span', ' ' + text[k], 'muted')); box.append(item); }
    return box;
  }

  // Refresh local records only. Only the owner click may queue a provider lookup.
  function transactions(card, provider) {
    const picker = el('select');
    picker.setAttribute('aria-label', (providerNames[provider] || provider) + ' transaction');
    picker.className = 'transaction-picker';
    const details = el('div', undefined, 'provider-result');
    const button = el('button', 'Check now');
    const notice = el('p', '', 'muted');
    notice.setAttribute('role', 'status');
    button.disabled = true;
    picker.hidden = true;
    card.append(picker, details, button, notice);
    let rows = [], sending = false, version = 0, selected = false;
    function show(message) {
      const item = rows.find(row => row.transaction_id === picker.value);
      button.disabled = sending || !item?.enabled;
      details.replaceChildren();
      if (!item) {
        details.append(el('p', message || 'Waiting for a transaction reference.', 'muted'));
        return;
      }
      details.append(el('p', 'Transaction ID · ' + item.transaction_id),
        el('p', 'Status · ' + item.status.replaceAll('_', ' ')),
        el('p', 'Initiated · ' + date(item.initiated_at), 'muted'),
        el('p', 'Last checked · ' + date(item.last_checked_at), 'muted'));
      if (item.reason) details.append(el('p', item.reason, 'muted'));
    }
    picker.addEventListener('change', () => { selected = true; notice.textContent = ''; show(); });
    async function refresh() {
      const request = ++version;
      try {
        const data = await api('/api/providers/transactions/' + provider);
        if (request !== version) return;
        if (!Array.isArray(data?.transactions) || !data.transactions.every(item =>
          typeof item?.transaction_id === 'string' && item.transaction_id.trim() &&
          typeof item.label === 'string' && typeof item.status === 'string' &&
          typeof item.enabled === 'boolean')) {
          throw new Error('Transaction status unavailable. The list will refresh automatically.');
        }
        const previous = picker.value;
        rows = data.transactions;
        picker.hidden = !rows.length;
        picker.replaceChildren(...rows.map(item => {
          const option = el('option', item.label + ' · ' + item.transaction_id);
          option.value = item.transaction_id;
          return option;
        }));
        if (selected && rows.some(item => item.transaction_id === previous)) picker.value = previous;
        else {
          selected = false;
          const eligible = rows.find(item => item.enabled);
          if (eligible) picker.value = eligible.transaction_id;
          if (picker.value !== previous) notice.textContent = '';
        }
        show(data.message);
      } catch (error) {
        if (request !== version) return;
        rows = []; picker.replaceChildren(); picker.hidden = true; show(error.message);
      }
    }
    button.addEventListener('click', async () => {
      if (button.disabled || sending || !picker.value) return;
      ++version;
      selected = true;
      sending = picker.disabled = button.disabled = true;
      notice.textContent = 'Requesting status…';
      try {
        await api('/api/providers/check', {method: 'POST', body: JSON.stringify({provider, transaction_id: picker.value})});
        notice.textContent = 'Refresh requested. Status updates automatically.';
      } catch (error) { notice.textContent = error.message; }
      finally { sending = picker.disabled = false; await refresh(); }
    });
    async function tick() {
      if (!card.isConnected) return;
      if (!document.hidden && !sending && document.activeElement !== picker) await refresh();
      if (card.isConnected) setTimeout(tick, 15000);
    }
    tick();
  }

  async function render(data) {
    const root = $('report');
    root.append(el('p', `Signzy and PayU show up to 20 records each, pending first. The list refreshes locally every 15 seconds. Check now requests status for the selected transaction. Up to ${data.check_limit || 20} checks per ${data.check_window_minutes || 10} minutes${data.avatar_test_limit ? ` (the avatar test image, which costs money: ${data.avatar_test_limit})` : ''}; every check is recorded in the access audit.`, 'muted'));
    root.append(legend());
    let last = {};
    try { last = (await api('/api/providers/levels')).last || {}; } catch { /* the cards still work without it */ }
    for (const key of data.providers) {
      const card = el('section', undefined, 'card provider-card');
      card.dataset.provider = key;
      card.append(el('h2', providerNames[key] || key));
      if (key === 'signzy') {
        root.append(card);
        transactions(card, key);
        continue;
      }
      if (key === 'payu') { root.append(card); transactions(card, key); }   // PayU: its payments to check, then the key check below
      const box = el('div', undefined, 'provider-result');
      box.setAttribute('aria-live', 'polite');
      const known = last[key];
      if (known) { const p = el('p', undefined, 'provider-last'); p.append(el('span', 'Last check: ', 'muted'), levelChip(known.level, known.level_label), el('span', ' · ' + ago(known.checked_at), 'muted')); box.append(p); }
      else box.append(el('p', 'Not checked yet.', 'muted'));
      const button = el('button', 'Check now');
      button.type = 'button';
      button.addEventListener('click', async () => {
        button.disabled = true; button.textContent = 'Checking…'; box.setAttribute('aria-busy', 'true');
        try { result(box, await api('/api/providers/check', {method: 'POST', body: JSON.stringify({provider: key})})); }
        catch (error) { box.replaceChildren(el('p', error.message, 'provider-status is-problem')); }
        finally { box.removeAttribute('aria-busy'); button.disabled = false; button.textContent = 'Check now'; }
      });
      card.append(button);
      const extra = (label, path, show) => { const b = el('button', label, 'quiet'); b.type = 'button'; b.addEventListener('click', async () => { b.disabled = true; const old = b.textContent; b.textContent = 'Working…'; try { show(await api(path, {method: 'POST', body: '{}'})); } catch (error) { box.replaceChildren(el('p', error.message, 'provider-status is-problem')); } finally { b.disabled = false; b.textContent = old; } }); card.append(b); };
      if (key === 'firebase') extra('Send test push to my phone', '/api/providers/test-push', (r) => box.replaceChildren(iel('p', r.result === 'sent' ? 'success' : 'warning', r.detail)));
      if (key === 'sentry') extra('Send Sentry test', '/api/providers/sentry-test', (r) => box.replaceChildren(iel('p', r.sent ? 'success' : 'warning', r.sent ? `Sent. Event id ${r.event_id}. ${r.detail}` : `${r.detail}${r.fix ? ' · Fix: ' + r.fix : ''}`)));
      if (key === 'openai_images') extra('Test avatar (built-in sample picture)', '/api/providers/test-avatar', (r) => { box.replaceChildren(iel('p', r.result === 'ok' ? 'success' : 'warning', r.detail + (r.latency_ms ? ` · ${r.latency_ms} ms` : ''))); if (r.image) { const img = el('img'); img.src = r.image; img.alt = 'Sample avatar generated from the built-in picture'; img.className = 'provider-avatar'; box.append(img); } });
      card.append(box);
      root.append(card);
    }
    if (!data.owner_member_set) root.append(el('p', 'To send a test push to your phone, set DHASHU_OWNER_MEMBER_ID to your own member id on dhashu-admin.', 'muted'));
    $('updated').textContent = 'Updated ' + date(data.generated_at);
    $('pagination').hidden = true;
  }

  window.ProvidersAdmin = {render, result, levelChip, LEVEL_WORDS, LEVEL_ICON};
})();
