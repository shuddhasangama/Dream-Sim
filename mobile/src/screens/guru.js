import {skeleton} from '../ui/skeleton.js';   // dec3 item 4: skeletons, never a bare "Loading…"
import {pageExplainer} from '../explainers.js';   // dec3 item 1a
import {dayMonth, date as istDate} from '../dates.js';  // bgv-results: one date format everywhere (en-IN, IST)
import { renderChat, renderMemories, renderTogether, bindNavigator, resendQueued, sendMessage } from './guruNavigator.js';
import { renderSlides, bindSlides } from '../ui/welcome.js';
import { confirmAction } from '../ui/confirmSheet.js';
import * as voice from '../ui/voice.js';
import * as payCard from '../ui/payCard.js';
import {icon as sharedIcon} from '../icons.js';   // Dec: one icon set
import {SUPPORT_EMAIL} from '../config.js';
// quick-fixes item 18 (owner, 2 Dec): "Need help?" must work at EVERY stage with no error. It is answered here on
// the phone (no server topic, so no 409 'stale_stage' and no network needed): the safety text, Report a problem,
// Contact support and the emergency line.
export function supportCard(safe) {
  return `<section class="card guru-support" id="guru-support" role="region" aria-labelledby="guru-support-title" tabindex="-1">
    <h2 id="guru-support-title">Need help?</h2>
    <p>You can decline a request, pause or end a connection at any time. Nothing is shared with your match without you.</p>
    <p class="guru-support-urgent"><strong>If you feel unsafe</strong>, leave and go somewhere public, contact someone you trust, and call <a href="tel:112">112</a> (India emergency) if you are in danger.</p>
    <div class="guru-support-actions"><button type="button" class="primary" data-support="report">Report a problem</button>
      <a class="secondary button-link" href="mailto:${safe(SUPPORT_EMAIL)}" data-support="mail">Contact support</a>
      <button type="button" class="text-button" data-support="close">Close</button></div>
  </section>`;
}
let supportOpen = false;

// guru-batch: the redesigned Guru tab. Top to bottom: header (breathing G, stage pill,
// "Need help?"), your next step, quick actions, Ask Guru topic chips, daily tip, date-prep
// checklist, the private chat with its message box, memories, Talk together, delete data.
// Navigation always respects API eligibility; nothing here changes a journey rule.

// Speed: guidance and Guru state load in parallel (they are independent).
export async function load(session) {
  const [guidance, navigator] = await Promise.all([
    session.get('/api/v1/guidance'),
    session.get('/api/v1/guru/state').catch((error) => { if (![404, 503].includes(error?.status)) throw error; return undefined; }),
  ]);
  return {...guidance, navigator};
}

// Short, stage-specific guidance. Navigation always respects API eligibility.
let qa = null; // { question, answer, actionLabel, actionKey }
// GET /api/v1/reach's counts, fetched once per Guru visit the first time
// "Why so few matches?" is tapped.
let reachCache = null;
let contextKey = null;
let introIndex = 0;

export function _resetForTest() { qa = null; reachCache = null; contextKey = null; introIndex = 0; supportOpen = false; }

