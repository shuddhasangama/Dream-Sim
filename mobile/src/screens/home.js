import * as plans from '../signupVision.js';
import {clockTime,scheduleTime} from '../dates.js';
import {greetingSelect} from '../ui/greeting.js';
import {savedStats,GROUPS,LABELS} from '../signupStats.js';
import {compactStatus} from '../homeStatus.js';
import {skeleton} from '../ui/skeleton.js';   // dec3 item 4: skeletons, never a bare "Loading…"
import {pageExplainer} from '../explainers.js';   // dec3 item 1a
import {dayMonth, weekRange} from '../dates.js';  // bgv-results: one date format everywhere (en-IN, IST)
import { heightLabel } from '../heightUnits.js';
import * as leaveGuard from '../leaveGuard.js';
import { optionLabel } from '../choiceLabels.js';   // next-fixes item 8
import { avatarMarkup, uploadPrompt } from '../ui/avatar.js';
import * as personal from './personal.js';
import { minimumFor } from './chemistry.js';
import { arrivalText, waitingCountdown, countdownFor } from './week.js';
import { statusChip } from '../ui/chip.js';
import { isCleared } from '../cleared.js';
let personalData=null, personalOwner=null;
// Home (design_handoff_app_ui_pulse/README.md, option "1a Pulse"): replaces
// the old Dashboard screen's presentation. Same data, same edit flows —
// Vision/Chemistry/Stats are still exactly screens/vision.js,
// screens/chemistry.js and statsFields.js's editableFieldsForm, just reached
// through three rings and one detail card instead of two collapsible
// accordions and a stat-rows list.
//
// ctx additions main.js provides beyond the usual buildCtx() shape (see
// main.js's own comments for why each lives there rather than here):
//   folds        — { vision: {open,data,error}, chemistry: {open,data,error} },
//                  eagerly loaded (main.js's load()) so the rings have a
//                  real percentage the moment Home first renders, not only
//                  after the person taps in.
//   dashboardStats/statsSummary — the existing Stats editor's own state.
//   weekSummary  — GET /api/v1/week's last response, fetched alongside
//                  profile/stats so the "Next up" card has a real source
//                  (mobile-journey-build-spec.md's own weekly schedule),
//                  never a client-side guess at what's next.
//   toggleFold(key) — flips folds[key].open without forcing a refetch
//                  (the data is already fresh from load()).

// The four fixed Vision pillars are look-and-feel copy for the ring/tiles
// ONLY — never business logic. The real list is always element_keys, from
// GET /api/v1/profile/vision's own response (folds.vision.data); this
// constant is nothing but the label a client shows before that request
// resolves at least once, the same fallback role DASHBOARD_STAT_ROWS plays
// for Stats below.
const VISION_PILLARS_FALLBACK = ['Intimacy', 'Kids', 'Cohabitate', 'Travel together'];

// Every stat row the web dashboard shows, in its exact order (unchanged
// from the old renderDashboard) — reused here for the Stats ring's fact
// tiles and CTA form.
export const DASHBOARD_STAT_ROWS = [
  ['age', 'Age', ''], ['height_cm', 'Height', ''], ['weight_kg', 'Weight', ' kg'],
  ['waist_in', 'Waist', ' in'], ['income_band', 'Salary band', ''], ['diet', 'Diet', ''],
  ['education', 'Education', ''], ['nationality', 'Nationality', ''],
  ['employment_category','Employment category',''],
  ['religion', 'Religion', ''],
  ['has_children', 'Already has children', ''], ['children_count', 'Number of children', ''],
];

const stanceOf = (goal) => (Array.isArray(goal?.stance) ? goal.stance : goal?.stance ? [goal.stance] : []);

// ── ring math (exported: unit-testable without a DOM) ────────────────────

// A conic-gradient string for a 0–100 ring, `color` filled clockwise from
// 12 o'clock over `track` (round4-fixes-spec.md §3's "conic progress fill",
// same technique the REACH hero ring below reuses). A ring at 0% still
// shows a sliver so it never reads as "broken" rather than "just started".
export function ringGradient(pct, color, track) {
  const clamped = Math.min(100, Math.max(0, pct));
  const deg = Math.max(6, (clamped / 100) * 360);
  return `conic-gradient(${color} 0deg ${deg}deg, ${track} ${deg}deg 360deg)`;
}

// Vision: how many of the fixed pillars have a real answer. Travel together
// carries no sub-selection (onboarding.py/vision.py: it is "selected" on its
// own), so its bare presence in `goals` already counts as answered; every
// other pillar needs at least one stance/sub-selection.
export function visionProgress(visionData) {
  const elementKeys = visionData?.element_keys || VISION_PILLARS_FALLBACK;
  const goals = visionData?.goals || [];
  const byKey = new Map(goals.map((g) => [g.key, g]));
  const answered = elementKeys.filter((k) => byKey.has(k) && (k === 'Travel together' || stanceOf(byKey.get(k)).length > 0)).length;
  return { answered, total: elementKeys.length || 1, pct: Math.round((answered / (elementKeys.length || 1)) * 100) };
}

// Stats: the BGV-verified group, currently verified (round4-fixes-spec.md
// §4's `group`/`check` fields) — "5/5" is literal, not a mock number, since
// stats_edit.VERIFIED is exactly five fields.
export function statsProgress(statsSummary) {
  const verified = (statsSummary?.rows || []).filter((r) => r.group === 'verified');
  const done = verified.filter((r) => r.check === 'verified').length;
  return { answered: done, total: verified.length || 5, pct: Math.round((done / (verified.length || 5)) * 100) };
}

