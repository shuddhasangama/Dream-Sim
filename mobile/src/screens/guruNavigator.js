import {time as istTime} from '../dates.js';  // bgv-results: one date format everywhere (en-IN, IST)
import {confirmAction} from '../ui/confirmSheet.js';
import {waitForReply} from '../guruWait.js';
import {renderRich} from '../ui/guruText.js';
import {createHaptics} from '../ui/haptics.js';

// guru-batch Part 2: the private chat, memories and Talk together. Private and shared
// spaces stay separate: nothing typed here reaches a partner; only text submitted in a
// shared conversation does, and every shared form says so.
export const MAX_CHARS = 800;

// Extra A: 2 follow-up questions under a Guru answer. Static per topic, never actions.
export const SUGGESTIONS = {
  values: ['What matters most to me in a partner?', 'How do I describe my ideal week together?'],
  matching: ['Why do I see so few matches?', 'Which preference should I review?'],
  match: ['What could I ask them first?', 'How do I know if we fit?'],
  planning: ['How do I suggest a time kindly?', 'What if our budgets differ?'],
  build: ['What should we do differently next time?', 'How do I ask for another date?'],
  agreement: ['What am I agreeing to?', 'What if I want to change the plan?'],
  prepare: ['What could we talk about?', 'How do I say no politely?'],
  reflect: ['What felt good on our date?', 'What gave me pause?'],
  pace: ['How do I slow things down?', 'What do I need before deciding?'],
  next: ['What does the next stage mean to me?', 'What should I ask my partner?'],
  sharing: ['When should I share my number?', 'How do I decline a request?'],
  intentions: ['What would another date help us understand?', 'How do I explain my pace?'],
  differences: ['How do I bring this up calmly?', 'What change would help us?'],
  mediate: ['How do I invite my partner to talk?', 'What do I want them to understand?'],
  expenses: ['What feels fair to both of us?', 'How do we start this conversation?'],
  romance: ['What small thing could I plan?', 'How do we make time for each other?'],
};

// In memory only: the message being sent, and one message that could not be sent offline.
// A queued message is resent with the SAME request id; the server de-duplicates by it.
let queued = null;
let sending = null;
// quick-fixes bug 8: "Not now" on the coach-replies card hides it for this app session only.
let coachLater = false;
export const COACH_PRIVACY = 'Your message, recent conversation, saved notes and stage are sent to our AI provider, with response storage switched off.';
export const COACH_UNAVAILABLE = 'Coach replies are not available right now. You can still use the guided topics.';
// quick-fixes bug 7: one light tap on Send (a deliberate action), never while typing.
let sendHaptics = createHaptics({native: !!globalThis.Capacitor?.isNativePlatform?.()});
export function _setSendHapticsForTest(h) { sendHaptics = h; }
export function _resetNavigatorForTest() { queued = null; sending = null; coachLater = false; }
export const queuedMessage = () => queued;

const time = (at) => istTime(at);