const TOPICS = {
  intentions: ['Agree on your next step', 'You want different next steps, and neither person is wrong. Ask: what would another date help us understand? What pace feels comfortable? Share only what you choose through a shared Guru conversation, if available. Discussion does not accept another date. Return to Debrief to confirm your choice or end the pairing.', 'debrief'],
  values: ['What matters to you?', 'Review your Vision and the interests you would like to share. Your preferences are yours to choose.', 'vision'],
  matching: ['How matching works', 'Matching considers both people’s preferences. A Like expresses interest; only mutual interest creates a pair.', 'week'],
  match: ['Get to know this match', 'Compare your Vision, Stats and Chemistry. Look for what fits and what you would like to ask. You choose Like or Pass.', 'week'],
  planning: ['Plan your date together', 'Share your preferences and availability, then choose an overlapping slot. Your saved work stays while your partner responds.', 'calendar'],
  agreement: ['Know what you’re agreeing to', 'Read the date plan and terms before signing. Both partners must complete their own agreement. Signing does not imply consent to contact sharing or intimacy.', 'plan'],
  prepare: ['Prepare for your date', 'Check the time and public venue. Arrive on time, respect each other’s boundaries and choose something you both enjoy.', 'plan'],
  reflect: ['Reflect on your date', 'What felt good? What concerned you? Save your Debrief and choose what you want next. You do not need to decide together.', 'debrief'],
  build: ['Build on your last date', 'Think about what you enjoyed and what you would change. Ask your partner what they would enjoy next; another date is a choice for both of you.', null],
  next: ['Talk about what matters next', 'Choose the questions that matter to you, add your own and answer independently. Share answers only when you want to.', 'gate'],
  pace: ['Take your next step at your pace', 'You can take time, stay at this stage or decide not to continue. A next stage needs both people’s agreement.', 'gate'],
  sharing: ['Share at your pace', 'Phone, socials and home invitations are separate choices. Each request needs explicit consent. Accepting one never means accepting another; you can decline.', 'after_date'],
  support: ['Something doesn’t feel right?', 'You can decline a request, pause or end the connection. Use the reporting option where available. If you feel unsafe, leave and contact someone you trust.', null],
};

const stageOf = (data) => data.topic_stage || (data.date_context?.phase === 'debrief' ? 'debrief' : data.date_context?.phase === 'before_date' ? 'before_date' : data.date_context ? 'planning' : 'matching');

export function chipsFor(data) {
  const ids = {
    matching: ['values', 'matching'],
    match_available: ['match', 'matching'],
    planning: ['planning', 'agreement', 'sharing'],
    repeat_planning: ['build', 'planning', 'sharing'],
    agreement: ['agreement', 'sharing'],
    before_date: ['prepare', 'agreement', 'sharing'],
    debrief: ['reflect', 'sharing'],
    post_debrief: ['build', 'pace', 'sharing'],
    next_step_agreement: ['intentions', 'sharing'],
    relationship: ['next', 'pace', 'sharing'],
  }[stageOf(data)] || ['values', 'pace'];
  return ids.map(id => ({id, label: TOPICS[id][0]}));
}

// ── Part 1: first-time intro (reuses the shared slide component) ─────────
export const INTRO_FLAG = 'dhashu.guruIntroSeen';
export const INTRO_SLIDES = [
  {title: 'Your private guide', body: 'Guru helps you think things through at every step: before a match, around a date and in a relationship.', icon: '<circle cx="12" cy="12" r="9"/><path d="M8.5 12.5c1 1.5 2.2 2.2 3.5 2.2s2.5-.7 3.5-2.2"/><circle cx="9" cy="9.5" r=".8"/><circle cx="15" cy="9.5" r=".8"/>'},
  {title: 'Ask anything, privately', body: 'What you write here is only yours. Your partner never sees it unless you choose Talk together.', icon: '<rect x="5" y="10" width="14" height="10" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/>'},
  {title: 'Grows with your journey', body: 'Your next step, questions and tips change as you move from matching to dating and beyond.', icon: '<path d="M12 20v-8"/><path d="M12 12c0-4 3-6 7-6 0 4-3 6-7 6zM12 14c0-3-2.5-5-6-5 0 3 2.5 5 6 5z"/>'},
];
export const introSeen = (store = globalThis.localStorage) => { try { return store?.getItem(INTRO_FLAG) === '1'; } catch { return true; } };
const markIntroSeen = (store = globalThis.localStorage) => { try { store?.setItem(INTRO_FLAG, '1'); } catch { /* storage blocked */ } };

// ── header ──────────────────────────────────────────────────────────────
export const STAGE_LABELS = {
  matching: 'Dating · Getting started', match_available: 'Dating · New match', planning: 'Dating · Planning a date',
  repeat_planning: 'Dating · Planning again', agreement: 'Dating · Before you sign', before_date: 'Dating · Date coming up',
  debrief: 'Dating · After your date', post_debrief: 'Dating · What comes next', next_step_agreement: 'Dating · Agreeing next steps',
  gate: 'Dating · The next stage', relationship: 'Relationship',
};