// Chemistry: activities with a bucket pick, out of every activity offered.
export function chemistryProgress(chemistryData) {
  const total = (chemistryData?.activity_options || []).length || 1;
  const done = Object.keys(chemistryData?.activities || {}).length;
  return { answered: done, total, pct: Math.round((done / total) * 100) };
}

// ── "Next up": the next moment from the real weekly schedule ─────────────
// grid.rows[].days[].moments already carries `past` (week_map.grid()'s own
// clock comparison) — the first non-past moment, in day/hour order, is
// "what's coming", exactly the same source Week's own accordion reads.
export function nextUpcoming(weekSummary) {
  const grid = weekSummary?.schedule?.grid;
  if (!grid) return null;
  const dayIndex = (d) => grid.days.findIndex((x) => x.day === d);
  const flat = [];
  grid.rows.forEach((row) => row.days.forEach((d) => (d.moments || []).forEach((m) => flat.push(m))));
  flat.sort((a, b) => (dayIndex(a.day) - dayIndex(b.day)) || (a.hour - b.hour));
  return flat.find((m) => !m.past) || null;
}

// ── dec3 Option A: one completeness rule per part, from the real saved data ──
// Used by Home's rings, the greeting ("X of 3 complete"), the Next step card and each part's own
// panel, so every place counts the same way. state: done | progress | todo | loading | unavailable.
export const PARTS = [
  { key: 'vision', label: 'Vision', icon: 'vision' },
  { key: 'stats', label: 'Stats', icon: 'stats' },
  { key: 'chemistry', label: 'Chemistry', icon: 'chemistry' },
];
const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
// Custom together can omit Intimacy. Every plan needs at least one other pillar.
export function visionCompletion(data) {
  const goals = data?.goals || [];
  const intimacy = stanceOf(goals.find((g) => g.key === 'Intimacy'));
  const intimacyOk = intimacy.includes('Emotional') || (data?.template_key === 'custom' && goals.length > 0);
  const others = goals.filter((g) => g.key !== 'Intimacy' && (g.key === 'Travel together' || ['Kids', 'Cohabitate'].includes(g.key) || stanceOf(g).length > 0)).length;
  const answered = (intimacyOk ? 1 : 0) + (others > 0 ? 1 : 0);
  const state = answered === 2 ? 'done' : (goals.length ? 'progress' : 'todo');
  const next = !intimacyOk ? (goals.length ? 'Choose Emotional intimacy in Vision' : 'Answer the Vision questions') : 'Add one more pillar to Vision';
  return { state, answered, total: 2, pct: answered * 50,
    line: state === 'done' ? `${plans.planLabel(data) || 'Your plan'} · done` : state === 'progress' ? `${answered} of 2 · finish` : 'Start', next };
}
// Stats: every row the Stats panel shows (DASHBOARD_STAT_ROWS) that the server sends. "Number of
// children" only counts when "Already has children" is Yes. Same count as the Stats panel's own line.
export function statsCompletion(summary) {
  const rows = new Map((summary?.rows || []).map((r) => [r.key, r]));
  const keys = DASHBOARD_STAT_ROWS.map(([k]) => k).filter((k) => rows.has(k))
    .filter((k) => k !== 'children_count' || rows.get('has_children')?.value === 'Yes');
  const filled = (v) => v !== null && v !== undefined && v !== '' && !(Array.isArray(v) && !v.length);
  const answered = keys.filter((k) => filled(rows.get(k).value)).length, total = keys.length;
  const missing = total - answered;
  const state = !total ? 'todo' : missing === 0 ? 'done' : answered ? 'progress' : 'todo';
  return { state, answered, total, pct: total ? Math.round((answered / total) * 100) : 0,
    line: state === 'done' ? `${answered} of ${total} · done` : state === 'progress' ? `${answered} of ${total} · finish` : 'Start',
    next: `Add ${plural(missing, 'more detail', 'more details')} to Stats` };
}
// Chemistry (chemistry_choices.validate): at least min_activities sorted, catalogue or own.
export function chemistryCompletion(data) {
  const minimum = minimumFor(data);
  const answered = Object.keys(data?.activities || {}).length;
  const state = answered >= minimum ? 'done' : answered ? 'progress' : 'todo';
  return { state, answered, total: minimum, pct: Math.min(100, Math.round((answered / minimum) * 100)),
    line: state === 'done' ? `${plural(answered, 'activity', 'activities')} · done` : state === 'progress' ? `${answered} of ${minimum} · finish` : 'Start',
    next: state === 'todo' ? 'Sort your Chemistry activities' : `Add ${plural(minimum - answered, 'more activity', 'more activities')} to Chemistry` };
}
export function partCompletion(key, ctx) {
  if (key === 'stats') return ctx.statsSummary ? statsCompletion(ctx.statsSummary) : { state: ctx.statsSummary === null ? 'unavailable' : 'loading', pct: 0, line: '' };
  const f = ctx.folds?.[key];
  if (f?.error) return { state: 'unavailable', pct: 0, line: 'Not available right now' };
  if (!f?.data) return { state: 'loading', pct: 0, line: '' };
  return key === 'vision' ? visionCompletion(f.data) : chemistryCompletion(f.data);
}
// The single most important next action (dark card). null: everything is done (the card hides).
const datingPair = j => !!(j?.current_lock_in && (!j.user?.journey_state || j.user.journey_state === 'dating'));
const milestoneFirst = j => !!(j?.current_lock_in || j?.current_date_plan || j?.user?.journey_state === 'dating' && isCleared(j.user) && j.next_action);
export function nextStep(ctx) {
  if (milestoneFirst(ctx.journey)) return null;
  const parts = PARTS.map((p) => ({ ...p, ...partCompletion(p.key, ctx) }));
  const gap = parts.find((p) => p.state === 'progress' || p.state === 'todo');
  const verified = isCleared(ctx.journey?.user);   // nothing to finish while background checks are switched off
  if (!gap && !verified && parts.every((p) => p.state === 'done')) return { key: 'verify', title: 'Finish verification', body: 'Your profile is complete. Verify once to start receiving matches.' };
  if (gap) return { key: gap.key, title: gap.next, body: `${gap.label}: ${gap.line}.` };
  return null;
}
export function greeting(date = new Date()) {
  const h = date.getHours();
  return h < 12 ? 'GOOD MORNING' : h < 17 ? 'GOOD AFTERNOON' : 'GOOD EVENING';
}
// ── dec3 phone fixes K (owner, 3 Dec): "design A, progress rings", exactly ──────────────────
// Each ring: a 48-unit SVG (track r=20, 3.2 wide, clay; value r=20, round caps, started at 12 o'clock),
// dasharray 126 and a dashoffset from the real %. Terracotta when done, coral while in progress. The part's
// own icon (icons.js: vision = eye, stats = person, chemistry = star) sits at exactly 32 px, absolutely centred
// (home.css), so no text or padding can push it off centre.
export const RING_DASH = 126;
export const RING_COLOR = { done: '#9E4F35', progress: '#ed7658' };
export const ringOffset = (pct) => +(RING_DASH * (1 - Math.min(100, Math.max(0, Number(pct) || 0)) / 100)).toFixed(2);
export const PART_ICON = { vision: 'vision', stats: 'stats', chemistry: 'chemistry', verify: 'verified' };
// One 32 px part icon, the same markup wherever a part appears (rings, the part panel header, Next step).
export const partIcon = (key, extra = '') => `<span class="part-icon${extra ? ` ${extra}` : ''}" aria-hidden="true"><i class="icon-slot" data-icon="${PART_ICON[key] || key}" aria-hidden="true"></i></span>`;

