// quick-fixes item 15 (owner, 2 Dec): Verification › Verification rules. One card per background check with
// Required / Optional / Off and Auto-pass / Always review, locked cards for the fixed identity steps, a sticky
// "unsaved changes" footer, a review sheet (old → new, impact preview, reason, fresh authenticator code, typed
// CONFIRM in live mode for Court / FIR) and a History tab with Restore. The server enforces every rule again.
(function () {
  const REQ = [['required', 'Required'], ['optional', 'Optional'], ['off', 'Off']];
  // quick-fixes item 19: 'private' is not in the admin icon set, so the DigiLocker details card had no icon. 'receipt' (a
  // document) is our own shared drawing.
  const ICON = {court: 'verified', fir: 'verified', employment: 'payment', documents: 'receipt'};
  let page = null, draft = null, tab = 'rules';
  // quick-fixes item 19: what the owner actually touched on this page. The save sends it, and the server refuses a
  // save that would change anything else (e.g. a review mode flipped by a wrong default).
  let touched = new Set();
  const touch = (key, field) => touched.add(key + '.' + field);
  const declared = () => [...touched].map((t) => { const [key, field] = t.split('.'); return {key, field}; })
    .filter(({key, field}) => JSON.stringify(draft[key]?.[field]) !== JSON.stringify(page.rules[key]?.[field]));
  // One switch row for every on / off setting: the label and a short hint on the left, the switch on the right.
  function switchRow({label, hint, checked, aria, onChange, cls = ''}) {
    const row = el('label', undefined, 'switch-row rules-switch ' + cls);
    const text = el('span', undefined, 'rules-switch-text'); text.append(el('strong', label), el('small', hint, 'note'));
    const input = el('input'); input.type = 'checkbox'; input.setAttribute('role', 'switch'); input.checked = checked;
    input.setAttribute('aria-label', aria); input.addEventListener('change', () => onChange(input.checked));
    row.append(text, input); return row;
  }
  const clone = (v) => JSON.parse(JSON.stringify(v));
  const when = (epoch) => (epoch ? (window.date ? date(epoch) : new Date(epoch * 1000).toLocaleString('en-IN', {timeZone: 'Asia/Kolkata'})) : '—');
  const changed = () => JSON.stringify(draft) !== JSON.stringify(page.rules);

  function segmented(name, value, options, onPick) {
    const group = el('div', undefined, 'rules-seg'); group.setAttribute('role', 'radiogroup'); group.setAttribute('aria-label', name);
    options.forEach(([v, label], i) => {
      const b = el('button', label, 'rules-seg-btn'); b.type = 'button'; b.setAttribute('role', 'radio');
      b.setAttribute('aria-checked', String(v === value)); b.tabIndex = v === value ? 0 : -1;
      b.addEventListener('click', () => onPick(v));
      b.addEventListener('keydown', (e) => {
        if (!['ArrowLeft', 'ArrowRight'].includes(e.key)) return; e.preventDefault();
        const next = options[(i + (e.key === 'ArrowRight' ? 1 : options.length - 1)) % options.length][0]; onPick(next);
        requestAnimationFrame(() => group.querySelector('[aria-checked="true"]')?.focus());
      });
      group.append(b);
    });
    return group;
  }

  function stepCard(step) {
    // Employment screening switched off on the server (DHASHU_EMPLOYMENT_CHECK_ENABLED): a locked card, no controls.
    // The saved setting is kept unchanged in every save, so switching it back on needs no re-plumbing.
    if (step.switched_off) {
      const off = el('section', undefined, 'card rules-card is-locked'); off.dataset.step = step.key;
      off.append(iel('h3', 'lock', step.label), el('p', step.what, 'note rules-off'));
      return off;
    }
    const rule = draft[step.key];
    const card = el('section', undefined, 'card rules-card'); card.dataset.step = step.key;
    const head = el('div', undefined, 'rules-head'); head.append(iel('h3', ICON[step.key] || 'verified', step.label));
    if (step.cost) head.append(el('span', `about ${window.F ? window.F.money(step.cost * 100) : '₹' + step.cost} per member`, 'chip'));
    card.append(head, el('p', step.what, 'note'));
    card.append(segmented(step.label + ': requirement', rule.requirement, REQ, (v) => { draft[step.key].requirement = v; touch(step.key, 'requirement'); paint(); }));
    if (step.key === 'employment' && rule.requirement !== 'off') {
      card.append(segmented('Employment: who', rule.scope, [['salaried', 'Salaried only'], ['everyone', 'Everyone']], (v) => { draft.employment.scope = v; touch('employment', 'scope'); paint(); }));
    }
    if (rule.requirement !== 'off') {
      // quick-fixes item 19 (root cause): this switch is labelled "Auto-pass clean results" but was checked only when
      // review === 'manual', so the default (auto) showed OFF. It now shows the server's value: ON = auto.
      card.append(switchRow({label: 'Auto-pass clean results', cls: 'rules-review',
        hint: rule.review === 'auto' ? 'A clean result passes by itself; anything found goes to a person.' : 'Off: a person reviews every result.',
        checked: rule.review === 'auto', aria: step.label + ': auto-pass clean results',
        onChange: (on) => { draft[step.key].review = on ? 'auto' : 'manual'; touch(step.key, 'review'); paint(); }}));
    } else card.append(el('p', 'Off: not started for new members, no charge, hidden from members, never blocks.', 'note rules-off'));
    return card;
  }

  function fixedCard(f) {
    const card = el('section', undefined, 'card rules-card is-locked');
    card.append(iel('h3', 'lock', f.label), el('p', 'Always required. ' + f.reason, 'note'));
    return card;
  }

  function footer() {
    // next-fixes item 6: the bar is dark (on-dark): Discard is a light outline, Review changes the terracotta primary.
    const bar = el('div', undefined, 'rules-footer on-dark'); bar.setAttribute('role', 'region'); bar.setAttribute('aria-label', 'Unsaved changes');
    const review = el('button', 'Review changes', 'primary'); review.type = 'button';
    const discard = el('button', 'Discard', 'quiet'); discard.type = 'button';
    discard.addEventListener('click', () => { draft = clone(page.rules); touched = new Set(); paint(); });
    review.addEventListener('click', () => reviewSheet({rules: draft}, review));
    bar.append(el('strong', 'You have unsaved changes'), review, discard);
    return bar;
  }

  async function reviewSheet(change, opener, restoreVersion) {
    document.querySelector('.rules-sheet')?.remove();
    const sheet = el('section', undefined, 'card rules-sheet'); sheet.setAttribute('role', 'dialog'); sheet.setAttribute('aria-label', 'Review rule changes');
    sheet.append(el('h2', restoreVersion !== undefined ? `Restore version ${restoreVersion}` : 'Review changes'), el('p', 'Checking what this change does now…', 'note'));
    $('report').append(sheet); sheet.scrollIntoView({block: 'nearest', behavior: 'smooth'});
    const rules = restoreVersion !== undefined ? (restoreVersion === 0 ? page.defaults : page.history.find((h) => h.version === restoreVersion)?.rules) : change.rules;
    let preview;
    try { preview = await api('/api/verification/rules/preview', {method: 'POST', body: JSON.stringify({rules})}); }
    catch (error) { sheet.replaceChildren(el('h2', 'Review changes'), el('p', error.message, 'reason-error')); return; }
    sheet.replaceChildren(el('h2', restoreVersion !== undefined ? `Restore version ${restoreVersion}` : 'Review changes'));
    const diff = el('ul', undefined, 'rules-diff');
    for (const d of preview.diff) diff.append(el('li', `${d.step} · ${d.setting}: ${d.from} → ${d.to}`));
    if (!preview.diff.length) diff.append(el('li', 'Nothing changes.'));
    const mine = restoreVersion !== undefined ? null : new Set(declared().map((d) => d.key + '.' + d.field));
    const unexpected = mine ? preview.diff.filter((d) => !mine.has(d.key + '.' + d.field)) : [];
    const count = el('p', `${preview.diff.length} change${preview.diff.length === 1 ? '' : 's'}`, 'note rules-change-count');
    const impact = el('ul', undefined, 'rules-impact');
    impact.append(el('li', `Members verified by this change now: ${preview.verify_now}`));
    for (const n of preview.new_checks) impact.append(el('li', `${n.members} member${n.members === 1 ? '' : 's'} will need a new ${n.step} check`));
    if (preview.cost_estimate_inr) impact.append(el('li', `Estimated new check cost: ${window.F ? window.F.money(preview.cost_estimate_inr * 100) : '₹' + preview.cost_estimate_inr}`));
    impact.append(el('li', 'Verified members are never un-verified by a rule change.'));
    const weakening = page.live && preview.diff.some((d) => ['court', 'fir'].includes(d.key) && d.setting === 'Requirement' && d.from === 'Required');
    const field = reasonField('rules', 'Reason (optional, kept in the history and the audit)');
    const codeLabel = el('label', 'Authenticator code (6 digits)', 'reason-label'); const code = el('input'); code.inputMode = 'numeric'; code.autocomplete = 'one-time-code';
    code.maxLength = 6; code.className = 'rules-code'; code.id = 'rules-code'; codeLabel.htmlFor = 'rules-code';
    let confirmInput = null;
    const parts = [el('h3', 'What changes'), count, diff, el('h3', 'What it does now'), impact, field.wrap, codeLabel, code];
    if (unexpected.length) parts.unshift(el('p', 'This would also change settings you did not touch: ' + unexpected.map((d) => `${d.step} ${d.setting}`).join(', ') + '. Discard and try again.', 'reason-error'));
    if (weakening) {
      const l = el('label', 'Live mode: type CONFIRM to make Court or FIR optional or off', 'reason-label rules-live-warn'); confirmInput = el('input'); confirmInput.id = 'rules-confirm'; l.htmlFor = 'rules-confirm';
      parts.push(l, confirmInput);
    }
    const ok = el('button', 'Confirm'); ok.type = 'button'; const cancel = el('button', 'Cancel', 'quiet'); cancel.type = 'button';
    cancel.addEventListener('click', () => { sheet.remove(); opener?.focus(); });
    if (unexpected.length) ok.disabled = true;
    ok.addEventListener('click', async () => {
      if (!field.check()) return;
      if (!/^\d{6}$/.test(code.value)) { field.fail('Enter the 6-digit code from your authenticator app.'); code.focus(); return; }
      const done = busyButton(ok, 'Saving…'); cancel.disabled = true;
      const body = {...(restoreVersion !== undefined ? {version: restoreVersion} : {rules: change.rules, changes: declared()}), code: code.value, reason: field.value(),
        ...(confirmInput ? {confirm: confirmInput.value.trim()} : {})};
      try {
        const r = await api(restoreVersion !== undefined ? '/api/verification/rules/restore' : '/api/verification/rules', {method: 'POST', body: JSON.stringify(body)});
        toast(`Saved version ${r.version}. ${r.applied?.verified ? r.applied.verified + ' member(s) verified now.' : ''}`.trim());
        await load();
      } catch (error) { done(); cancel.disabled = false; field.fail(error.message); }
    });
    const actions = el('div', undefined, 'reason-actions'); actions.append(ok, cancel);
    sheet.append(...parts, actions); code.focus();
  }

  function historyTab(root) {
    if (!page.history.length) { root.append(el('p', 'No changes yet: the default rules apply (the behaviour before this page existed).', 'empty')); return; }
    for (const h of page.history) {
      const card = el('section', undefined, 'card rules-version');
      card.append(el('h3', `Version ${h.version} · ${when(h.created_at)} · ${h.created_by}`), el('p', 'Reason: ' + (h.reason || '—'), 'note'));
      const list = el('ul', undefined, 'rules-diff'); for (const d of h.diff) list.append(el('li', `${d.step} · ${d.setting}: ${d.from} → ${d.to}`)); card.append(list);
      if (h.version !== page.version) { const b = el('button', 'Restore this version', 'quiet'); b.type = 'button'; b.addEventListener('click', () => reviewSheet(null, b, h.version)); card.append(b); }
      root.append(card);
    }
    if (page.version !== 0) { const b = el('button', 'Restore the default rules', 'quiet'); b.type = 'button'; b.addEventListener('click', () => reviewSheet(null, b, 0)); root.append(b); }
  }

  function paint() {
    const root = $('report'); root.replaceChildren();
    const top = el('div', undefined, 'rules-top');
    top.append(el('span', page.live ? 'Live' : 'Test', 'chip rules-env ' + (page.live ? 'bad' : 'ok')),
      el('span', page.version ? `Version ${page.version} · last changed ${when(page.changed_at)} by ${page.changed_by || 'the owner'}` : 'Default rules (nothing changed yet)', 'note'));
    if (page.live) top.append(el('p', 'Live mode: making Court or FIR optional or off also needs you to type CONFIRM.', 'rules-live-warn'));
    const tabs = el('div', undefined, 'rules-tabs'); tabs.setAttribute('role', 'tablist');
    for (const [k, label] of [['rules', 'Rules'], ['history', 'History']]) {
      const b = el('button', label, 'rules-tab'); b.type = 'button'; b.setAttribute('role', 'tab'); b.setAttribute('aria-selected', String(tab === k));
      b.addEventListener('click', () => { tab = k; paint(); }); tabs.append(b);
    }
    root.append(top, tabs);
    if (tab === 'history') { historyTab(root); return; }
    const grid = el('div', undefined, 'rules-grid');
    for (const s of page.steps) grid.append(stepCard(s));
    const final = el('section', undefined, 'card rules-card'); final.dataset.step = 'final_approval';
    final.append(iel('h3', 'check', 'Final human approval'), el('p', 'When on, every member waits for your Approve even when every check passed.', 'note'));
    final.append(switchRow({label: 'Final human approval', aria: 'Final human approval', checked: !!draft.final_approval.enabled,
      hint: draft.final_approval.enabled ? 'On: members wait for your Approve.' : 'Off: members are verified when every required check passes.',
      onChange: (on) => { draft.final_approval.enabled = on; touch('final_approval', 'enabled'); paint(); }}));
    grid.append(final);
    root.append(grid, el('h2', 'Always required'));
    const fixed = el('div', undefined, 'rules-grid'); for (const f of page.fixed) fixed.append(fixedCard(f)); root.append(fixed);
    if (changed()) root.append(footer());
    $('pagination').hidden = true;
  }

  window.renderRulesPage = function (data) {
    page = data; draft = clone(data.rules); touched = new Set();
    paint();
    $('updated').textContent = 'Updated ' + when(data.generated_at);
  };
})();