// ── Part 2.3: quick actions (only when their screen is eligible) ────────
// Dec (one icon set): Guru's chips use the shared icons (mobile/src/icons.js), one name per meaning.
const GURU_ICON = {vision: 'vision', stats: 'stats', chemistry: 'star', matching: 'heart', plan: 'calendar', checklist: 'success',
  reflect: 'edit', share: 'phone', together: 'together', clear: 'trash', help: 'help', question: 'maybe'};
const icon = (k) => sharedIcon(GURU_ICON[k] || 'maybe', {size: 18, className: 'guru-chip-icon'});

export const QUICK_ACTIONS = {
  vision: {label: 'Open my Vision', icon: 'vision', go: 'vision'},
  stats: {label: 'Edit Stats', icon: 'stats', go: 'stats', always: true},
  chemistry: {label: 'Chemistry', icon: 'chemistry', go: 'chemistry'},
  matching: {label: 'How matching works', icon: 'matching', answer: 'matching'},
  plan: {label: 'Plan our date', icon: 'plan', go: ['calendar', 'plan']},
  checklist: {label: 'Date prep checklist', icon: 'checklist', scroll: '#guru-checklist'},
  reflect: {label: 'Reflect on my date', icon: 'reflect', go: 'debrief'},
  share: {label: 'Share contact at my pace', icon: 'share', go: 'after_date', answer: 'sharing'},
  together: {label: 'Talk together', icon: 'together', scroll: '#guru-together'},
  clear: {label: 'Clear chat', icon: 'clear', clear: true},
  help: {label: 'Something doesn’t feel right?', icon: 'help', answer: 'support'},
};
const STAGE_ACTIONS = {
  matching: ['vision', 'stats', 'chemistry', 'matching', 'help'],
  match_available: ['matching', 'chemistry', 'vision', 'help'],
  planning: ['plan', 'share', 'together', 'help'],
  repeat_planning: ['plan', 'share', 'together', 'help'],
  agreement: ['plan', 'checklist', 'share', 'together', 'help'],
  before_date: ['plan', 'checklist', 'share', 'together', 'help'],
  debrief: ['reflect', 'share', 'together', 'help'],
  post_debrief: ['reflect', 'share', 'together', 'help'],
  next_step_agreement: ['reflect', 'together', 'help'],
  gate: ['together', 'vision', 'help'],
  relationship: ['together', 'vision', 'help'],
};
const CHECKLIST_STAGES = new Set(['agreement', 'before_date']);

// Which quick actions show now: each needs an eligible screen, a visible section or an
// answer. Returns [{id, label, icon, go?, answer?, scroll?, clear?}].
export function quickActionsFor(data, surfaces = []) {
  const stage = stageOf(data);
  const n = data.navigator;
  // An answer already offered as an Ask Guru chip is not repeated as a quick action.
  const asked = new Set((n?.enabled ? (n.topics || []) : chipsFor(data)).map((t) => t.id));
  const eligible = (key) => surfaces.find((s) => s.key === key)?.eligible;
  const out = [];
  for (const id of [...(STAGE_ACTIONS[stage] || STAGE_ACTIONS.matching), ...(n?.history?.length ? ['clear'] : [])]) {
    const a = QUICK_ACTIONS[id];
    if (a.go) {
      const key = [].concat(a.go).find((k) => a.always || eligible(k));
      if (key) { out.push({id, ...a, go: key}); continue; }
      if (a.answer && !asked.has(a.answer)) out.push({id, ...a, go: null});
      continue;
    }
    if (a.answer && asked.has(a.answer)) continue;
    if (id === 'checklist' && !(n?.checklist?.available && CHECKLIST_STAGES.has(stage))) continue;
    if (id === 'together' && !(n?.shared_topics?.length || n?.discussions?.length)) continue;
    if (id === 'clear' && !n?.enabled) continue;
    out.push({id, ...a});
  }
  return out;
}