// Motion (K2): the entrance (header, greeting, ring card, Next step, Week card) and the 0 -> value ring fill
// play ONCE per app session, on the first render that has real data. A short window keeps the same classes
// on the busy + settled renders of that first moment (identical HTML, so quiet paints leave them alone);
// after it, every render is static, so a background refresh never re-animates or moves anything that
// keepView / the scroll keeper measures. Reduced motion: never.
const ENTER_MS = 1000;
let enteringNow = false;   // this render plays the entrance (bind() adds the brand bar to it)
let enterUntil = 0;   // 0: not played yet; -1: skipped (reduced motion); otherwise the window's end
const prefersReduced = () => !!globalThis.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
export function motionGate(loading, { now = Date.now(), reduced = prefersReduced() } = {}) {
  if (loading) return false;
  if (!enterUntil) enterUntil = reduced ? -1 : now + ENTER_MS;
  return enterUntil > 0 && now < enterUntil;
}
// A part that turns done between two renders gets one gentle check pop (kept for its short window).
const POP_MS = 700;
let lastStates = null, popUntil = {};
export function justDone(parts, { now = Date.now(), reduced = prefersReduced() } = {}) {
  const prev = lastStates;
  lastStates = Object.fromEntries(parts.map(({ part, c }) => [part.key, c.state]));
  if (reduced) { popUntil = {}; return new Set(); }
  for (const { part, c } of parts) {
    const was = prev?.[part.key];
    if (c.state === 'done' && (was === 'progress' || was === 'todo')) popUntil[part.key] = now + POP_MS;
  }
  return new Set(Object.keys(popUntil).filter((k) => popUntil[k] > now && lastStates[k] === 'done'));
}
export function resetHomeMotion() { enterUntil = 0; lastStates = null; popUntil = {}; }

// Week card line, recomputed every minute while Home is showing (one timer, no network).
export function weekLineText(weekSummary, nowMs = Date.now()) {
  const w = weekSummary?.waiting, arrive = arrivalText(w);
  const left = w ? waitingCountdown(weekSummary.clock, nowMs).replace(/ to go$/, '') : '';
  return arrive ? `Your matches arrive ${arrive}${left ? ` · in ${left}` : ''}` : (weekSummary?.clock ? countdownFor(weekSummary, nowMs) : '');
}
let latestWeek = null, weekTimer = null;
export function stopWeekTimer() { if (weekTimer) clearTimeout(weekTimer); weekTimer = null; }
function startWeekTimer(root) {
  stopWeekTimer();
  if (!root?.querySelector?.('.h-week-when')) return;
  const tick = () => {
    const el = root.isConnected === false ? null : root.querySelector('.h-week-when');
    if (!el) { weekTimer = null; return; }   // Home left: the timer ends with it
    const line = weekLineText(latestWeek);
    if (line && el.textContent !== line) el.textContent = line;
    weekTimer = setTimeout(tick, 60000 - (Date.now() % 60000) + 50);
  };
  weekTimer = setTimeout(tick, 60000 - (Date.now() % 60000) + 50);
}