export function renderChat(n, safe, {aiAvailable}) {
  if (!n?.enabled) return '';
  const history = n.history || [];
  const lastGuru = [...history].reverse().find((m) => m.role === 'guru');
  const feedback = n.feedback || {};
  const drafts = n._drafts || {};
  const bubbles = history.map((m) => {
    if (m.role === 'user') return `<div class="guru-msg is-me"><div class="p-bubble-user">${safe(m.text)}</div><time>${safe(time(m.at))}</time></div>`;
    const rated = feedback[m.at];
    const reasonOpen = n._reasonFor === m.at;
    return `<div class="guru-msg is-guru"><div class="p-bubble-guru"><strong class="guru-mode">${m.mode === 'ai' ? 'Coach reply' : 'Guided reply'}</strong><div class="guru-rich">${renderRich(m.text)}</div>${m.coach_off && n.ai_available && !n.ai_consent ? '<button type="button" class="text-button guru-coach-inline" data-coach-on>Turn on coach replies</button>' : ''}</div>
      <div class="guru-msg-meta"><time>${safe(time(m.at))}</time>
        <button type="button" class="guru-rate ${rated === 'up' ? 'is-on' : ''}" data-rate="up" data-at="${safe(m.at)}" aria-label="Helpful" aria-pressed="${rated === 'up'}">${rated === 'up' ? '<i class="icon-slot" data-icon="thumb_up" data-filled aria-hidden="true"></i>' : '<i class="icon-slot" data-icon="thumb_up" aria-hidden="true"></i>'}</button>
        <button type="button" class="guru-rate ${rated === 'down' ? 'is-on' : ''}" data-rate="down" data-at="${safe(m.at)}" aria-label="Not helpful" aria-pressed="${rated === 'down'}">${rated === 'down' ? '<i class="icon-slot" data-icon="thumb_down" data-filled aria-hidden="true"></i>' : '<i class="icon-slot" data-icon="thumb_down" aria-hidden="true"></i>'}</button></div>
      ${reasonOpen ? `<div class="guru-reasons" role="group" aria-label="What was wrong? (optional)">${['Too general', 'Not relevant', 'Hard to follow'].map((r) => `<button type="button" class="p-quick-reply" data-reason="${safe(r)}" data-at="${safe(m.at)}">${safe(r)}</button>`).join('')}</div>` : ''}
    </div>`;
  }).join('');
  const suggestions = lastGuru && !sending && !queued ? (SUGGESTIONS[lastGuru.topic] || []).slice(0, 3) : [];
  // quick-fixes bug 8: the coach-replies choice at the TOP of Guru (it was only at the bottom of a collapsed card).
  const coachCard = n.ai_available && !n.ai_consent && !coachLater ? `<section class="card guru-coach-card" aria-labelledby="guru-coach-title">
    <h2 id="guru-coach-title"><i class="icon-slot" data-icon="sparkle" aria-hidden="true"></i> Get real answers from Guru</h2>
    <p>Turn on coach replies and Guru answers your own questions, not only the guided ones.</p>
    <p class="hint">${safe(COACH_PRIVACY)}</p>
    <div class="guru-coach-actions"><button type="button" class="primary" id="guru-coach-on" data-coach-on>Turn on coach replies</button><button type="button" class="text-button" id="guru-coach-later">Not now</button></div>
  </section>` : '';
  return `${coachCard}<section class="guru-chat card" aria-labelledby="guru-chat-title">
    <h2 id="guru-chat-title" class="sr-only">Your private conversation</h2>
    <div class="guru-history" id="guru-history" aria-live="polite" aria-label="Private conversation">
      ${history.length ? bubbles : '<p class="hint guru-empty">Ask anything. Only you can see this conversation.</p>'}
      ${sending ? `<div class="guru-msg is-me"><div class="p-bubble-user">${safe(sending.text)}</div><time>Sending…</time></div>` : ''}
      ${sending || n.pending_job ? '<div class="guru-msg is-guru" data-busy-inline><div class="guru-typing" role="status"><span class="sr-only">Guru is thinking…</span><i></i><i></i><i></i></div></div>' : ''}
      ${queued ? `<div class="guru-msg is-me is-queued"><div class="p-bubble-user">${safe(queued.text)}</div><p class="guru-queued" role="status">You’re offline. Your message will send when you’re back.</p><button type="button" class="text-button" id="guru-send-now">Send now</button></div>` : ''}
    </div>
    ${suggestions.length ? `<div class="guru-suggestions" role="group" aria-label="Suggested follow-ups">${suggestions.map((s) => `<button type="button" class="p-quick-reply" data-suggest="${safe(s)}">${safe(s)}</button>`).join('')}</div>` : ''}
    ${aiAvailable ? '' : `<p class="hint guru-soon" role="status">${COACH_UNAVAILABLE}</p>`}
    <form id="guru-private-form" class="guru-compose">
      <input type="hidden" name="topic" value="${safe(drafts.topic || n.topics?.[0]?.id || '')}">
      <label for="guru-message" class="sr-only">Your thoughts</label>
      <div class="guru-compose-row">
        <textarea id="guru-message" name="text" maxlength="${MAX_CHARS}" rows="1" required placeholder="Ask Guru anything…" aria-describedby="guru-note guru-count">${safe(drafts.text || '')}</textarea>
        <button type="button" class="guru-icon-btn guru-mic" id="guru-mic" aria-label="Speak your message" aria-pressed="false"><i class="icon-slot" data-icon="mic" aria-hidden="true"></i></button>
        <button class="guru-icon-btn guru-send" aria-label="Send privately"><i class="icon-slot" data-icon="send" aria-hidden="true"></i></button>
      </div>
      <p class="guru-voice-note" id="guru-voice-note" role="status" aria-live="polite"></p>
      <p class="guru-compose-note"><span id="guru-note"><i class="icon-slot" data-icon="lock" aria-hidden="true"></i> Only you can see this</span><span id="guru-count">${(drafts.text || '').length}/${MAX_CHARS}</span></p>
    </form>
  </section>`;
}