// ── Extra B: daily tip (curated, rotates daily, dismissible; a date flag only) ──
export const TIPS = {
  matching: ['A clear Vision helps the right people find you. Review it once a month.', 'Honest Stats lead to better matches than flattering ones.', 'Interests you love make the best first conversations.'],
  match_available: ['Read their Vision before deciding: shared plans matter more than shared hobbies.', 'Curiosity is attractive. Note one question you would like to ask.', 'Take your time. A Like is an invitation, not a promise.'],
  planning: ['Suggest two time options; it makes saying yes easy.', 'Pick somewhere public that you both can reach comfortably.', 'Agree the budget early so nobody feels awkward later.'],
  before_date: ['Arrive five minutes early and give yourself a calm start.', 'Put your phone away; attention is the best compliment.', 'Ask open questions and really listen to the answers.'],
  debrief: ['Write down how you felt while it is fresh.', 'Mixed feelings are normal. You do not need to decide today.', 'Notice what you would like more of next time.'],
  relationship: ['A small, regular ritual beats a rare grand gesture.', 'Say what you need kindly and specifically.', 'Disagreements are about the problem, never about the person.'],
};
const tipStage = (stage) => (stage === 'agreement' ? 'before_date' : stage === 'repeat_planning' ? 'planning' : ['post_debrief', 'next_step_agreement'].includes(stage) ? 'debrief' : stage === 'gate' ? 'relationship' : TIPS[stage] ? stage : 'matching');
export function tipFor(stage, date = new Date()) {
  const list = TIPS[tipStage(stage)];
  const day = Math.floor(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / 86400000);
  return list[day % list.length];
}
export const TIP_FLAG = 'dhashu.guruTipHidden';
const today = () => new Date().toISOString().slice(0, 10);
const tipHidden = () => { try { return globalThis.localStorage?.getItem(TIP_FLAG) === today(); } catch { return false; } };
const hideTip = () => { try { globalThis.localStorage?.setItem(TIP_FLAG, today()); } catch { /* storage blocked */ } };

// ── Extra G: tab badge (a new next step or a new shared message) ─────────
export const BADGE_FLAG = 'dhashu.guruSeen';
const hash = (text) => { let h = 0; for (const c of String(text)) h = (h * 31 + c.charCodeAt(0)) | 0; return (h >>> 0).toString(36); };
// A short fingerprint (not readable text) of what would be new: the next step and shared conversations.
export function badgeKey(journey, navigator) {
  const step = journey?.next_action ? [journey.next_action.headline, journey.next_action.destination?.key] : [];
  const shared = (navigator?.discussions || []).map((d) => `${d.id}:${d.revision}`);
  return hash(JSON.stringify([step, shared]));
}
export function hasBadge(journey, navigator, store = globalThis.localStorage) {
  if (!journey?.next_action && !navigator) return false;
  try { return store?.getItem(BADGE_FLAG) !== badgeKey(journey, navigator); } catch { return false; }
}
export function markSeen(journey, navigator, store = globalThis.localStorage) {
  try { store?.setItem(BADGE_FLAG, badgeKey(journey, navigator)); } catch { /* storage blocked */ }
}