const SK_COL = `<div class="h-col is-loading" aria-hidden="true"><span class="h-ring is-sk"><svg class="h-ring-svg" viewBox="0 0 48 48" focusable="false"><circle class="h-ring-track" cx="24" cy="24" r="20" fill="none" stroke="#F3DFD5" stroke-width="3.2"/></svg></span><span class="h-col-name"><span class="sk hk-sk-bar"></span></span><span class="h-col-status"><span class="sk hk-sk-bar is-short"></span></span></div>`;
function ringColumn(part, c, selected, { animate, turn, pop }, safe) {
  if (c.state === 'loading') return SK_COL;
  const pct = c.state === 'done' ? 100 : c.pct || 0;
  const off = pct > 0 ? ringOffset(pct) : RING_DASH;
  const tone = c.state === 'done' ? 'is-done' : c.state === 'progress' ? 'is-progress' : c.state === 'unavailable' ? 'is-unavailable' : 'is-todo';
  const color = RING_COLOR[c.state] || 'none';
  const label = part.label;
  return `<button type="button" class="h-col ${tone}${selected ? ' is-selected' : ''}${turn ? ' is-turn' : ''}${pop ? ' is-just-done' : ''}" data-ring="${part.key}" aria-pressed="${selected}" aria-label="${safe(label)}">
      <span class="h-ring"><svg class="h-ring-svg" viewBox="0 0 48 48" aria-hidden="true" focusable="false"><circle class="h-ring-track" cx="24" cy="24" r="20" fill="none" stroke="#F3DFD5" stroke-width="3.2"/>
        <circle class="h-ring-value${animate ? ' is-animated' : ''}" cx="24" cy="24" r="20" fill="none" stroke="${color}" stroke-width="3.2" stroke-linecap="round" stroke-dasharray="${RING_DASH}" stroke-dashoffset="${off}" transform="rotate(-90 24 24)" style="--c:${RING_DASH};--off:${off}"/></svg>
        <span class="h-ring-icon"><i class="icon-slot" data-icon="${PART_ICON[part.key]}" aria-hidden="true"></i></span></span>
      <span class="h-col-name">${safe(part.label)}</span>

    </button>`;
}

// ── rendering ──────────────────────────────────────────────────────────

const RING_DEFS = [
  { key: 'vision', label: 'Vision', color: 'var(--p-vision)', cta: 'Review Vision' },
  { key: 'stats', label: 'Stats', color: 'var(--p-success)', cta: 'Review Stats' },
  { key: 'chemistry', label: 'Chemistry', color: 'var(--p-grad2)', cta: 'Review Chemistry' },
];

// Which ring's detail card is showing — module-level like reach.js's
// `moreFiltersOpen`, since every mutation re-renders the whole app and this
// is purely a client-side selection, not server state.
let selectedRing = 'vision';
let revealPart = false;   // dec3: bring the opened part into view after the next render (a member's tap only)
// Called by main.js's openHomeRing() when a link elsewhere (a Guru tile, a
// stale next-action) points at 'vision'/'stats'/'chemistry' — Home is where
// all three actually live now, so the ring just gets pre-selected.
export function selectRing(key) { if (RING_DEFS.some((r) => r.key === key)) selectedRing = key; }

export function ringTiles(key, ctx) {
  const { folds, statsSummary, safe } = ctx;
  if (key === 'vision') {
    const f = folds.vision;
    if (f.error) return { blocked: f.error };
    if (!f.data) return { blocked: 'This isn’t available right now.' };
    const elementKeys = f.data.element_keys || VISION_PILLARS_FALLBACK;
    const byKey = new Map((f.data.goals || []).map((g) => [g.key, g]));
    const tiles = elementKeys.slice(0, 4).map((k) => ({
      key: k === 'Kids' ? 'Want Kids' : k, value: k === 'Intimacy' ? (stanceOf(byKey.get(k)).join(', ') || 'None selected') : byKey.has(k) ? 'Yes' : 'No',
    }));
    return { tiles, summary: plans.planLabel(f.data) };
  }
  if (key === 'chemistry') {
    const f = folds.chemistry;
    if (f.error) return { blocked: f.error };
    if (!f.data) return { blocked: 'This isn’t available right now.' };
    const { answered, total } = chemistryProgress(f.data);
    const words = Object.fromEntries((f.data.buckets || []).map((b) => [b[0], b[2]]));   // bug-chem: words, not ids
    const tiles = Object.keys(f.data.activities || {}).filter(a => f.data.activities[a]).slice(0, 4).map((a) => ({ key: a, value: f.data.activities?.[a] ? (words[f.data.activities[a]] || f.data.activities[a]) : 'Not answered' }));
    return { tiles, summary: 'Interests & openness' };
  }
  // stats
  const rows = statsSummary?.rows || [];
  const byKey = new Map(rows.map((r) => [r.key, r]));
  const verified = [['age','Age'],['employment_category',LABELS.employment_category]];
  const shown = (k) => (k === 'height_cm' && byKey.get(k)?.value != null ? heightLabel(byKey.get(k).value) : optionLabel(k, byKey.get(k)?.value));
  // icon batch fix (found in the merge run): the verified mark is drawn by the tile, outside the
  // escaped value. Building it into the value made the escaped HTML show as text.
  const tiles = verified.map(([k, label]) => ({ key: label, verified: byKey.get(k)?.check === 'verified', value: String(shown(k) ?? (byKey.get(k)?.check === 'verified' ? '' : '—')) }));
  tiles.push({key: 'City (Date)', value: ctx.profile?.city || ctx.profile?.stats?.city || '—'});
  const places = statsSummary?.details?.neighbourhoods ?? ctx.profile?.neighbourhoods ?? ctx.profile?.stats?.neighbourhoods;
  const names = Array.isArray(places) ? places.filter(id => typeof id === 'string').map(id => statsSummary?.neighbourhood_labels?.[id] || id.replaceAll('-', ' ').replace(/\b\w/g, c => c.toUpperCase())) : [];
  tiles.push({key: 'Neighbourhood', value: names.join(', ') || '—'});
  const { answered, total } = statsProgress(statsSummary);
  return { tiles, summary: 'About you' };
}

