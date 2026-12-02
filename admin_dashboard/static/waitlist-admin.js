'use strict';
// waitlist-polish (owner, 2 Dec 12:14): Admin › Waitlist invites, moved out of dashboard.js.
// One card per PERSON (same name + email, any status; the most advanced status shows), the invite
// state on the card (Invited … · expires … · not used yet / Joined the app on …) with the right
// buttons, test entries hidden unless asked, per-row Mark sent / Cancel in the Invites table (cards on
// phone and tablet), plain status words, summary chips that filter (kept in the address as ?wf=),
// Export CSV next to Refresh. Uses the globals of dashboard.js (el, iel, api, toast, fail, plainInput,
// load, exportButton, section, showTests, lastInvite). Loaded before dashboard.js (script-src 'self').
(function (root) {
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const NOTHING = '—';
  const FILTERS = {all: 'Everyone', waiting: 'Waiting', invited: 'Invited (not joined)', joined: 'Joined', expired: 'Expired', tests: 'Test entries'};
  const PERSON_WORDS = {waiting: 'Waiting', invited: 'Invited', invitation_expired: 'Invite expired', joined: 'Joined'};
  const INVITE_WORDS = {pending: 'Not sent yet', sent: 'Sent', used: 'Joined', expired: 'Expired', revoked: 'Cancelled'};
  let filter = 'all';

  // India time, the shared admin wording: "2 Dec 2026, 9:12 am", "2 Dec, 9:12 am", "1 Jan 2027".
  function parts(value) {
    if (value === null || value === undefined || value === '') return null;
    const n = typeof value === 'number' || /^\d+(\.\d+)?$/.test(String(value)) ? Number(value) : NaN;
    const d = Number.isNaN(n) ? new Date(String(value)) : new Date(n < 1e12 ? n * 1000 : n);
    if (Number.isNaN(d.getTime())) return null;
    const s = new Date(d.getTime() + 330 * 60000);
    return {y: s.getUTCFullYear(), m: s.getUTCMonth(), d: s.getUTCDate(), h: s.getUTCHours(), min: s.getUTCMinutes()};
  }
  const clock = (p) => `${p.h % 12 || 12}:${String(p.min).padStart(2, '0')} ${p.h < 12 ? 'am' : 'pm'}`;
  function day(value) { const p = parts(value); return p ? `${p.d} ${MONTHS[p.m]} ${p.y}` : NOTHING; }
  function moment(value) { const p = parts(value); return p ? `${p.d} ${MONTHS[p.m]} ${p.y}, ${clock(p)}` : NOTHING; }
  function shortMoment(value) { const p = parts(value); return p ? `${p.d} ${MONTHS[p.m]}, ${clock(p)}` : NOTHING; }

  function personFilter(entry) {
    if (filter === 'tests') return entry.test_entry;
    if (entry.test_entry && !showTests) return false;
    if (filter === 'all') return true;
    if (filter === 'expired') return entry.status === 'invitation_expired';
    return entry.status === filter;
  }
  function counts(entries) {
    const real = entries.filter((e) => !e.test_entry);
    return {all: real.length, waiting: real.filter((e) => e.status === 'waiting').length, invited: real.filter((e) => e.status === 'invited').length,
      joined: real.filter((e) => e.status === 'joined').length, expired: real.filter((e) => e.status === 'invitation_expired').length,
      tests: entries.length - real.length};
  }

  function busy(button, text) {
    const old = button.textContent; button.disabled = true; button.setAttribute('aria-busy', 'true'); button.textContent = text;
    return () => { button.disabled = false; button.removeAttribute('aria-busy'); button.textContent = old; };
  }
  async function post(path, body, button, text, done) {
    const undo = busy(button, text);
    try { await api(path, {method: 'POST', body: JSON.stringify(body)}); toast(done); await load(); }
    catch (error) { undo(); fail(error); }
  }
  // An inline confirm (closed by Back / Escape through dashboard.js closeOpenConfirm: it has a Cancel button).
  function confirmBox(host, question, yesText, onYes, extra) {
    host.querySelector('.wait-confirm')?.remove();
    const box = el('div', undefined, 'refund-confirm wait-confirm'); box.setAttribute('role', 'group'); box.setAttribute('aria-label', question);
    box.dataset.confirmOpen = 'true';
    const yes = el('button', yesText); yes.type = 'button';
    const no = el('button', 'Cancel', 'quiet'); no.type = 'button';
    no.addEventListener('click', () => box.remove());
    yes.addEventListener('click', () => { no.disabled = true; onYes(yes, box); });
    box.append(el('p', question)); if (extra) box.append(extra); box.append(yes, no); host.append(box); yes.focus();
  }
  function phoneField(data) {
    if (!data.can_send) return null;
    const label = el('label', 'Mobile number to text (optional, not stored)');
    const phone = plainInput('invite_phone', 'tel'); phone.maxLength = 16; phone.placeholder = '+91XXXXXXXXXX'; label.append(phone);
    return {label, phone};
  }
  async function create(entry, phone, button) {
    const undo = busy(button, 'Creating…');
    try {
      const body = {entry_id: entry.entry_id}; if (phone && phone.value.trim()) body.phone = phone.value.trim();
      const made = await api('/api/waitlist/invites', {method: 'POST', body: JSON.stringify(body)});
      lastInvite = {...made, contact: entry.contact}; await load();
    } catch (error) { undo(); fail(error); }
  }

  function card(entry, data, off) {
    const c = el('form', undefined, 'card wait-card'); c.dataset.status = entry.status;
    const who = el('p', undefined, 'wait-who');
    who.append(el('strong', entry.contact), el('span', ` · ${entry.city || 'City not chosen yet'} · `), el('span', PERSON_WORDS[entry.status] || 'Waiting', 'chip wait-state ' + entry.status));
    if (entry.registrations > 1) who.append(el('span', `${entry.registrations} registrations`, 'chip'));
    if (entry.test_entry) who.append(el('span', 'Test entry', 'chip test'));
    c.append(who);
    const status = el('p', ''); status.setAttribute('role', 'status'); status.className = 'wait-out';
    if (entry.status === 'joined') {
      c.append(el('p', entry.joined_at ? `Joined the app on ${day(entry.joined_at)}` : 'Joined the app', 'wait-line'));
      return c;                                                      // no invite buttons once joined
    }
    const inv = entry.invite;
    if (inv) {
      c.append(el('p', `Invited ${shortMoment(inv.created_at)} · expires ${day(inv.expires_at)} · ${inv.status === 'sent' ? 'sent, ' : ''}not used yet`, 'wait-line'));
      if (inv.wrong_address) c.append(iel('p', 'warning', 'Link was created with a wrong address; create a new link.', 'warn-line'));
      const acts = el('div', undefined, 'wait-actions');
      if (inv.status === 'pending') {
        const sent = el('button', 'Mark as sent', 'quiet'); sent.type = 'button';
        sent.addEventListener('click', () => post('/api/waitlist/invites/sent', {invite_id: inv.invite_id}, sent, 'Saving…', 'Marked as sent'));
        acts.append(sent);
      }
      const again = el('button', 'New link (cancels the old one)', 'quiet'); again.type = 'button';
      if (off) { again.disabled = true; again.title = off; }
      again.addEventListener('click', () => {
        const ph = phoneField(data);
        confirmBox(c, 'Make a new invite link? The old link stops working.', 'Make new link', (yes) => create(entry, ph && ph.phone, yes), ph && ph.label);
      });
      const cancel = el('button', 'Cancel invite', 'quiet danger-text'); cancel.type = 'button';
      cancel.addEventListener('click', () => confirmBox(c, 'Cancel this invite? Its code stops working.', 'Cancel invite',
        (yes) => post('/api/waitlist/invites/cancel', {invite_id: inv.invite_id}, yes, 'Cancelling…', 'Invite cancelled')));
      acts.append(again, cancel); c.append(acts, status);
      return c;
    }
    if (entry.status === 'invited') return c;                       // invited, details not available here
    const ph = phoneField(data); if (ph) c.append(ph.label);
    const button = el('button', data.can_send ? 'Create invite (and text it)' : 'Create invite link'); button.type = 'submit';
    if (off) { button.disabled = true; button.title = off; status.textContent = off; }
    c.append(button, status);
    c.addEventListener('submit', (e) => { e.preventDefault(); if (!off) create(entry, ph && ph.phone, button); });
    return c;
  }

  function invitesTable(rows) {
    const host = $('report');
    host.append(el('h2', 'Invites'));
    if (!rows.length) { host.append(el('p', 'No invites yet.', 'empty')); return; }
    const t = el('table', undefined, 'wait-invites');
    const head = el('tr'); for (const h of ['Person', 'City', 'Status', 'Created', 'Expires', 'Sent', 'Joined', 'Actions']) head.append(el('th', h));
    const thead = el('thead'); thead.append(head); t.append(thead);
    const body = el('tbody');
    for (const i of rows) {
      const tr = el('tr'); tr.dataset.status = i.status;
      const cell = (label, text) => { const td = el('td', text); td.dataset.label = label; tr.append(td); return td; };
      const who = cell('Person', i.contact); if (i.test_entry) who.append(el('span', 'Test entry', 'chip test'));
      cell('City', i.city || NOTHING);
      const st = cell('Status', INVITE_WORDS[i.status] || i.status);
      if (i.wrong_address) st.append(el('span', 'Link was created with a wrong address; create a new link.', 'warn-line wait-wrong'));
      cell('Created', moment(i.created_at)); cell('Expires', day(i.expires_at)); cell('Sent', moment(i.sent_at)); cell('Joined', moment(i.used_at));
      const acts = cell('Actions', ''); acts.classList.add('wait-row-actions');
      if (i.status === 'pending') {
        const b = el('button', 'Mark sent', 'quiet'); b.type = 'button'; b.setAttribute('aria-label', `Mark sent: ${i.contact}`);
        b.addEventListener('click', () => post('/api/waitlist/invites/sent', {invite_id: i.invite_id}, b, 'Saving…', 'Marked as sent'));
        acts.append(b);
      }
      if (i.status === 'pending' || i.status === 'sent') {
        const b = el('button', 'Cancel', 'quiet danger-text'); b.type = 'button'; b.setAttribute('aria-label', `Cancel: invite for ${i.contact}`);
        b.addEventListener('click', () => confirmBox(acts, 'Cancel this invite? Its code stops working.', 'Cancel invite',
          (yes) => post('/api/waitlist/invites/cancel', {invite_id: i.invite_id}, yes, 'Cancelling…', 'Invite cancelled')));
        acts.append(b);
      }
      if (!acts.childElementCount) acts.textContent = NOTHING;
      body.append(tr);
    }
    t.append(body); host.append(t);
  }

  // Export CSV sits next to Refresh (one compact action row); removed again on other pages.
  function placeExport() {
    const toolbar = document.querySelector('.toolbar');
    toolbar?.querySelector('[data-page-action="waitlist"]')?.remove();
    exportButton('waitlist');
    const line = document.querySelector('#report > .export-line');
    if (!toolbar || !line) return;
    line.dataset.pageAction = 'waitlist'; toolbar.append(line); toolbar.classList.add('has-page-actions');
  }
  const report = document.getElementById('report');
  if (report && typeof MutationObserver !== 'undefined') {
    new MutationObserver(() => {
      if (typeof section !== 'undefined' && section !== 'waitlist') {
        const extra = document.querySelector('.toolbar [data-page-action="waitlist"]');
        if (extra) { extra.remove(); document.querySelector('.toolbar')?.classList.remove('has-page-actions'); }
      }
    }).observe(report, {childList: true});
  }

  function render(data) {
    const host = $('report');
    host.append(el('p', `Invite codes are single-use and expire after ${data.invite_days} days. The link is shown once; only a hash is kept.` +
      (data.can_send ? ' SMS sending is on (MSG91).' : ' SMS sending is off: copy the link and share it yourself.'), 'muted'));
    const missing = data.missing_settings || []; for (const m of missing) host.append(iel('p', 'warning', m.message, 'warn-line'));
    if (data.link_problem) host.append(iel('p', 'warning', data.link_problem, 'warn-line'));
    if (lastInvite) {
      const made = el('section', undefined, 'card invite-made'); made.setAttribute('role', 'status'); made.append(iel('h2', 'success', 'Invite created'));
      const code = el('p', 'Code '); code.append(el('code', lastInvite.code)); made.append(code);
      made.append(el('p', lastInvite.link ? lastInvite.link : (lastInvite.link_problem || 'No link could be made.'), lastInvite.link ? '' : 'warn-line'));
      made.append(el('p', `${lastInvite.contact || ''} · ${lastInvite.status === 'sent' ? 'Text sent' : 'Not sent yet: share it now'} · expires ${day(lastInvite.expires_at)}. The code is not shown again after you leave this page.`, 'muted'));
      const copy = (label, value) => { const b = el('button', label, 'quiet'); b.type = 'button'; b.addEventListener('click', async () => { try { await navigator.clipboard.writeText(value); toast('Copied'); } catch { fail(new Error('Copy did not work here. Select the text and copy it.')); } }); made.append(b); };
      copy('Copy code', lastInvite.code); if (lastInvite.link) copy('Copy link', lastInvite.link); host.append(made);
    }
    const entries = data.entries || [];
    const n = counts(entries);
    const chips = el('div', undefined, 'wait-chips'); chips.setAttribute('role', 'group'); chips.setAttribute('aria-label', 'Show people');
    for (const key of ['waiting', 'invited', 'joined', 'expired', 'tests']) {
      const b = el('button', undefined, 'wait-chip'); b.type = 'button'; b.dataset.filter = key;
      b.setAttribute('aria-pressed', String(filter === key));
      b.append(el('span', FILTERS[key], 'wait-chip-label'), el('strong', String(n[key]), 'wait-chip-count'));
      b.addEventListener('click', () => { filter = filter === key ? 'all' : key; if (filter === 'tests') showTests = true; writeURL(); root.WaitlistAdmin.render(data, true); });
      chips.append(b);
    }
    host.append(chips);
    host.append(el('p', 'People are counted once (same name and email, any number of registrations). Test entries are not counted.', 'muted rule-line'));
    host.append(el('h2', filter === 'all' ? 'People' : FILTERS[filter]));
    if (n.tests) {
      const line = el('label', undefined, 'toggle-line'); const box = el('input'); box.type = 'checkbox'; box.checked = showTests;
      box.addEventListener('change', () => { showTests = box.checked; if (!showTests && filter === 'tests') filter = 'all'; writeURL(); root.WaitlistAdmin.render(data, true); });
      line.append(box, el('span', `Show test entries (${n.tests})`)); host.append(line);
    }
    const shown = entries.filter(personFilter);
    if (!shown.length) host.append(el('p', entries.length ? (filter === 'all' ? 'Only test entries are waiting.' : 'No one in this group.') : 'No one is waiting.', 'empty'));
    const off = missing.length ? missing[0].message : '';
    for (const entry of shown) host.append(card(entry, data, off));
    invitesTable((data.invites || []).filter((i) => !i.test_entry || showTests));
    placeExport();
    $('updated').textContent = 'Updated ' + moment(data.generated_at); $('pagination').hidden = true;
  }

  root.WaitlistAdmin = {
    render(data, again) { if (again) { $('report').replaceChildren(); $('report-error').hidden = true; } render(data); },
    params(o) { if (filter !== 'all') o.wf = filter; },
    read(u) { const v = u.get('wf'); filter = Object.prototype.hasOwnProperty.call(FILTERS, v) ? v : 'all'; if (filter === 'tests') showTests = true; },
    words: {person: PERSON_WORDS, invite: INVITE_WORDS}, day, moment,
  };
})(typeof window !== 'undefined' ? window : globalThis);