// ── render ──────────────────────────────────────────────────────────────
export function render(ctx) {
  const { data, safe, journey } = ctx;
  if (!data) return skeleton('guru');
  if (!introSeen()) return renderSlides({slides: INTRO_SLIDES, index: introIndex, safe, label: 'Meet Guru', eyebrow: 'MEET GURU', prefix: 'guru-intro', tag: 'section', extraClass: 'is-embedded', doneLabel: 'Start'});
  const nextKey = JSON.stringify([journey?.user?.user_id, journey?.clock, data.headline, data.topic_stage]);
  if (nextKey !== contextKey) { qa = null; reachCache = null; contextKey = nextKey; }
  const n = data.navigator;
  const stage = stageOf(data);
  const thinking = !!n?.pending_job;
  const dest = data.destination;
  const canOpen = dest?.eligible && dest?.request;
  const actions = quickActionsFor(data, journey?.surfaces || []);
  const topics = n?.enabled ? (n.topics || []) : chipsFor(data);
  const checklist = n?.checklist;
  // payments-verify A3: Guru subscription (Rs 199 a month). Locked -> a clear "Renew Guru" screen;
  // grace (a renewal failed) -> a gentle reminder with the date Guru stays open until.
  const sub = n?.subscription;
  const header = `<section class="p-guru-header guru-head">
      <div class="guru-avatar guru-orb" aria-hidden="true">G</div>
      <div class="guru-head-text"><div class="guru-name">Guru</div><div class="p-guru-role">Your relationship guide</div></div></section>`;
  if (sub?.required && sub.locked) {
    const offer = {...(sub.offer || {}), state: 'not_paid'};
    return `${header}<section class="card guru-renew" aria-labelledby="guru-renew-title"><span class="eyebrow">GURU</span>
      <h2 id="guru-renew-title">${sub.state === 'not_subscribed' ? 'Subscribe to Guru' : 'Renew Guru'}</h2>
      <p>${sub.state === 'not_subscribed' ? 'Guru helps you plan, reflect and talk things through, privately.' : 'Your Guru subscription has ended. Renew to keep chatting with Guru.'}</p>
      <p class="hint">Your private chat and notes are kept safely. You can still delete them in Settings.</p></section>
      ${payCard.render(offer, safe, {id: 'guru-pay', title: 'Guru'})}`;
  }
  // guru-admin (owner, 2 Dec): free access given in admin, Guru free for everyone, or just back to paid.
  const accessPill = sub?.free_for_all ? '<span class="guru-tester-pill guru-free-pill" role="note">Free for everyone</span>'
    : sub?.free_access ? `<span class="guru-tester-pill guru-free-pill" role="note">${sub.ends_at ? `Free access until ${safe(istDate(sub.ends_at))}` : 'Free access'}</span>`
    : sub?.tester ? '<span class="guru-tester-pill" role="note">Tester access (test mode)</span>' : '';
  const endingNote = sub?.state === 'free_ending' ? `<p class="notice guru-grace" role="status">${safe(sub.notice || 'Guru is now a paid feature. You can finish this conversation.')}</p>` : '';
  const graceNote = endingNote + (sub?.state === 'grace' ? `<p class="notice guru-grace" role="status">Your Guru renewal did not go through. Guru stays open until ${safe(dayMonth(sub.grace_until))}. <button type="button" class="text-button" id="guru-renew-now">Renew now</button></p>` : '');
  return `${graceNote}<section class="p-guru-header guru-head">
      <div class="guru-avatar guru-orb ${thinking ? 'is-thinking' : ''}" aria-hidden="true">G</div>
      <div class="guru-head-text"><div class="guru-name">Guru</div><div class="p-guru-role">Your relationship guide</div>
        <span class="guru-stage-pill">${safe(STAGE_LABELS[stage] || 'Dating')}</span>${accessPill}</div>
      <button type="button" class="text-button guru-help-link" data-quick="help" aria-controls="guru-support" aria-expanded="${supportOpen}">Need help?</button>
    </section>${supportOpen ? supportCard(safe) : ''}
    ${pageExplainer('guru', safe)}
    <section class="card guru-next" aria-labelledby="guru-next-title">
      <span class="eyebrow">YOUR NEXT STEP</span>
      <h2 id="guru-next-title">${safe(data.headline || 'Your next step')}</h2>
      ${data.body ? `<p>${safe(data.body)}</p>` : ''}
      ${canOpen ? `<button type="button" class="primary" id="guru-next-open">${safe(data.cta || 'Open')} <i class="icon-slot" data-icon="forward" aria-hidden="true"></i></button>` : ''}
    </section>
    ${stage === 'matching' ? '<p class="hint guru-grows">Guru grows with your journey. Here’s what you can do now…</p>' : ''}
    <div class="guru-quick" role="group" aria-label="Quick actions">${actions.map((a) => `<button type="button" class="guru-chip" data-quick="${safe(a.id)}">${icon(a.icon)}<span>${safe(a.label)}</span></button>`).join('')}</div>
    <section class="guru-ask" aria-labelledby="guru-ask-title"><h2 id="guru-ask-title" class="guru-section-title">Ask Guru</h2><p class="hint">Tap a question</p>
      <div class="p-quick-replies">${topics.map((t) => `<button type="button" class="p-quick-reply" data-${n?.enabled ? 'topic' : 'chip'}="${safe(t.id)}">${icon('question')}${safe(t.label)}</button>`).join('')}</div></section>
    ${!tipHidden() ? `<aside class="card guru-tip" aria-label="Tip of the day"><span class="eyebrow">TIP OF THE DAY</span><p>${safe(tipFor(stage))}</p><button type="button" class="text-button" id="guru-tip-hide" aria-label="Hide today’s tip">Hide</button></aside>` : ''}
    ${checklist?.available && CHECKLIST_STAGES.has(stage) ? `<section class="card guru-checklist" id="guru-checklist" aria-labelledby="guru-checklist-title"><h2 id="guru-checklist-title">Date prep checklist</h2><p class="hint">Private to you.</p>
      ${checklist.items.map((i) => `<label class="checkbox-row guru-check"><input type="checkbox" data-check="${safe(i.key)}" ${i.done ? 'checked' : ''}> ${safe(i.label)}</label>`).join('')}</section>` : ''}
    <div class="p-guru-thread">
      ${!qa && !n?.enabled ? `<div class="p-bubble-guru"><span>${safe(data.headline || 'Your next step')} · ${safe(data.body || 'Choose a topic below.')}</span></div>` : ''}
      ${qa ? `<div class="p-bubble-user">${safe(qa.question)}</div>
        <div class="p-bubble-guru"><span>${safe(qa.answer)}</span>
          ${qa.actionLabel ? `<button type="button" class="p-bubble-action" data-goto>${safe(qa.actionLabel)} <i class="icon-slot" data-icon="forward" aria-hidden="true"></i></button>` : ''}
        </div>` : ''}
    </div>
    ${(data.date_context?.prompts||[]).filter(p=>['Your partner appreciated','Something to reflect on'].includes(p.title)).map(p=>`<section class="card"><h3>${safe(p.title)}</h3><p>${safe(p.body)}</p></section>`).join('')}
    ${renderChat(n, safe, {aiAvailable: !!n?.ai_available})}
    ${renderMemories(n, safe)}
    ${renderTogether(n, safe)}
    ${n?.enabled ? '<section class="guru-danger"><button type="button" class="text-button" data-private-action="delete_private">Delete all my Guru data</button></section>' : ''}`;
}