// Home follows the server action, not a schedule timestamp that may belong to another task.
// Owner decision 2026-11-27: while the server's DHASHU_PAYMENT_BYPASS is on, the
// dashboard carries payment_bypass:true and Home says so in one small line.
// feat-exit: a relationship that is ending (either side) or in its cool-off gets one clear card.
export function exitCard(journey, safe) {
  const e = journey?.exit;
  if (!e) return '';
  const cool = e.status === 'cooloff';
  const ends = e.cooloff_ends ? dayMonth(e.cooloff_ends) : '';
  const title = cool ? 'Your cool-off' : e.started_by_me ? 'Ending your relationship' : 'Your partner has ended the relationship';
  const body = cool ? (ends ? `Take this time for yourself. You can return to matching after ${ends}.` : 'Take this time for yourself.')
    : e.started_by_me ? 'Your partner has been told. Their 3 days to respond are running.' : 'We are sorry. You have 3 days to share your thoughts privately, if you want to.';
  return `<section class="card exit-home-card" aria-labelledby="exit-home-title"><h2 id="exit-home-title">${safe(title)}</h2><p>${safe(body)}</p>
    <button type="button" class="primary" id="exit-home-open" data-couple="${safe(e.couple_id)}" data-exit="${safe(e.exit_id)}" data-stage="${safe(e.stage)}">See next steps</button></section>`;
}

export function testModeNote(journey) {
  return journey?.payment_bypass === true
    ? '<p class="hint test-mode-note" role="note" id="test-mode-note">Test mode: payments off</p>' : '';
}

export function nextUpCard(journey, weekSummary) {
  const action = journey?.next_action;
  if (!action || (!action.headline && !action.body)) return null;
  const dest = action.destination;
  return {
    title: milestoneFirst(journey) ? action.headline : compactStatus(action)[0],
    body: milestoneFirst(journey) ? action.body : compactStatus(action)[1],
    eyebrowTime: null,
    actionable: !!(dest && dest.eligible && dest.request),
    destinationKey: dest?.key,
  };
}

// 4 Dec: the greeting. "Asha, your profile is complete" with a real first name; with none
// (empty, spaces, the old 'there' fallback, a placeholder "Your…") no name and no comma:
// "Your profile is complete". `name` is raw (the caller escapes it); `words` is fixed text.
export function greetingTitle(displayName, complete) {
  const first = String(displayName ?? '').trim().split(/\s+/)[0] || '';
  const name = /^(there|your)$/i.test(first) ? '' : first;
  const rest = complete === 3 ? 'profile is complete' : `profile is ${complete} of 3 complete`;
  return {name, words: ''};
}

