'use strict';
// bgv-results "Verification page" + "Resets merged" (owner, 2 Dec): Admin › Verification & errors shows
// MEMBERS, not provider operations. Loaded after dashboard.js and called from render() (one-line hook);
// uses its globals: el, iel, icon, api, toast, fail, table, date, plain, openMember, F (AdminFormat), countUp.
//  1. Summary chips (distinct members) that filter the lists below.
//  2. "Needs your action": one card per member, oldest wait first, one row per check with a plain chip and
//     only the buttons that apply (owner). Every action: confirm + reason (optional, up to 1,000), busy, toast, the card
//     updates in place and shows "Verified" when the member passed. Reset this step only where allowed.
//  3. "Members in progress": compact rows (member's turn / working / waiting for our team / failed).
//  4. Provider pauses and Recent application errors (last 7 days; Show older), each its own section.
//  5. Technical detail (per check type) and Recent resets, collapsed.
// Plain words only: no raw codes, no provider text, no documents; long lists end with "+N more".
(function () {
  // 4 Dec: 'signzy' = held only by an active Signzy pause (not stuck, nothing to reset); the card's own
  // line says which ("Waiting for Signzy credits"), with the exact pause code beside it for operators.
  const TURN = {member: ["Member's turn", 'member'], working: ['Working…', 'working'], team: ['Waiting for our team', 'team'], failed: ['Failed', 'failed'],
    signzy: ['Waiting for Signzy', 'working']};
  const ACTION = {recheck: 'Re-check result', satisfied: 'Satisfied', not_satisfied: 'Not satisfied', waived: 'Waive'};
  const CHIPS = [['waiting_for_team', 'Waiting for our team', 'needs'], ['members_turn', "Member's turn", 'member'], ['working', 'Working', 'working'],
    ['waiting_for_signzy', 'Waiting for Signzy', 'signzy'],
    ['failed', 'Failed', 'failed'], ['verified_today', 'Verified today', null]];
  let filter = null;                 // a summary chip narrows "Members in progress"
  const openSections = new Set();    // collapsed sections the admin opened stay open across Refresh
  let resetsNote = false;

  function words(list, max = 3) {    // never truncate mid-word: whole items, then "+N more"
    const shown = list.slice(0, max).join(' · ');
    return list.length > max ? `${shown} · +${list.length - max} more` : shown;
  }
  function memberLink(card) {
    const b = el('button', H.shortId(card.user_id, 18), 'link member-link');
    b.type = 'button'; b.setAttribute('aria-label', 'Open member ' + card.user_id);
    b.addEventListener('click', () => openMember(card.user_id));
    return b;
  }
  function fold(id, title, build) {
    const d = el('details', undefined, 'card vfold'); d.id = id;
    const s = el('summary'); s.append(el('h2', title)); d.append(s);
    d.open = openSections.has(id);
    d.addEventListener('toggle', () => { if (d.open) openSections.add(id); else openSections.delete(id); });
    const body = el('div', undefined, 'vfold-body'); d.append(body); build(body);
    return d;
  }

  // quick-fixes bug 3: the shared reason confirm (dashboard.js reasonConfirm): optional reason with a default,
  // up to 1,000 characters, busy Confirm, and any error under the box instead of silently at the top of the page.
  function confirmBox(row, what, extra, send, action) {
    const buttons = [...row.querySelectorAll('.vactions button')]; buttons.forEach((b) => { b.disabled = true; });
    let extraLine = null;
    if (extra) { extraLine = el('label', undefined, 'toggle-line'); extraLine.append(extra, el('span', 'I checked with Signzy that nothing completed and nothing was charged')); }
    reasonConfirm(row, {action, cls: 'bgv-confirm', question: what, confirmLabel: 'Confirm', extra: extraLine,
      check: () => (extra && !extra.checked ? 'Tick the box to confirm you checked with the provider first.' : null),
      onClose: () => buttons.forEach((b) => { b.disabled = false; }), run: send});
  }

  async function afterAction(cardEl, card, result, said) {
    toast(said);
    if (result && result.overall_label === 'Verified') {
      cardEl.classList.add('is-verified'); cardEl.replaceChildren();
      const done = el('div', undefined, 'verified-moment'); done.setAttribute('role', 'status');
      done.append(icon('check'), el('strong', 'Verified'), el('span', ` ${card.user_id} passed every required check.`));
      cardEl.append(done); return;
    }
    // Re-read the board and replace only this card, in place.
    try {
      const board = await api('/api/verification/board');
      const fresh = (board.needs_action || []).find((c) => c.user_id === card.user_id);
      if (fresh) cardEl.replaceWith(needCard(fresh, board.can_act));
      else { cardEl.replaceChildren(el('p', `${card.user_id}: nothing left for you here. ${result?.overall_label || ''}`, 'muted')); }
    } catch (error) { fail(error); }
  }

  function needCard(card, canAct) {
    const box = el('section', undefined, 'card vcard'); box.dataset.user = card.user_id;
    const head = el('div', undefined, 'vcard-head');
    head.append(memberLink(card));
    const meta = [card.phone, card.city || 'City not chosen yet', card.waiting ? 'waiting ' + card.waiting : null].filter(Boolean).join(' · ');
    head.append(el('span', meta, 'muted'), el('span', card.stage, 'chip stage'));
    box.append(head);
    if (card.blockers?.length) box.append(el('p', 'Blocked by: ' + words(card.blockers), 'vblockers'));
    // next-fixes item 3: an optional check never blocks: it is listed for information only.
    if (card.info?.length) box.append(iel('p', 'eye', 'For information: ' + words(card.info), 'vinfo-line'));
    for (const c of card.checks || []) {
      const row = el('div', undefined, 'vrow'); row.dataset.check = c.check;
      const title = el('div', undefined, 'vrow-title');
      title.append(el('strong', c.label), el('span', c.words, 'chip tone-' + c.tone));
      if (!c.required && c.check === 'employment') title.append(el('span', 'not required', 'note'));
      row.append(title);
      if (c.next_step && c.tone !== 'done') row.append(el('p', c.next_step, 'note'));
      if (canAct && c.actions?.length) {
        const acts = el('div', undefined, 'vactions');
        for (const a of c.actions) {
          const b = el('button', ACTION[a], a === 'not_satisfied' ? 'danger' : a === 'waived' ? 'quiet' : '');
          b.type = 'button'; b.dataset.action = a;
          b.addEventListener('click', () => confirmBox(row, a === 'recheck' ? `Re-check the ${c.label} result: no new search, no extra charge.` : a === 'waived' ? `Waive ${c.label} for this member (an owner exception).` : `Record "${ACTION[a]}" for ${c.label}.`, null,
            async (reason) => {
              const r = a === 'recheck'
                ? await api('/api/verification/recheck', {method: 'POST', body: JSON.stringify({user_id: card.user_id, request_id: c.request_id, reason})})
                : await api('/api/verification/review', {method: 'POST', body: JSON.stringify({user_id: card.user_id, check: c.check, decision: a, reason})});
              await afterAction(box, card, r, a === 'recheck' ? (r.mode === 'reevaluate' ? 'Saved answer re-read' : 'Result lookup queued') : 'Decision saved');
            }, a));
          acts.append(b);
        }
        if (c.actions.includes('recheck')) acts.append(el('span', 'No new search, no extra charge.', 'note'));
        row.append(acts);
      } else if (c.no_reset && ['action', 'team'].includes(c.tone)) {
        const info = el('span', undefined, 'vinfo'); info.append(icon('eye'), el('span', 'No reset: ' + c.no_reset)); row.append(info);
      }
      box.append(row);
    }
    for (const r of canAct ? card.resets || [] : []) {
      const row = el('div', undefined, 'vrow vreset'); row.dataset.reset = r.step;
      const title = el('div', undefined, 'vrow-title'); title.append(el('strong', r.label), el('span', 'Stuck', 'chip tone-action'));
      row.append(title);
      if (r.reason) row.append(el('p', r.reason, 'note'));
      if (r.next_action) row.append(el('p', r.next_action, 'note'));
      // dec3 phone fixes (A3): the last provider attempt (status, code, provider line, trace id; nothing personal).
      if (r.last_attempt) row.append(el('p', 'Last attempt: ' + attemptLine(r.last_attempt), 'note last-attempt'));
      const acts = el('div', undefined, 'vactions'); const b = el('button', 'Reset this step', 'danger'); b.type = 'button';
      b.addEventListener('click', () => { const check = el('input'); check.type = 'checkbox';
        confirmBox(row, `Reset ${r.label} for this member. Nothing is sent to the provider; the member can start this step again.`, check, async (reason) => {
          await api('/api/verification/reset', {method: 'POST', body: JSON.stringify({user_id: card.user_id, step: r.step, reason, provider_checked: true})});
          await afterAction(box, card, null, 'Step reset');
        }, 'reset'); });
      acts.append(b); row.append(acts); box.append(row);
    }
    return box;
  }

  function attemptLine(a) {
    const parts = [a.http_status ? 'HTTP ' + a.http_status : 'no HTTP answer', a.error_code || 'no error code'];
    if (a.provider_message) parts.push('“' + a.provider_message + '”');
    if (a.trace_id) parts.push('trace ' + a.trace_id);
    return parts.join(' · ');
  }

  function progressRow(card) {
    const li = el('li', undefined, 'vprogress'); li.dataset.turn = card.turn;
    const [label, tone] = TURN[card.turn] || TURN.working;
    const chip = el('span', card.turn === 'signzy' && card.signzy_wait ? card.signzy_wait : label, 'chip turn-' + tone);
    if (card.pause_code) chip.title = 'Pause code: ' + card.pause_code;   // the exact code, for operators
    li.append(memberLink(card), el('span', card.stage, 'muted'), chip);
    if (card.city) li.append(el('span', card.city, 'muted'));
    return li;
  }

  function renderBoard(slot, board) {
    slot.removeAttribute('aria-busy'); slot.replaceChildren();
    const chips = el('div', undefined, 'vchips'); chips.setAttribute('role', 'group'); chips.setAttribute('aria-label', 'Members by situation');
    for (const [key, label, target] of CHIPS) {
      const value = board.counts?.[key] ?? 0;
      const chip = el(target ? 'button' : 'span', undefined, 'vchip' + (filter === target && target ? ' is-on' : ''));
      chip.append(countUp(el('strong'), value), el('span', ' ' + label));
      if (target) {
        chip.type = 'button'; chip.setAttribute('aria-pressed', String(filter === target));
        chip.addEventListener('click', () => {
          filter = filter === target ? null : target; renderBoard(slot, board);
          if (filter === 'needs') document.getElementById('needs-action')?.scrollIntoView({behavior: reduceMotion() ? 'auto' : 'smooth', block: 'start'});
        });
      }
      chips.append(chip);
    }
    slot.append(chips);
    if (board.rule) slot.append(el('p', board.rule, 'rule-line muted'));
    const needs = el('section', undefined, 'vsection'); needs.id = 'needs-action';
    const nh = el('h2', `Needs your action (${F.num(board.needs_action.length)})`); needs.append(nh);
    if (resetsNote) { needs.append(iel('p', 'warning', 'Resets are now on this page: “Reset this step” appears on a member’s card when a step can be reset.', 'warn-line resets-note')); resetsNote = false; }
    if (!board.needs_action.length) needs.append(el('p', 'Nobody is waiting for you.', 'empty'));
    for (const card of board.needs_action) needs.append(needCard(card, board.can_act));
    slot.append(needs);
    if (filter !== 'needs') {
      const rows = board.in_progress.filter((c) => !filter || c.turn === filter);
      const prog = el('section', undefined, 'vsection'); prog.id = 'members-in-progress';
      prog.append(el('h2', `Members in progress (${F.num(rows.length)})`));
      if (!rows.length) prog.append(el('p', filter ? 'No members in this group.' : 'No members are part-way through verification.', 'empty'));
      else { const ul = el('ul', undefined, 'vprogress-list'); for (const c of rows) ul.append(progressRow(c)); prog.append(ul); }
      slot.append(prog);
    }
    if (board.truncated) slot.append(el('p', 'Showing the first members only. Use Users to find someone else.', 'muted'));
  }

  function technical(data, body) {
    const rows = (data.rows || []).map((r) => ({check: r.label || r.operation, environment: r.environment, state: r.state, checks: r.checks, _operation: r.operation}));
    if (!rows.length) { body.append(el('p', 'No check records yet.', 'empty')); return; }
    const report = document.getElementById('report'); const before = report.children.length;
    table('', rows.map(({_operation, ...rest}) => rest));
    const made = [...report.children].slice(before); body.append(...made);
    // The count opens the records of that check type (operation id kept internally).
    body.querySelectorAll('td[data-field="checks"] button').forEach((b, i) => {
      const r = rows[i]; const fresh = b.cloneNode(true); b.replaceWith(fresh);
      fresh.addEventListener('click', () => { checkFilter = {operation: r._operation, environment: (data.rows[i] || {}).environment, state: r.state}; page = 1; applyChrome(); load(); });
    });
  }

  function errorsSection(data) {
    const sec = el('section', undefined, 'vsection'); sec.id = 'recent-errors';
    sec.append(el('h2', 'Recent application errors'));
    const report = document.getElementById('report');
    if (!data.errors?.length) sec.append(el('p', data.errors_window === 'all' ? 'No errors recorded.' : 'No errors in the last 7 days.', 'empty'));
    else {
      const before = report.children.length;
      table('', data.errors.map((e) => ({reference: e.reference, occurred_at: e.occurred_at, where: e.where, member: e.user_id || '—', error_type: e.error_type})));
      sec.append(...[...report.children].slice(before));
    }
    if (data.errors_window !== 'all' && data.older_errors) {
      const more = el('button', `Show older (${F.num(data.older_errors)})`, 'quiet'); more.type = 'button';
      more.addEventListener('click', () => { window.verificationErrorsAll = true; load(); }); sec.append(more);
    } else if (data.errors_window === 'all') {
      const less = el('button', 'Last 7 days only', 'quiet'); less.type = 'button';
      less.addEventListener('click', () => { window.verificationErrorsAll = false; load(); }); sec.append(less);
    }
    return sec;
  }

  async function loadBoard(slot) {
    slot.setAttribute('aria-busy', 'true'); slot.replaceChildren(el('div', undefined, 'skeleton vskeleton'), el('div', undefined, 'skeleton vskeleton'), el('div', undefined, 'skeleton vskeleton'));
    try { const board = await api('/api/verification/board'); if (slot.isConnected) renderBoard(slot, board); }   // ci-81: drop a late answer after leaving the page
    catch (error) { retryLine(slot, error, () => loadBoard(slot)); }
  }

  async function loadResets(body, summary) {
    try {
      const data = await api('/api/reports/resets');
      // ci-81: the owner may have opened another page meanwhile. Never write into (or take rows from) that page.
      if (!body.isConnected) return;
      const history = data.history || [];
      summary.querySelector('h2').textContent = `Recent resets (${F.num(history.length)})`;
      if (!history.length) { body.append(el('p', 'No steps have been reset.', 'empty')); return; }
      const report = document.getElementById('report'); const before = report.children.length;
      table('', history.map((h) => ({member: h.user_id, step: h.step, previous_state: h.previous_state, reason: h.reason, last_attempt: h.last_attempt || '—', by: h.actor, created_at: h.created_at})));
      body.append(...[...report.children].slice(before));
    } catch (error) { body.append(el('p', error.message, 'muted')); }
  }

  window.renderVerificationPage = function (data, {resetsMoved = false} = {}) {
    const root = document.getElementById('report');
    if (resetsMoved) resetsNote = true;
    const board = el('div', undefined, 'vboard'); root.append(board); loadBoard(board);
    const pauses = el('section', undefined, 'vsection'); pauses.id = 'provider-pauses'; pauses.append(el('h2', 'Provider pauses'));
    if (!data.pauses?.length) pauses.append(el('p', 'No provider is paused.', 'empty'));
    else {
      const before = root.children.length;
      table('', data.pauses.map((p) => ({check: p.operation === '*' ? 'Every Signzy check' : (p.operation || '').replaceAll('_', ' '), environment: p.environment, reason: plain('error_code', p.error_code).replaceAll('_', ' '), paused_until: p.paused_until, updated_at: p.updated_at})));
      pauses.append(...[...root.children].slice(before));
    }
    root.append(pauses, errorsSection(data));
    root.append(fold('technical-detail', 'Technical detail (per check type)', (body) => technical(data, body)));
    if (allowedSections.includes('resets')) {
      const f = fold('recent-resets', 'Recent resets', () => {}); root.append(f);
      loadResets(f.querySelector('.vfold-body'), f.querySelector('summary'));
    }
    const notes = el('div', undefined, 'notes'); for (const n of data.notes || []) notes.append(el('p', n)); root.append(notes);
    document.getElementById('updated').textContent = 'Updated ' + date(data.generated_at);
    document.getElementById('pagination').hidden = true;
  };
})();