// The one place every chip's question+answer+action gets decided — a plain
// function of (chip id, the SAME guidance response render() used, the
// journey surfaces needed to check an action's own eligibility, and a
// reach-counts fetcher) so it's testable without a DOM.
export async function answerFor(id, data, journeySurfaces, fetchReach) {
  const eligible = (key) => journeySurfaces?.find((s) => s.key === key)?.eligible;
  if (TOPICS[id]) {
    const [question, text, key] = TOPICS[id];
    const prompt = (data.date_context?.prompts || []).find(p =>
      id === 'build' ? p.title === 'Your last Debrief' : id === 'prepare' && p.title === 'Enjoy together');
    const target = journeySurfaces?.find(s => s.key === key);
    return {question, answer: text + (prompt ? ' ' + prompt.body : ''),
      actionLabel: target?.eligible && target?.request ? 'Open' : null, actionKey: key};
  }

  if (id === 'what_now') {
    const dest = data.destination;
    return { question: 'What now?', answer: data.body || data.headline || '',
      actionLabel: dest?.eligible && dest?.request ? (data.cta || 'Continue') : null, actionKey: dest?.key };
  }
  if (id === 'why_few_matches') {
    if (!reachCache) reachCache = await fetchReach();
    const mutual = reachCache?.counts?.mutual_open ?? 0, fit = reachCache?.counts?.fits_user_filters ?? 0;
    return { question: 'Why so few matches?', answer: `${mutual} of ${fit} who fit you are open to you. These are reciprocal filter counts, not guaranteed matches. Review your preferences only if you want to.`,
      actionLabel: eligible('reach') ? 'Open Reach' : null, actionKey: 'reach' };
  }
  if(data.date_context && ['date_prep','date_debrief','sharing'].includes(id)) {
    const item={date_prep:['Prepare for this date',data.date_context.prep,'calendar'],date_debrief:['Date Debrief',data.date_context.debrief||'Share what went well and any concerns, then choose what happens next.','debrief'],sharing:['Phone & socials',data.date_context.sharing,'after_date']}[id];
    const key=id==='date_prep'&&eligible('plan')?'plan':item[2];
    return {question:item[0],answer:item[1],actionLabel:eligible(key)&&journeySurfaces?.find(s=>s.key===key)?.request&&(id!=='date_debrief'||data.date_context.phase==='debrief')?'Open':null,actionKey:key};
  }
  const dc = data.dating_context;
  if (id === 'how_dating_works' && dc) {
    return { question: 'How Dating works', answer: [...(Array.isArray(dc.consent)?dc.consent:[dc.consent]),dc.playbook?.[0]].filter(Boolean).join(' '),
      actionLabel: eligible('week') ? 'See the week' : null, actionKey: 'week' };
  }
  if (id === 'before_we_meet' && dc?.date_prep) {
    const prep = dc.date_prep;
    const rulesSurface = ['plan', 'calendar'].find(eligible);
    return { question: 'Before we meet', answer: [prep.courtesies?.[0], prep.note].filter(Boolean).join(' '),
      actionLabel: rulesSurface ? 'Rules of engagement' : null, actionKey: rulesSurface };
  }
  const card = (data.also_open || []).find((_, i) => `also_${i}` === id);
  if (card) {
    return { question: card.title, answer: card.subtitle || '',
      actionLabel: card.destination?.eligible && card.destination?.request ? `Open ${card.title}` : null, actionKey: card.destination?.key };
  }
  return null;
}