export function render(ctx) {
  if(personalOwner!==ctx.journey?.user?.user_id){personalData=null;personalOwner=ctx.journey?.user?.user_id;lastStates=null;popUntil={};}
  const { journey, folds, dashboardStats, statsSummary, weekSummary, safe, busy } = ctx;
  const user = journey.user;
  const nextUp = nextUpCard(journey, weekSummary);

  const readOnly = datingPair(journey) && ['stats','vision'].includes(selectedRing);
  const detail = ringTiles(selectedRing, ctx);
  const ringDef = RING_DEFS.find((r) => r.key === selectedRing);
  const canReview = selectedRing !== 'vision' || readOnly || (folds.vision.data?.rc_open === true &&
    journey.surfaces?.find(s=>s.key==='reach')?.eligible !== false);
  const editorOpen = canReview && (selectedRing === 'stats' ? !!dashboardStats : !!folds[selectedRing]?.open);

  const inline = ['vision','stats'].includes(selectedRing);
  const parts = PARTS.map((p) => ({ part: p, c: partCompletion(p.key, ctx) }));
  const complete = parts.filter((x) => x.c.state === 'done').length;
  const loading = parts.some((x) => x.c.state === 'loading');
  const animate = motionGate(loading);   // K2: entrance + ring fill, once per app session
  enteringNow = animate;
  const enter = (n) => (animate ? ` hk-enter hk-d${n}` : '');
  const pops = loading ? new Set() : justDone(parts);
  const step = nextStep(ctx);
  latestWeek = weekSummary;
  const weekLine = weekLineText(weekSummary);
  const title = greetingTitle(user.display_name, complete);

  // dec3 Option A ("Progress rings"), the same before and after verification. The header (DhaShu mark,
  // Verified / Not verified chip) is the app's brand bar above this screen.
  return `<section class="h-greet${enter(1)}">
      <div class="h-greet-copy">
        <p class="h-eyebrow">${greeting()}</p>
        <h1 class="h-title">${safe(title.name || 'Welcome')}</h1>
        ${journey.clock?.day ? `<p class="home-time">${safe(journey.clock.day)} · ${clockTime(journey.clock.hour??0,journey.clock.minute??0)} IST</p>` : ''}
      </div>
      <div class="h-avatar-stack"><button type="button" id="p-avatar" class="p-avatar" aria-label="${journey.own_avatar?.photo ? 'View' : 'Choose'} your avatar" ${busy ? 'disabled' : ''}>${avatarMarkup({photo: journey.own_avatar?.photo, name: user.display_name, size: 'sm', alt: 'Your avatar'}, safe)}</button>${journey.clock ? `<p class="h-week-label">${safe(weekRange(journey.clock.week))}</p>` : ''}</div>
    </section>


    ${journey.stage_indicator?.show ? `<div class="p-stage-stepper" role="list" aria-label="${safe(journey.stage_indicator.label)}">
      ${(journey.stage_indicator.stages || []).map((st) => `<div role="listitem" class="p-stage-col">
        <div class="p-stage-bar ${st.state === 'current' ? 'is-current' : ''}"></div>
        <span class="p-stage-label ${st.state === 'current' ? 'is-current' : ''}">${safe(st.label)}</span>
      </div>`).join('')}
    </div>` : ''}

    ${loading && !milestoneFirst(journey) ? '<div class="home-status" aria-busy="true"><strong>Loading your profile</strong><span>Please wait a moment.</span></div>' : step ? `<button type="button" class="home-status" id="home-next-step" data-step="${safe(step.key)}"><strong>${safe(step.key==='verify'?'Verification needed':`Complete ${PARTS.find(p=>p.key===step.key)?.label || 'your profile'}`)}</strong><span>${safe(step.key==='verify'?'Complete your identity checks.':'Review and save your choices.')}</span></button>` : `<${nextUp?.actionable?`button type="button" id="p-next-up" data-destination="${safe(nextUp.destinationKey || '')}"`:'div'} class="home-status"><strong>${safe(nextUp?.title || 'You’re up to date')}</strong><span>${safe(scheduleTime(nextUp?.body || 'Your next step will appear here.'))}</span></${nextUp?.actionable?'button':'div'}>`}

    <section class="h-rings${enter(2)}" aria-label="Your profile" ${loading ? 'data-skeleton="rings" aria-busy="true"' : ''}>
      ${parts.map(({part, c}) => ringColumn(part, c, selectedRing === part.key, {animate, turn: step?.key === part.key, pop: pops.has(part.key)}, safe)).join('')}
    </section>

    <div class="p-detail-card" id="home-part">
      ${inline && editorOpen ? `<button class="p-outline-cta profile-review-toggle" type="button" id="p-close-editor" aria-expanded="true">${readOnly?'View full '+ringDef.label:ringDef.cta}</button>
      <div class="p-editor-panel" data-editor-body="${selectedRing}">
        ${readOnly ? readProfile(selectedRing,ctx) : selectedRing==='stats' ? renderStatsEditor(ctx) : renderFoldBody(selectedRing,ctx)}
        ${pageExplainer(selectedRing,safe)}
      </div>` : `<div class="p-detail-head"><span class="h-part-head">${partIcon(selectedRing, 'h-part-icon')}<span class="p-detail-title">${ringDef.label}</span></span>
        ${selectedRing === 'vision' && detail.summary ? `<span class="p-detail-summary">${safe(detail.summary)}</span>` : ''}
      </div>

      ${detail.blocked ? `<p class="hint">${safe(detail.blocked)}</p>` : `<div class="p-fact-grid">${(detail.tiles || []).map((t) => `<div class="p-fact-tile"><div class="p-fact-key">${safe(t.key)}</div><div class="p-fact-value">${t.verified ? '<i class="icon-slot" data-icon="verified" aria-hidden="true"></i> ' : ''}${safe(t.value)}</div></div>`).join('')}</div>`}
      ${canReview && !detail.blocked ? (editorOpen ? '' : `<button type="button" class="p-outline-cta${inline?' profile-review-toggle':''}" ${inline?'aria-expanded="false"':''} data-open-editor="${selectedRing}">${readOnly ? 'View full ' + ringDef.label : ringDef.cta} ${inline?'':'<i class="icon-slot" data-icon="forward" aria-hidden="true"></i>'}</button>`) : ''}`}
    </div>

    ${uploadPrompt(!!journey.own_avatar?.photo, safe, 'home-avatar-prompt')}
    ${testModeNote(journey)}
    ${exitCard(journey, safe)}

    ${!datingPair(journey) && journey.background_prompt ? `<section class="p-card background-prompt" role="status" aria-label="Background details">
      <h2>Please confirm your background details</h2>
      <p>Your ethnicity / cultural background is empty. It is optional — add it if you would like it on your match profile.</p>
      <button type="button" class="primary" id="background-prompt-review">Review background</button>
      <button type="button" class="text-button" id="background-prompt-dismiss">Not now</button>
    </section>` : ''}

    ${journey.current_lock_in || journey.current_date_plan ? '' : laterCard(journey, safe)}

    ${editorOpen && !inline ? `<div class="p-editor-panel" data-editor-body="${selectedRing}">
      ${renderFoldBody(selectedRing, ctx)}
      <button type="button" class="secondary" id="p-close-editor" style="margin-top:10px;">Close</button>
    </div>` : ''}`;
}

export function readProfile(key,ctx) {
  if(key==='stats') return savedStats(ctx,personalData);
  const vision=ctx.folds.vision;
  if(vision.error) return `<p class="warn">${ctx.safe(vision.error)}</p>`;
  return vision.data ? plans.savedVision(vision.data,ctx.safe) : skeleton('default');
}

function renderStatsEditor(ctx) {
  const { dashboardStats, safe } = ctx;
  const { editableFieldsForm } = ctx.statsFields;
  const details=dashboardStats._health?{...personalData,health:dashboardStats._health}:personalData;
  const health=details?personal.render({data:details,safe,healthOnly:true,expanded:!!dashboardStats._health}):'';
  return editableFieldsForm(dashboardStats,safe,'dashboard-stats-form',{
    groups:GROUPS, labels:LABELS, health,
    greeting:greetingSelect(dashboardStats.boundary_options,dashboardStats._draftBoundary??dashboardStats.boundary,safe),
    values:{...ctx.profile?.stats,...dashboardStats.details}
  });
}