export function renderMemories(n, safe) {
  if (!n?.enabled) return '';
  return `<details class="card guru-memories" ${n._memoriesOpen ? 'open' : ''}><summary><strong>What Guru remembers about you</strong></summary>
    <p class="hint">Save only what you want Guru to keep in mind. Private to you; never shown to a partner.${n.ai_available ? ' When coach replies are on, saved notes are sent with your message.' : ''}</p>
    <label class="settings-switch"><span><strong>Remember things I save</strong><small>Turning this off deletes saved notes.</small></span><input id="guru-remember" type="checkbox" role="switch" ${n.remember ? 'checked' : ''}></label>
    ${n.remember ? `<ul class="guru-memory-list">${(n.memories || []).map((m) => `<li><form class="guru-memory-form" data-memory-id="${safe(m.id)}"><input name="text" maxlength="240" value="${safe(m.text)}" aria-label="Saved memory" required><button class="secondary">Save</button><button type="button" class="text-button" data-delete-memory="${safe(m.id)}">Delete</button></form></li>`).join('')}</ul>
      <form class="guru-memory-form"><input name="text" maxlength="240" placeholder="A preference or note to remember" aria-label="New memory" required><button class="secondary">Add</button></form>` : ''}
    ${n.ai_available ? `<label class="settings-switch"><span><strong>Coach replies (AI)</strong><small>${safe(COACH_PRIVACY)}</small></span><input id="guru-ai" type="checkbox" role="switch" ${n.ai_consent ? 'checked' : ''}></label>` : ''}
  </details>`;
}

export function renderTogether(n, safe) {
  if (!n?.enabled || (!(n.shared_topics || []).length && !(n.discussions || []).length)) return '';
  return `<section class="card guru-together" id="guru-together" aria-labelledby="guru-together-title"><h2 id="guru-together-title">Talk together</h2>
    <p class="hint">A shared conversation with your partner. <strong>Your partner sees only what you share here.</strong> Your private chat, notes and ratings never enter it.</p>
    ${(n.shared_topics || []).length ? `<form id="guru-invite" class="guru-invite"><label for="guru-invite-topic">Invite your partner to talk about</label><select id="guru-invite-topic" name="topic">${n.shared_topics.map((t) => `<option value="${safe(t.id)}">${safe(t.label)}</option>`).join('')}</select><button class="primary">Invite partner</button></form>` : ''}
    <button type="button" class="text-button" id="guru-refresh">Refresh conversations</button>
    ${(n.discussions || []).map((d) => discussion(d, safe)).join('')}</section>`;
}

export function discussion(d, safe) {
  const act = (a, label, cls = 'secondary') => `<button type="button" class="${cls}" data-shared-action="${a}">${label}</button>`;
  const status = {invited: d.invited_by_me ? 'Invitation sent. Waiting for your partner.' : 'Your partner invited you. Join only if you want to.', active: d.my_confirmed ? 'Your confirmation is saved. Waiting for your partner.' : d.both_responded ? 'Both perspectives are shared. Propose a next step together.' : 'Share your perspective when ready.', paused: 'Paused. Both partners must choose Resume.', agreed: 'Both confirmed this next step.', closed: 'Conversation closed. Shared content was removed.'}[d.status];
  return `<article class="guru-discussion" data-discussion="${safe(d.id)}" data-revision="${d.revision}"><h3>${safe(d.title)}</h3><p role="status">${safe(status)}</p>
    ${d.status === 'invited' && !d.invited_by_me ? act('accept', 'Join conversation', 'primary') : ''}
    ${['active', 'paused', 'agreed'].includes(d.status) ? `<div class="guru-perspectives"><div><h4>You</h4><p>${safe(d.my_perspective || 'Not shared yet')}</p></div><div><h4>Your partner</h4><p>${safe(d.partner_perspective || 'Waiting for their perspective')}</p></div></div>` : ''}
    ${d.status === 'active' ? `<p class="hint"><strong>Guru asks:</strong> ${safe(d.prompt || 'What would you like each other to understand?')}</p><form data-shared-form="perspective"><label>Your perspective <span class="guru-shared-tag">Your partner will see this</span></label><textarea name="text" maxlength="800" required placeholder="What happened, how you felt, and what you need">${safe(d.my_perspective)}</textarea><button class="secondary">Share perspective</button></form>
      ${d.both_responded ? `<form data-shared-form="propose"><label>A next step to consider <span class="guru-shared-tag">Your partner will see this</span></label><textarea name="text" maxlength="800" required placeholder="Something you both feel comfortable trying">${safe(d.proposal)}</textarea><button class="secondary">Propose next step</button></form>` : ''}${act('pause', 'Pause', 'text-button')}` : ''}
    ${d.proposal ? `<h4>Proposed next step</h4><p>${safe(d.proposal)}</p><p>${d.my_confirmed ? '<i class="icon-slot" data-icon="check" aria-hidden="true"></i> You confirmed' : 'You have not confirmed'} · ${d.partner_confirmed ? '<i class="icon-slot" data-icon="check" aria-hidden="true"></i> Partner confirmed' : 'Partner has not confirmed'}</p>${d.status === 'active' && !d.my_confirmed ? act('confirm', 'I agree to this step', 'primary') : ''}<p class="hint">This does not change your relationship stage, payments or consent permissions.</p>` : ''}
    ${d.status === 'paused' ? act('resume', 'Resume') : ''}
    ${d.status !== 'closed' ? act('leave', 'Leave & remove shared content', 'text-button') : ''}
    </article>`;
}