let onlineCtx = null;
if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
  // Offline queue: back online -> the queued private message is sent once.
  window.addEventListener('online', () => { if (onlineCtx) resendQueued(onlineCtx); });
}

export function bind(root, ctx) {
  const { data, navigateTo, run, session, journey } = ctx;
  if (!data) return;
  payCard.bind(root, {open: () => navigateTo('pay', {product: 'guru', returnTo: 'guru'}), openPolicy: () => ctx.payments?.openPolicy?.()});
  root.querySelector('#guru-renew-now')?.addEventListener('click', () => navigateTo('pay', {product: 'guru', returnTo: 'guru'}));
  if (!introSeen()) {
    bindSlides(root, {prefix: 'guru-intro', count: INTRO_SLIDES.length, index: introIndex,
      onIndex: (i) => { introIndex = i; ctx.rerender ? ctx.rerender() : ctx.patch?.({...data}); },
      onDone: () => { markIntroSeen(); introIndex = 0; ctx.rerender ? ctx.rerender() : ctx.patch?.({...data}); }});
    return;
  }
  onlineCtx = ctx;
  markSeen(journey, data.navigator);                        // opening Guru clears the tab badge
  bindNavigator(root, ctx);
  const ask = (id) => run(async () => {
    const next = await answerFor(id, data, journey?.surfaces, () => session.get('/api/v1/reach'));
    if (next) qa = next;
  });
  root.querySelectorAll('[data-chip]').forEach((btn) => btn.addEventListener('click', () => ask(btn.dataset.chip)));
  root.querySelector('[data-goto]')?.addEventListener('click', () => { if (qa?.actionKey) navigateTo?.(qa.actionKey); });
  root.querySelector('#guru-next-open')?.addEventListener('click', () => { if (data.destination?.key) navigateTo?.(data.destination.key); });
  // Ask Guru: a topic chip asks that topic's question in the private chat.
  root.querySelectorAll('[data-topic]').forEach((btn) => btn.addEventListener('click', () => {
    const topic = btn.dataset.topic;
    const label = (data.navigator.topics || []).find((t) => t.id === topic)?.label || btn.textContent.trim();
    data.navigator._drafts = {topic};
    sendMessage(ctx, {topic, text: label, request_id: (globalThis.crypto?.randomUUID?.() || String(Date.now()))});
  }));
  const actions = quickActionsFor(data, journey?.surfaces || []);
  root.querySelectorAll('[data-quick]').forEach((btn) => btn.addEventListener('click', async () => {
    if (btn.dataset.quick === 'help') { openSupport(); return; }
    const a = actions.find((x) => x.id === btn.dataset.quick);
    if (!a) return;
    if (a.go) { navigateTo?.(a.go); return; }
    if (a.scroll) { const el = root.querySelector(a.scroll); el?.scrollIntoView?.({block: 'start'}); el?.querySelector('input,button,textarea')?.focus?.(); return; }
    if (a.clear) {
      if (!(await confirmAction({title: 'Clear your chat?', body: 'Your private conversation with Guru is deleted. Saved notes stay.', confirm: 'Clear chat', cancel: 'Keep it', danger: true}))) return;
      run(async () => ctx.patch?.({...data, navigator: await session.post('/api/v1/guru/private', {action: 'clear_history'})}));
      return;
    }
    if (a.answer) ask(a.answer);
  }));
  function bindSupport(card) {
    card.querySelector('[data-support="report"]')?.addEventListener('click', () => { try { navigateTo?.('report'); } catch { /* the card stays */ } });
    card.querySelector('[data-support="close"]')?.addEventListener('click', () => { supportOpen = false; card.remove(); root.querySelector('.guru-help-link')?.setAttribute('aria-expanded', 'false'); root.querySelector('.guru-help-link')?.focus(); });
  }
  function openSupport() {
    supportOpen = true;
    let card = root.querySelector('#guru-support');
    if (!card) { root.querySelector('.guru-head')?.insertAdjacentHTML('afterend', supportCard(ctx.safe || ((v) => String(v ?? '').replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)))); card = root.querySelector('#guru-support'); bindSupport(card); }
    root.querySelector('.guru-help-link')?.setAttribute('aria-expanded', 'true');
    card?.scrollIntoView?.({block: 'nearest'}); card?.focus?.({preventScroll: true});
  }
  const openCard = root.querySelector('#guru-support'); if (openCard) bindSupport(openCard);
  root.querySelector('#guru-tip-hide')?.addEventListener('click', () => { hideTip(); root.querySelector('.guru-tip')?.remove(); });
  // Extra C: checklist ticks are saved on the server; the box shows the server's answer.
  root.querySelectorAll('[data-check]').forEach((box) => box.addEventListener('change', () => run(async () => {
    const saved = await session.put('/api/v1/guru/checklist', {ticks: {[box.dataset.check]: box.checked}});
    ctx.patch?.({...data, navigator: {...data.navigator, checklist: saved}});
  })));
  // Extra D + quick-fixes bug 4: voice input. The words go into the box for the member to edit;
  // nothing is sent automatically. Listening shows live words; a second tap (or silence) stops it.
  // Where voice cannot work (no recogniser, or the microphone is not allowed) the mic says so calmly.
  const mic = root.querySelector('#guru-mic');
  const voiceNote = root.querySelector('#guru-voice-note');
  const say = (text) => { if (voiceNote) voiceNote.textContent = text || ''; };
  const voiceOff = () => { mic.dataset.voice = 'off'; mic.setAttribute('aria-disabled', 'true'); say(voice.UNAVAILABLE); };   // disabled, with a calm line
  if (mic) voice.available().then((ok) => { if (!ok) voiceOff(); }).catch(voiceOff);
  let listening = null;
  mic?.addEventListener('click', async () => {
    const box = root.querySelector('#guru-message');
    if (mic.dataset.voice === 'off') { say(voice.UNAVAILABLE); return; }
    if (listening) { listening.stop?.(); return; }
    listening = {};
    const base = box?.value || '';
    let why = '';
    const words = await voice.listen({controller: listening, reason: (r) => { why = r; },
      onPartial: (w) => { if (box) { box.value = (base ? base + ' ' : '') + w; box.dispatchEvent(new Event('input')); } },
      onState: (state) => {
        const on = state === 'listening';
        mic.classList.toggle('is-listening', on); mic.setAttribute('aria-pressed', String(on));
        mic.setAttribute('aria-label', on ? 'Stop listening' : 'Speak your message');
        say(on ? 'Listening… tap the mic again to stop.' : '');
      }});
    listening = null;
    if (box) box.value = base;
    if (words && box) { box.value = (box.value ? box.value + ' ' : '') + words; box.dispatchEvent(new Event('input')); box.focus(); }
    else if (why) say(why === 'denied' ? 'The microphone is not allowed for DhaShu. You can type instead.' : voice.UNAVAILABLE);
  });
}