function renderFoldBody(key, ctx) {
  const f = ctx.folds[key];
  if (f.error) return `<p class="warn">${ctx.safe(f.error)}</p>`;
  if (!f.data) return skeleton('default');
  if(key==='vision') return ctx.screens.vision.render({...ctx,data:f.data,homeReview:true});
  return `<details class="home-profile-details" data-profile-details="${key}" ${f.detailsOpen ? 'open' : ''}><summary>Chemistry</summary>${ctx.screens[key].render({ ...ctx, data: f.data, patch: (next) => { f.data = next; } })}</details>`;
}

export async function loadStatsReview(session){
  const [stats,details]=await Promise.all([session.get('/api/v1/profile/stats'),session.get('/api/v1/profile/personal')]);
  personalData=details;
  return stats;
}

// bug-setup: one gentle reminder for optional sign-up details left with "Set up later". "Not now"
// hides it on this phone for a week; it never blocks anything.
const LATER_KEY = 'dhashu.setupLater.hiddenUntil';
function laterHidden() { try { return Number(localStorage.getItem(LATER_KEY) || 0) > Date.now(); } catch { return false; } }
function laterCard(journey, safe) {
  const gaps = journey?.setup_later?.date_preferences || [];
  if (!gaps.length || laterHidden()) return '';
  return `<section class="p-card setup-later" role="status" aria-label="Finish your date preferences">
      <h2>Finish your date preferences</h2>
      <p>Optional for now. You will need them before choosing a date time: ${safe(gaps.join(', '))}.</p>
      <div class="action-row"><button type="button" class="primary" id="setup-later-open">Set them now</button>
      <button type="button" class="text-button" id="setup-later-hide">Not now</button></div>
    </section>`;
}

export function bind(root, ctx) {
  const { run, session, navigateTo, folds, dashboardStats } = ctx;
  root.querySelectorAll('[data-profile-details]').forEach(el => el.addEventListener('toggle', () => { folds[el.dataset.profileDetails].detailsOpen = el.open; }));

  root.querySelector('#exit-home-open')?.addEventListener('click', (e) => { const d = e.currentTarget.dataset; navigateTo('exit', {coupleId: d.couple, exitId: d.exit, stage: d.stage}); });
  if(!datingPair(ctx.journey)&&personalData&&selectedRing==='stats'&&dashboardStats) personal.bind(root,{...ctx,data:personalData,patch:next=>{
    personalData=next;
    ctx.setDashboardStats({...dashboardStats,_health:null,_saved:true,_error:null});
  }});
  root.querySelector('#p-avatar')?.addEventListener('click', () => navigateTo('avatar'));
  root.querySelectorAll('[data-open-avatar]').forEach((b) => b.addEventListener('click', () => navigateTo('avatar')));
  root.querySelector('#p-next-up')?.addEventListener('click', (e) => navigateTo(e.currentTarget.dataset.destination));

  // vis-chem: ask BEFORE run(): run() re-renders first, which would drop the unsaved edits.
  // ui-ux 8: the question comes from the shared confirm sheet, so it is awaited.
  root.querySelectorAll('[data-ring]').forEach((btn) => btn.addEventListener('click', async () => {
    if (btn.dataset.ring !== selectedRing && !(await leaveGuard.confirmLeave())) return;
    revealPart = true;   // dec3: tapping a column opens that part (its panel comes into view)
    run(async () => { leaveGuard.disarm(); selectedRing = btn.dataset.ring; });
  }));
  // dec3 Option A: the dark Next step card. Verification, or the part that is not finished yet (opened
  // straight into its editor).
  root.querySelector('#home-next-step')?.addEventListener('click', async (e) => {
    const key = e.currentTarget.dataset.step;
    if (key === 'verify') { navigateTo('verify'); return; }
    if (key !== selectedRing && !(await leaveGuard.confirmLeave())) return;
    revealPart = true;
    run(async () => {
      leaveGuard.disarm(); selectedRing = key;
      if (key === 'stats') { ctx.setDashboardStats(await loadStatsReview(session)); return; }
      ctx.toggleFold(key, true);
    });
  });
  startWeekTimer(root);   // K2: the Week line counts down live (one timer; ends when Home is left)
  if (enteringNow) {        // K2: the brand bar (DhaShu mark + chip) rises in with the rest, this once
    const bar = root.ownerDocument?.querySelector?.('.brandbar');
    if (bar && !bar.classList.contains('hk-enter')) {
      bar.classList.add('hk-enter', 'hk-d0');
      setTimeout(() => bar.classList.remove('hk-enter', 'hk-d0'), ENTER_MS);
    }
  }
  if (revealPart && !ctx.busy) {   // the settled render (run() paints once while busy, then again)
    revealPart = false;
    const part = root.querySelector('#home-part');
    const still = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
    globalThis.requestAnimationFrame?.(() => part?.scrollIntoView?.({behavior: still ? 'auto' : 'smooth', block: 'start'}));
  }

  // One-time background prompt (DHASHU_ETHNICITY_PROMPT): Review opens the Stats
  // editor where Background & health lives; "Not now" dismisses it for good.
  root.querySelector('#background-prompt-review')?.addEventListener('click', () => run(async () => {
    selectedRing = 'stats';
    ctx.setDashboardStats({...await loadStatsReview(session), _reviewBackground:true});
  }));
  root.querySelector('#setup-later-open')?.addEventListener('click', () => ctx.openDatePrefs?.());
  root.querySelector('#setup-later-hide')?.addEventListener('click', () => run(async () => {
    try { localStorage.setItem(LATER_KEY, String(Date.now() + 7 * 24 * 60 * 60 * 1000)); } catch { /* storage blocked: shows again next time */ }
  }));
  root.querySelector('#background-prompt-dismiss')?.addEventListener('click', () => run(async () => {
    await session.post('/api/v1/profile/background-prompt/dismiss', {});
    ctx.journey.background_prompt = false;
  }));
  root.querySelector('[data-open-editor]')?.addEventListener('click', () => run(async () => {
    const key = selectedRing;
    revealPart = key!=='chemistry';
    if (key === 'stats') { ctx.setDashboardStats(await loadStatsReview(session)); return; }
    ctx.toggleFold(key, true);
  }));
  root.querySelector('#p-close-editor')?.addEventListener('click', async () => {
    if (!(await leaveGuard.confirmLeave())) return;
    run(async () => {
      leaveGuard.disarm();
      if (selectedRing === 'stats') { ctx.setDashboardStats(null); return; }
      if (selectedRing==='vision' && folds.vision.data) {
        const {_signupVision,_signupDirty,_saved,_error,...saved}=folds.vision.data;
        folds.vision.data=saved;
      }
      ctx.toggleFold(selectedRing, false);
    });
  });

  const editorBody = root.querySelector(`[data-editor-body="${selectedRing}"]`);
  if (editorBody && datingPair(ctx.journey) && ['stats','vision'].includes(selectedRing)) {
    editorBody.querySelector('#profile-boundary')?.addEventListener('submit', e=>{
      e.preventDefault();
      const boundary = new FormData(e.target).get('boundary');
      run(async ()=>{
        await session.patch('/api/v1/profile/stats',{fields:{},boundary});
        ctx.setDashboardStats({...await loadStatsReview(session),_boundarySaved:true});
        await ctx.refreshJourney?.();
      });
    });
    return;
  }
  if (editorBody) {
    if (selectedRing === 'stats' && dashboardStats) bindStatsEditor(editorBody, ctx);
    else if (folds[selectedRing]?.data) ctx.screens[selectedRing].bind?.(editorBody, { ...ctx, homeReview:selectedRing==='vision', data: folds[selectedRing].data, patch: (next) => { folds[selectedRing].data = next; } });
  }
}