// What survives a server update: the chosen topic and whether the notes section is open.
const keep = (data) => ({_drafts: {topic: data.navigator?._drafts?.topic}, _memoriesOpen: data.navigator?._memoriesOpen});
const updater = (ctx) => (next) => ctx.patch?.({...ctx.data, navigator: {...next, ...keep(ctx.data)}});

// Sends one private message. Offline / timeout: kept in memory (one slot) and resent later.
export function sendMessage(ctx, message) {
  const {session, run, data} = ctx;
  const update = updater(ctx);
  if (ctx.busy) return Promise.resolve();
  sending = message;          // shown (with the thinking dots) from the very first busy render
  return run(async () => {
    let latest;
    try { latest = await session.post('/api/v1/guru/private', {action: 'message', ...message}); sending = null; queued = null; update(latest); }
    catch (error) {
      sending = null;
      if (error?.code === 'network' || error?.code === 'timeout') { queued = message; ctx.patch?.({...data}); return; }
      throw error;
    }
    if (latest?.pending_job) update(await waitForReply(session, latest.pending_job));
  });
}

// Back online: send the queued message once (same request id, so it is never duplicated).
export function resendQueued(ctx) {
  if (!queued) return false;
  const m = queued; queued = null;
  sendMessage(ctx, m);
  return true;
}