function bindStatsEditor(root, ctx) {
  const { session, run, dashboardStats } = ctx;
  const { changedFields, fieldErrorsFromServer, fieldsEqual, withSubmittedValues, bindStatsForm } = ctx.statsFields;
  bindStatsForm?.(root.querySelector('#dashboard-stats-form'));   // bug-reach / bug-children: same rules as REACH
  root.querySelector('#dashboard-stats-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    const form = new FormData(e.target);
    const health = {categories:form.getAll('categories'),note:String(form.get('note')||'').trim(),share_health:form.has('share_health')};
    const previous=personalData?.health||{};
    const healthChanged=form.has('note') && (health.share_health!==!!previous.consent ||
      health.note!==(previous.note||'') || !fieldsEqual(health.categories,previous.categories||[]));
    run(async () => {
      const current = {...ctx.getDashboardStats(),_health:healthChanged?{...health,consent:health.share_health}:null};
      const { fields, errors, entered } = changedFields(e.target, current);
      if (errors) { ctx.setDashboardStats({ ...withSubmittedValues(current, entered), _saved: false, _error: null, _fieldErrors: errors }); return; }
      const boundary = form.get('boundary');
      const boundaryChanged = boundary !== null && boundary !== current.boundary;
      if (boundaryChanged) current._draftBoundary = boundary;
      if (!boundaryChanged && !healthChanged && !Object.keys(fields).length) { ctx.setDashboardStats({ ...current, _saved: false, _error: 'Nothing changed yet — edit a field, then save.', _fieldErrors: null }); return; }
      console.info('[home] PATCH /api/v1/profile/stats request', { fields: Object.keys(fields) });  // sec-logs: names only
      try { await session.patch('/api/v1/profile/stats', { fields, ...(healthChanged?{health}:{}), ...(boundaryChanged?{boundary}:{}) }); }
      catch (err) {
        console.error('[home] PATCH failed', err?.message);
        const parsed = fieldErrorsFromServer(err.message, current);
        ctx.setDashboardStats({ ...withSubmittedValues(current, entered), _saved: false, _fieldErrors: parsed.byField, _error: parsed.general || (parsed.byField ? null : 'Could not save — try again.') });
        return;
      }
      let confirmed;
      try {
        confirmed = await loadStatsReview(session);
        if (boundaryChanged && confirmed.boundary !== boundary) throw Error('Could not confirm your greeting.');
        const saved = personalData?.health;
        if (healthChanged && (!saved || !!saved.consent!==health.share_health ||
          !fieldsEqual(saved.categories,health.categories) || (saved.note||'')!==health.note)) {
          throw Error('Could not confirm the health choices.');
        }
      }
      catch (err) {
        console.error('[home] confirmation GET failed', err?.message);
        ctx.setDashboardStats({ ...withSubmittedValues(current, fields), _saved: false, _error: 'Saved, but could not confirm — reload to check.' });
        return;
      }
      const byKey = Object.fromEntries((confirmed.rows || []).map((r) => [r.key, r.value]));
      const mismatched = Object.keys(fields).filter((k) => !fieldsEqual(byKey[k], fields[k]));
      if (mismatched.length) {
        console.error('[home] MISMATCH: server read-back does not match what was submitted', { mismatched });  // field names only
        ctx.setDashboardStats({ ...withSubmittedValues(confirmed, fields), _saved: false, _error: "That didn't actually save — the server's own copy doesn't match. Try again, or reload to see what's really there." });
        return;
      }
      ctx.setDashboardStats({ ...confirmed, _saved: true, _error: null, _fieldErrors: null });
      await ctx.refreshProfile();
    });
  });
}