export function bindNavigator(root, ctx) {
  const {session, run, data} = ctx;
  if (!data?.navigator?.enabled) return;
  const update = updater(ctx);
  // DHASHU_ASYNC_GURU: a reply on the worker comes back as pending_job; "Guru is thinking…"
  // shows, then the app waits for it (or settles in guided mode).
  const privateAction = (body) => {
    let latest = null;
    return run(async () => update(latest = await session.post('/api/v1/guru/private', body)))
      .then(() => latest?.pending_job ? run(async () => update(await waitForReply(session, latest.pending_job))) : undefined);
  };
  const form = root.querySelector('#guru-private-form');
  const box = root.querySelector('#guru-message');
  const count = root.querySelector('#guru-count');
  box?.addEventListener('input', () => {
    if (count) count.textContent = `${box.value.length}/${MAX_CHARS}`;
    data.navigator._drafts = {...(data.navigator._drafts || {}), text: box.value};
    box.style.height = 'auto'; box.style.height = Math.min(box.scrollHeight || 0, 140) + 'px';
  });
  form?.addEventListener('submit', (e) => {
    e.preventDefault();
    const f = new FormData(form);
    const text = String(f.get('text') || '').trim();
    if (!text || queued) return;
    data.navigator._drafts = {topic: f.get('topic')};
    sendHaptics.tap();                                                            // bug 7: Send, once
    sendMessage(ctx, {topic: String(f.get('topic') || ''), text, request_id: (globalThis.crypto?.randomUUID?.() || String(Date.now()))});
  });
  root.querySelector('#guru-send-now')?.addEventListener('click', () => resendQueued(ctx));
  root.querySelectorAll('[data-suggest]').forEach((b) => b.addEventListener('click', () => {
    if (!box) return; box.value = b.dataset.suggest; box.dispatchEvent(new Event('input')); box.focus();   // the member edits, then sends
  }));
  root.querySelectorAll('[data-rate]').forEach((b) => b.addEventListener('click', () => run(async () => {
    const saved = await session.post('/api/v1/guru/feedback', {message_at: b.dataset.at, rating: b.dataset.rate});
    data.navigator.feedback = {...(data.navigator.feedback || {}), [saved.message_at]: saved.rating};   // server-confirmed
    data.navigator._reasonFor = saved.rating === 'down' ? saved.message_at : null;
    ctx.patch?.({...data});
  })));
  root.querySelectorAll('[data-reason]').forEach((b) => b.addEventListener('click', () => run(async () => {
    await session.post('/api/v1/guru/feedback', {message_at: b.dataset.at, rating: 'down', reason: b.dataset.reason});
    data.navigator._reasonFor = null; ctx.patch?.({...data});
  })));
  root.querySelector('#guru-ai')?.addEventListener('change', (e) => privateAction({action: 'ai_setting', enabled: e.target.checked}));
  // quick-fixes bug 8: the same consent call as the switch (same server checks); the switch follows ai_consent.
  root.querySelectorAll('[data-coach-on]').forEach((b) => b.addEventListener('click', () => privateAction({action: 'ai_setting', enabled: true})));
  root.querySelector('#guru-coach-later')?.addEventListener('click', () => { coachLater = true; root.querySelector('.guru-coach-card')?.remove(); root.querySelector('#guru-message')?.focus(); });
  root.querySelector('#guru-remember')?.addEventListener('change', (e) => { data.navigator._memoriesOpen = true; privateAction({action: 'memory_setting', enabled: e.target.checked}); });
  root.querySelectorAll('.guru-memory-form').forEach((mf) => mf.addEventListener('submit', (e) => {
    e.preventDefault(); data.navigator._memoriesOpen = true;
    privateAction({action: 'save_memory', text: new FormData(mf).get('text'), ...(mf.dataset.memoryId ? {memory_id: mf.dataset.memoryId} : {})});
  }));
  root.querySelectorAll('[data-delete-memory]').forEach((b) => b.addEventListener('click', async () => {
    if (!(await confirmAction({title: 'Delete this note?', body: 'Guru will no longer remember it.', confirm: 'Delete', cancel: 'Keep it', danger: true}))) return;
    data.navigator._memoriesOpen = true; privateAction({action: 'delete_memory', memory_id: b.dataset.deleteMemory});
  }));
  root.querySelectorAll('[data-private-action]').forEach((b) => b.addEventListener('click', async () => {
    const all = b.dataset.privateAction === 'delete_private';
    if (!(await confirmAction(all ? {title: 'Delete all your Guru data?', body: 'Your private chat, saved notes, checklist ticks and ratings are deleted. Shared conversations are not affected. This cannot be undone.', confirm: 'Delete everything', cancel: 'Keep it', danger: true}
      : {title: 'Clear your chat?', body: 'Your private conversation with Guru is deleted. Saved notes stay.', confirm: 'Clear chat', cancel: 'Keep it', danger: true}))) return;
    privateAction({action: b.dataset.privateAction});
  }));
  root.querySelector('#guru-refresh')?.addEventListener('click', () => run(async () => update(await session.get('/api/v1/guru/state'))));
  root.querySelector('#guru-invite')?.addEventListener('submit', (e) => {
    e.preventDefault(); const topic = new FormData(e.target).get('topic');
    run(async () => update(await session.post('/api/v1/guru/discussions', {topic})));
  });
  root.querySelectorAll('[data-discussion]').forEach((article) => {
    const act = (action, text) => {
      const body = {action, revision: Number(article.dataset.revision), ...(text !== undefined ? {text} : {})};
      run(async () => update(await session.post(`/api/v1/guru/discussions/${article.dataset.discussion}`, body)));
    };
    article.querySelectorAll('[data-shared-action]').forEach((b) => b.addEventListener('click', async () => {
      if (b.dataset.sharedAction === 'leave' && !(await confirmAction({title: 'Leave this conversation?', body: 'It will be removed for both of you.', confirm: 'Leave and remove', cancel: 'Stay', danger: true}))) return;
      act(b.dataset.sharedAction);
    }));
    article.querySelectorAll('[data-shared-form]').forEach((sf) => sf.addEventListener('submit', (e) => { e.preventDefault(); act(sf.dataset.sharedForm, new FormData(sf).get('text')); }));
  });
  // The newest message stays in view.
  root.querySelector('#guru-history')?.lastElementChild?.scrollIntoView?.({block: 'nearest'});
}

// The whole private + shared Guru area in one call (chat, memories, Talk together).
export function renderNavigator(n, safe) {
  return renderChat(n, safe, {aiAvailable: !!n?.ai_available}) + renderMemories(n, safe) + renderTogether(n, safe);
}
