import {safetyActions} from '../memberSafety.js';
import {pageExplainer} from '../explainers.js';   // dec3 item 1a
import {videoPlayer, bindVideoPlayers} from '../ui/videoPlayer.js';
import {hydrateIcons} from '../icons.js';
import {dateTime, formatWeek, weekMoment} from '../dates.js';  // bgv-results: one date format everywhere (en-IN, IST)
import { avatarMarkup } from '../ui/avatar.js';
import { heightLabel } from '../heightUnits.js';
import { optionLabel } from '../choiceLabels.js';   // next-fixes item 8: diet Everything reads Non-vegetarian
import {render as matchChecks} from '../matchChecks.js';
import { pairContext } from './pairContext.js';
import * as payCard from '../ui/payCard.js';
// Week & Match (§2.2) and Lock-in (§2.3) — presentation redesigned per
// design_handoff_app_ui_pulse/README.md ("Pulse", option 1a): a day strip
// plus one day's events at a time, instead of the full 7×4 grid. The DATA
// is exactly the same server read model (GET /api/v1/week's own `schedule.
// grid`/`matches`/`mode`) — this file only reshapes how it's drawn.
//
// §2.2's atomicity rule: GET is read-only, and render() never changes state.
// round4-fixes-spec.md §8: POST /week/prepare is internal setup (it freezes
// this week's match set; no input, idempotent), not a decision for the
// person — so there is no button for it. ensurePrepared() below runs it once
// when the screen is LOADED (and after the demo clock steps), never from
// render(), and only when the server's own `prepare_request` says it is
// both needed and allowed.
//
// Lock-in has no partner-picking endpoint by design (§2.3) — this screen
// only ever expresses interest/pass on a slot the server already revealed.

import { CALENDAR_VIDEO } from '../config.js';
import { confirmAction } from '../ui/confirmSheet.js';

// Called by main.js right after GET /api/v1/week on a screen load. The
// server only sends `prepare_request` when the week is unprepared, the user
// is a verified Dating user who is not locked in, and the week has started —
// so no client-side rule decides eligibility. 409 means someone else got
// there first (or the state moved: locked in, week not open) — "already
// handled", never a retry: the fresh GET is the answer.
export async function ensurePrepared(session, data) {
  const req = data?.prepare_request;
  if (!req) return data;
  console.info('[week] preparing this week (automatic, once per load)');
  try {
    return await session.post(req.path, req.body ?? {});
  } catch (err) {
    if (err?.status === 409) return session.get('/api/v1/week');
    throw err;
  }
}

export function render(ctx) {
  const { data, safe } = ctx;
  if (!data) return weekSkeleton();
  if (data.mode === 'discovery') return discoveryView(ctx);
  if (data.mode === 'post_dating') return postDating(ctx);
  if (data.mode === 'locked_in') return lockedIn(ctx);
  return dating(ctx);
}

function dateArea(area, safe) {
  return area?.name ? `<p class="hint">First date in <strong>${safe(area.name)}</strong> if you both say yes.</p>` : '';
}

// Compatibility with earlier servers that still require an area agreement.
function meetingArea(area,safe) {
 if(!area)return '';
 const label=id=>area.options.find(p=>p.id===id)?.name;
 return `<div class="travel-agreement"><h3>Where could you meet?</h3>
 <p>Check your travel time before choosing. You’ll pair only when you both agree on the same area.</p>
 ${label(area.mine)?`<p>You agreed to <strong>${safe(label(area.mine))}</strong>. Waiting for agreement.</p>`:''}
 ${label(area.proposed)?`<p>Your match suggested <strong>${safe(label(area.proposed))}</strong>.</p>`:''}
 ${area.options.length?`<label>Meeting area<select data-meeting-area required><option value="">Choose an area</option>${area.options.map(p=>`<option value="${safe(p.id)}" ${p.id===area.proposed?'selected':''}>${safe(p.name)}</option>`).join('')}</select></label>`:'<p>No booking areas are available. Try again later.</p>'}
 </div>`;
}
function discoveryView({data,safe}) {
 const profile=p=>`<p><strong>${safe(p.age)} years · ${safe(p.city)}</strong> <span class="badge">${safe(p.verification)}</span></p><p>${(p.pillars||[]).map(safe).join(' · ')}</p>`;
 const pages=(kind,page,more)=>page>1||more?`<p class="hint">Page ${safe(page)}</p><div class="action-row">${page>1?`<button data-discovery-page="${kind}" data-page="${safe(page-1)}">Previous</button>`:''}${more?`<button data-discovery-page="${kind}" data-page="${safe(page+1)}">Next</button>`:''}</div>`:'';
 return `<section class="card"><h1>Discover together</h1><p>${safe(data.message)}</p><p class="hint">Up to ${data.quota} profiles per day. Resets at midnight IST. Wednesday onward, new pairings plan for the following weekend. A view or interest does not reserve anyone.</p></section>
 ${data.proposals.map(p=>`<section class="card"><h2>A mutual connection</h2>${profile(p.profile)}<p>Both of you expressed interest. Confirm to enter an exclusive date cycle. You will choose date preferences and a shared time next.</p><p>Respond by ${safe(dateTime(p.expires_at))}.</p>${dateArea(p.date_area,safe)}${meetingArea(p.meeting_area,safe)}<button data-proposal="${safe(p.id)}" ${p.meeting_area?!p.meeting_area.options.length?'disabled':'':p.confirmed?'disabled':''}>${p.meeting_area?'Agree to this area':p.confirmed?'Waiting for confirmation':'Confirm pairing'}</button><button data-discovery-id="${safe(p.profile.id)}" data-discovery-action="pass">Decline</button></section>`).join('')}
 ${pages('proposals',data.proposals_page||1,data.proposals_has_more)}
 ${data.profiles.map(p=>`<section class="card">${profile(p)}${dateArea(p.date_area,safe)}${safetyActions('discovery',p.id,safe)}<button data-discovery-id="${safe(p.id)}" data-discovery-action="interest" ${!data.date_ready||!(p.matchable??p.verification==='Verified')||p.action==='interest'?'disabled':''}>${p.action==='interest'?'Interest saved privately':'Interested'}</button><button data-discovery-id="${safe(p.id)}" data-discovery-action="pass">Pass for now</button></section>`).join('')}
 ${!data.profiles.length&&!data.proposals.length?`<section class="card"><p>${safe(data.empty_message)}</p><button data-week-nav="reach">Review REACH filters</button></section>`:''}
 ${data.passed?.length||data.passed_page>1?`<details class="card"><summary>Reconsider profiles I passed</summary><p>This only resets your own pre-date pass. Blocks and previous dates stay excluded.</p>${data.passed.map((id,i)=>`<button data-discovery-id="${safe(id)}" data-discovery-action="reset">Reconsider passed profile ${((data.passed_page||1)-1)*20+i+1}</button>`).join('')}${pages('passed',data.passed_page||1,data.passed_has_more)}</details>`:''}`;
}

function postDating(ctx) {
  return `<section class="intro"><span class="p-eyebrow">WEEK</span></section>
    ${weekHeader(ctx)}
    ${pairContext(ctx)}
    <section class="p-card wk-calm"><i class="icon-slot wk-calm-icon" data-icon="together" aria-hidden="true"></i><p>REACH and the weekly matches have sunset for you — Guru and Journey are where things continue from here.</p></section>`;
}

function lockedIn(ctx) {
  const { data, safe } = ctx;
  const li = data.lock_in;
  return `${weekHeader(ctx)}
    ${pairContext(ctx)}
    <section class="p-card wk-stats">
      ${li?.date_area ? `<div class="stat-row"><span>First date area</span><strong>${safe(li.date_area)}</strong></div>` : ''}
      <div class="stat-row"><span>Status</span><strong>${safe(li?.status)}</strong></div>
      <div class="stat-row"><span>Since</span><strong>${safe(formatWeek(li?.week, {current: data.clock?.week}) || '—')}</strong></div>
      <div class="stat-row"><span>Dates completed</span><strong>${safe(li?.dates_completed ?? 0)}</strong></div>
    </section>
    <section class="p-card wk-calm"><i class="icon-slot wk-calm-icon" data-icon="lock" aria-hidden="true"></i><p>No one else can be matched to you while you're locked in — REACH is closed for now.</p></section>`;
}

// ── item 17 (owner, 2 Dec): header stage pill + live countdown ────────────────────
// The server's own `phase` (clock.phase) names the stage; the countdown counts to the
// next §1 checkpoint (clock.py MATCH_*/CALENDAR_*/DATES_LIVE/FEEDBACK_OPENS). Pure
// functions: render() reads them, bind() only refreshes the countdown TEXT in place.
export const STAGES = {
  before_week_start: 'Matches arrive Monday', match_1_open: 'Matches revealing', match_2_open: 'Matches revealing',
  // next-fixes item 9: calendar_open is 'Pick your times' only for a locked-in pair (stageLabel below); any
  // other member in that phase has nothing to pick and is waiting for next week's matches.
  match_3_open: 'Matches revealing', calendar_open: 'Waiting for next week', calendar_closed: 'Date is being set',
  dates_live: 'Date weekend', feedback_open: 'Reflect',
};
export function stageLabel(data) {
  if (!data) return '';
  if (data.mode === 'post_dating') return 'Together';
  if (data.date_plan && ['calendar_open', 'calendar_closed', 'dates_live'].includes(data.phase)) return data.date_plan.status==='confirmed' ? 'Date is set' : 'Planning your date';
  if (data.waiting && data.mode === 'dating' && data.phase !== 'before_week_start') return 'Waiting for next week';   // next-fixes item 9
  if (data.mode === 'locked_in' && !data.date_plan && data.phase==='calendar_open') return 'Pick your times';
  if (data.mode==='locked_in' && ['before_week_start','match_1_open','match_2_open','match_3_open'].includes(data.phase)) return 'Matched';
  return STAGES[data.phase] || 'This week';
}
const CHECKPOINTS = [['Mon', 12, 'Match 1'], ['Tue', 12, 'Match 2'], ['Wed', 12, 'Match 3'], ['Wed', 18, 'Calendar opens'],
  ['Thu', 12, 'Calendar closes'], ['Thu', 18, 'Dates begin'], ['Sun', 21, 'Reflection opens']];
const SIMULATED = new Set(['simulation', 'accelerated', 'rehearsal', 'async_rehearsal']);
// Minutes since Monday 00:00 of the member's week: the real IST clock (ticks every
// minute), or the server's simulated clock (whole hours; it only moves when stepped).
export function weekMinute(clock, nowMs = Date.now()) {
  if (!clock || DAY_ORDER.indexOf(clock.day) < 0) return null;
  if (clock.held || SIMULATED.has(clock.mode)) return DAY_ORDER.indexOf(clock.day) * 1440 + (clock.hour || 0) * 60;
  const ist = new Date(nowMs + 330 * 60000);
  return ((ist.getUTCDay() + 6) % 7) * 1440 + ist.getUTCHours() * 60 + ist.getUTCMinutes();
}
export function countdownText(clock, nowMs = Date.now(), paired = false, matches = null) {
  const now = weekMinute(clock, nowMs);
  if (now == null) return '';
  const points = paired ? CHECKPOINTS.slice(3) : CHECKPOINTS.filter((_, i) =>
    i >= 3 || !matches || matches.some(m => m.slot === i + 1));
  let target = points.map(([d, h, label]) => ({at: DAY_ORDER.indexOf(d) * 1440 + h * 60, label})).find((c) => c.at > now);
  if (!target && paired) return '';
  if (!target) target = {at: 7 * 1440 + 12 * 60, label: 'Next Match 1'};          // Monday noon, next week
  return `${target.label} in ${spanText(target.at - now)}`;
}
// next-fixes item 9: a member with no match this week counts down to the next Match 1 (Monday 12:00).
const spanText = (left) => { const days = Math.floor(left / 1440), hours = Math.floor((left % 1440) / 60), mins = left % 60;
  return days ? `${days} d${hours ? ` ${hours} h` : ''}` : hours ? `${hours} h${mins ? ` ${mins} m` : ''}` : `${Math.max(mins, 1)} m`; };
export function waitingCountdown(clock, nowMs = Date.now()) {
  const now = weekMinute(clock, nowMs);
  if (now == null) return '';
  const target = now < 12 * 60 ? 12 * 60 : 7 * 1440 + 12 * 60;
  return `${spanText(target - now)} to go`;   // the arrival line beside it already says "Your matches arrive …"
}
export const countdownFor = (data, nowMs = Date.now()) => (data?.waiting ? waitingCountdown(data.clock, nowMs) : countdownText(data?.clock, nowMs, data?.mode === 'locked_in', data?.prepared ? data.matches : null));
// The exact next arrival from the server (week/day/hour), in IST words: "Mon 7 Dec, 12:00".
export const arrivalText = (waiting) => (waiting?.next ? weekMoment(waiting.next.week, waiting.next.day, waiting.next.hour) : '');
// next-fixes item 9 (c): plain words for the moments members misread, each with a one-line description.
// The web grid keeps its short cell labels (week_map.MOMENTS); only the app's event list reads these.
export function plainMoment(m, day) {
  const close = (h) => `${String(h).padStart(2, '0')}:00`;
  switch (m?.key) {
    case 'rc_ends': return {label: 'Weekly matching closes', hint: "Last week's matching and Reality Check close before new matches arrive."};
    case 'match_1': return {label: 'Match 1 revealed', hint: 'Your first match of the week. Open it to decide.'};
    case 'match_1_closes': return {label: `Decide on match 1 by ${day} ${close(m.hour + 1)}`, hint: 'After this, Match 1 closes.', time: close(m.hour + 1)};
    case 'slots': return {label: 'Choose your date times', hint: 'The calendar opens. Offer the weekend times that suit you.'};
    case 'calendar_closes': return {label: 'Choose a time and area', hint: 'Confirm a shared time or accept an offer from your match. Both of you sign the plan.'};
    default: return null;
  }
}
// next-fixes item 9 (e): what the day-strip icons mean, drawn with the same icons (DAY_ICON below).
export function dayLegend() {
  const items = [['heart', 'Matches'], ['calendar', 'Calendar'], ['together', 'Date'], ['star', 'Debrief']];
  return `<ul class="wk-legend" aria-label="What the day icons mean">${items.map(([icon, words]) => `<li><i class="icon-slot" data-icon="${icon}" aria-hidden="true"></i> ${words}</li>`).join('')}</ul>`;
}
// Days are "past", "today" or "ahead" by the server's own is_today flag (never the device clock).
export function dayStates(grid) {
  const today = grid.days.findIndex((d) => d.is_today);
  return grid.days.map((d, i) => (today < 0 ? 'ahead' : i < today ? 'past' : i === today ? 'today' : 'ahead'));
}
const DAY_ICON = {match: 'heart', calendar: 'calendar', date: 'together', debrief: 'star'};
export function dayIcon(moments) {
  const m = (moments || []).find((x) => DAY_ICON[x.tone]);
  return m ? DAY_ICON[m.tone] : null;
}
// A revealed match plays its soft reveal once; bind() remembers it (render only reads).
const REVEAL_KEY = 'dhashu.week.revealed';
function revealedSet(store = globalThis.localStorage) {
  try { return new Set(JSON.parse(store?.getItem(REVEAL_KEY) || '[]')); } catch { return new Set(); }
}
export function shouldReveal(matchId, store) { return !!matchId && !revealedSet(store).has(matchId); }
export function markRevealed(matchId, store = globalThis.localStorage) {
  if (!matchId) return;
  const seen = revealedSet(store); if (seen.has(matchId)) return;
  seen.add(matchId);
  try { store?.setItem(REVEAL_KEY, JSON.stringify([...seen].slice(-60))); } catch { /* private mode: plays again */ }
}
const deadlineText = (closes) => { const [d, h] = String(closes || '').split(':'); return DAY_ORDER.includes(d) ? `Decide by ${d} ${String(h || '0').padStart(2, '0')}:00` : ''; };
const rangeOnly = (week, current) => String(formatWeek(week, {current}) || '').replace(/^(This|Next|Last) week · /, '');

export function weekSkeleton() {
  return `<div class="wk-skeleton" data-skeleton aria-busy="true"><span class="visually-hidden" role="status">Loading your week…</span>
    <div class="wk-head"><span class="sk wk-sk-title"></span><span class="sk wk-sk-pill"></span></div>
    <div class="p-day-strip">${'<span class="p-day-btn sk wk-sk-day"></span>'.repeat(7)}</div>
    <div class="p-event-list">${'<span class="sk wk-sk-card"></span>'.repeat(3)}</div></div>`;
}

export function confirmDateAvailable(ctx) {
  const day = ctx.data?.clock?.day;
  return !ctx.data?.date_plan && ['Mon','Tue','Wed','Thu'].includes(day)
    && !(ctx.journey?.async_rehearsal?.intro_step < 4)
    && !!ctx.journey?.surfaces?.find(s => s.key === 'calendar' && s.eligible && s.request);
}

function dating(ctx) {
  const { data } = ctx;
  if (!data.prepared) {
    return `<section class="intro"><span class="p-eyebrow">${ctx.safe(formatWeek(data.clock?.week, {current: data.clock?.week}))}</span></section>
      ${weekHeader(ctx)}
      <section class="p-card wk-calm wk-waiting"><i class="icon-slot wk-calm-icon" data-icon="calendar" aria-hidden="true"></i><p>Your matches for this week appear here as the week opens.</p><p class="hint">${ctx.safe(countdownText(data.clock))}</p></section>`;
  }
  const noMatch = data.prepared && !(data.matches || []).length;
  return weekHeader(ctx) + (noMatch ? `<section class="p-card wk-calm wk-empty"><i class="icon-slot wk-calm-icon" data-icon="reach" aria-hidden="true"></i><h2>No match this week</h2>${emptyBody(ctx)}</section>` : '');
}

// next-fixes item 9 (b): the server's own reason (week_waiting.py); the REACH button only when filters are the reason.
function emptyBody(ctx) {
  const {data, safe} = ctx, w = data.waiting, when = arrivalText(w);
  if (!w) return `<p>${safe(data.empty_message || 'Nobody fit both your REACH and theirs this week.')}</p><p class="hint">What happens next: REACH refreshes on Sunday night and new matches arrive Monday at 12:00.</p><button type="button" class="secondary" data-week-nav="reach">Review REACH filters</button>`;
  return `<p data-waiting-reason="${safe(w.code)}">${safe(w.message)}</p>${when ? `<p class="hint">What happens next: your matches arrive ${safe(when)}.</p>` : ''}${w.review_reach ? '<button type="button" class="secondary" data-week-nav="reach">Review REACH filters</button>' : ''}`;
}

// ── day math ─────────────────────────────────────────────────────────────
// A decorative calendar date under each day letter — pure client-side
// arithmetic against clock.py's own WEEK_ONE_MONDAY epoch (a fixed Monday),
// so it needs no new endpoint: week+weekday alone already determine it,
// exactly the way app.py's week_to_date() derives a real date server-side.
const DAY_ORDER = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const DAY_FULL_NAMES = { Mon: 'Monday', Tue: 'Tuesday', Wed: 'Wednesday', Thu: 'Thursday', Fri: 'Friday', Sat: 'Saturday', Sun: 'Sunday' };
const WEEK_ONE_MONDAY_UTC = Date.UTC(2026, 0, 5);
export function dateOfMonth(week, day) {
  const dayIdx = DAY_ORDER.indexOf(day);
  if (dayIdx < 0 || !Number.isFinite(week)) return null;
  return new Date(WEEK_ONE_MONDAY_UTC + ((week - 1) * 7 + dayIdx) * 86400000).getUTCDate();
}

// Every category colour dot — day-strip and event list both key off the
// same `tone` the grid already carries (week_map.MOMENTS's own `tone`),
// mapped to the spec's six named categories; `muted` (Rank) gets a plain
// neutral dot rather than inventing a seventh category.
const CATEGORY_COLOR = {
  match: '#FF5A7A', reality: '#3CC6C0', calendar: '#A58BFF',
  publish: '#3DDC97', date: '#F5B54A', debrief: '#E889B5', muted: '#8A86A3',
};

// Every moment, flattened per day (not just the ones with a `means`, unlike
// the old "What each one means" list — the day strip's dots and the event
// list both need EVERY moment), sorted by hour within the day.
export function momentsByDay(grid) {
  const byDay = Object.fromEntries(grid.days.map((d) => [d.day, []]));
  grid.rows.forEach((row) => row.days.forEach((d) => (d.moments || []).forEach((m) => byDay[d.day]?.push(m))));
  Object.values(byDay).forEach((list) => list.sort((a, b) => a.hour - b.hour));
  return byDay;
}

// week_map.MOMENTS' `tone: 'date'` entries (Breakfast/Lunch/Coffee/Dinner on
// Fri/Sat/Sun) are a FIXED, always-present template — "a confirmed slot can
// fall anywhere across the weekend" — never three real bookings. The old
// 7×4 grid showed them as small same-size chips alongside everything else,
// which read as decorative; a full-width event card gives every one of
// them the same visual weight as a real, scheduled thing, which could
// easily be misread as "three date bookings this weekend." Only the ONE
// that matches this couple's own confirmed plan (by day + hour, the only
// fields current_date_plan actually carries) is real — the rest are
// dropped rather than shown as though they were.
export function confirmedDateMoment(datePlan) {
  if (!datePlan?.datetime) return null;
  const [datePart, timePart] = datePlan.datetime.split('T');
  if (!datePart || !timePart) return null;
  const dayIdx = (new Date(datePart + 'T00:00:00Z').getUTCDay() + 6) % 7; // Mon=0
  return { day: DAY_ORDER[dayIdx], hour: parseInt(timePart.slice(0, 2), 10) };
}

// Drops every generic weekend meal-slot moment except the one (if any)
// that is this couple's own real confirmed date — marked `personal` so it
// gets the same "this one's actually yours" treatment as the debrief
// moment already has.
export function withRealDateOnly(byDay, datePlan) {
  const real = confirmedDateMoment(datePlan);
  const out = {};
  for (const [day, moments] of Object.entries(byDay)) {
    out[day] = moments
      .filter((m) => (m.key !== 'sign' || !!datePlan) && (m.tone !== 'debrief' || (!!datePlan && m.personal)) && (m.tone !== 'date' || (real && real.day === day && real.hour === m.hour)))
      .map((m) => (m.tone === 'date' ? { ...m, personal: true, means: m.means || 'Your confirmed date.' } : m));
  }
  return out;
}

const MATCH_KEY_TO_SLOT = { match_1: 1, match_2: 2, match_3: 3 };
// A moment that corresponds to an existing screen worth opening from here —
// the surface key it maps to, and the label that screen's own tab already
// uses for its CTA (calendar.js/plan.js), so nothing new is invented.
const NAV_FOR_MOMENT = {
  actual_date: {surface:'plan',label:'View date plan'},

  calendar_closes: { surface: 'plan', label: 'View plan' },
  sign: { surface: 'plan', label: 'Open plan' },
  debrief: { surface: 'debrief', label: 'Open debrief' },
  // The one surviving "date" moment (withRealDateOnly above) is this
  // couple's own confirmed date — its own plan is one tap away too.
  date_fri: { surface: 'plan', label: 'View date plan' },
  date_fri_eve: { surface: 'plan', label: 'View date plan' },
  date_sat_m: { surface: 'plan', label: 'View date plan' },
  date_sat_a: { surface: 'plan', label: 'View date plan' },
  date_sat_e: { surface: 'plan', label: 'View date plan' },
  date_sun_m: { surface: 'plan', label: 'View date plan' },
  date_sun_a: { surface: 'plan', label: 'View date plan' },
  date_sun_e: { surface: 'plan', label: 'View date plan' },
};

// Which event is expanded inline — module-level like reach.js's sheet key,
// since every mutation re-renders the whole app and this is purely a
// client-side selection.
let expandedKey = null;
// Which day is selected — null means "today" (grid.days[].is_today), so a
// fresh load always defaults there without this module remembering a
// specific index across an unrelated week.
let selectedDay = null;
// Every OTHER state change (the clock stepping, an event expanding) re-
// renders the whole screen, which would otherwise snap the video section
// shut under the person's finger — its open state is remembered the same
// way reach.js remembers "More filters"/the sheet.
let videoOpen = false;
// item 17: one countdown timer for the whole app (a re-render replaces it, never stacks),
// and the direction of the last day swipe (bind() plays the slide once, then forgets it).
let countdownTimer = null;
let slideDir = null;

// next-fixes item 9 (d): a waiting member's next step names the exact day and time (IST).
export function nextStepText(ctx) {
  const w = ctx.data?.waiting, when = arrivalText(w);
  if (w && when) return w.review_reach ? `Your matches arrive ${when}. Reviewing your REACH filters before then can widen who fits.` : `Your matches arrive ${when}. Nothing for you to do until then.`;
  return ctx.journey?.next_action?.body || 'Open a match and choose Interested or Pass.';
}

function weekHeader(ctx) {
  const { data, safe, journey, simulatedClockBuild, navigateTo } = ctx;
  const schedule = data.schedule;
  if (!schedule?.grid) return '';
  const { grid } = schedule;
  const byDay = withRealDateOnly(momentsByDay(grid), data.date_plan);
  const paired = data.mode === 'locked_in' || (data.lock_in?.dates_completed || 0) > 0;
  for(const day of Object.keys(byDay)) byDay[day]=byDay[day].filter(m=>m.key!=='rank' && !(paired && (m.tone==='match'||m.tone==='reality'||m.key?.startsWith('match_'))));
  const real=confirmedDateMoment(data.date_plan);
  if(real && byDay[real.day]) {
    byDay[real.day]=byDay[real.day].filter(m=>m.tone!=='date');
    byDay[real.day].push({key:'actual_date',label:data.date_plan.readiness?.label || (data.date_plan.display_status==='completed_awaiting_agreement'?'Date completed':data.date_plan.status==='confirmed'?'Your confirmed date':'Date awaiting signatures'),tone:'date',hour:real.hour,time:data.date_plan.datetime.split('T')[1].slice(0,5),personal:true,means:`${data.date_plan.datetime} — ${data.date_plan.status?.replaceAll('_',' ')||'Saved plan'}`});
    byDay[real.day].sort((a,b)=>a.hour-b.hour);
  }
  const todayIdx = grid.days.findIndex((d) => d.is_today);
  const matchBySlot = Object.fromEntries((data.matches || []).map((m) => [m.slot, m]));
  // A currently-open match's own reveal day can be a day BEHIND today's
  // (Match 1 opens Monday and stays actionable through Tuesday's midday),
  // so the day this screen opens on defaults there instead of "today" when
  // the person hasn't picked a day yet this visit — otherwise reaching an
  // actionable match would mean already knowing which day to tap first.
  const openMatchDayIdx = (() => {
    const openMatch = (data.matches || []).find((m) => m.status === 'open');
    if (!openMatch) return -1;
    const key = `match_${openMatch.slot}`;
    return grid.days.findIndex((d) => (byDay[d.day] || []).some((m) => m.key === key));
  })();
  const selectedIdx = selectedDay != null ? selectedDay : (openMatchDayIdx >= 0 ? openMatchDayIdx : (todayIdx >= 0 ? todayIdx : 0));
  const selected = grid.days[selectedIdx];
  const events = byDay[selected.day] || [];

  const simClock = journey?.simulated_clock && simulatedClockBuild && !journey?.accelerated_test?.enabled && !journey?.async_rehearsal?.enabled ? `<div class="demo-bar">
      <span class="demo-tag">SIMULATION</span>
      <span class="demo-clock">${safe(data.clock?.day)} ${String(data.clock?.hour ?? 0).padStart(2, '0')}:${String(journey?.clock?.minute ?? 0).padStart(2, '0')} IST · ${safe(formatWeek(data.clock?.week,{current:data.clock?.week}))}</span>
      <div class="demo-steps">
        <button class="demo-step" type="button" data-advance="1">+1 hour</button>
        <button class="demo-step" type="button" data-advance="24">+1 day</button>
        <button class="demo-step" type="button" data-advance="168">+1 week</button>
      </div>
    </div>` : '';
  const rehearsalCopy = journey?.async_rehearsal?.enabled
    ? '<p class="hint wk-rehearsal">Test clock: 3-minute steps until Wednesday 18:00, then partner actions. Revealed matches stay open.</p>' : '';
  const states = dayStates(grid);
  const stage = data.mode==='locked_in' && journey?.next_action?.date_context?.phase==='debrief' ? 'Date Debrief' : stageLabel(data);

  const action = journey?.next_action;
  const planning = confirmDateAvailable(ctx) && !['debrief','post_debrief','next_step_agreement'].includes(action?.date_context?.phase);
  const prefs = action?.destination?.key==='align';
  const showTimes = data.clock?.day==='Thu' || data.clock?.day==='Wed' && data.clock.hour>=18;
  const planningLabel = prefs || action?.destination?.key==='calendar' ? action.cta : null;
  const dest = action?.destination;
  const secondaryAction = dest?.eligible && dest.request && !['week','plan','align','calendar'].includes(dest.key);
  const payment = planning && data.lock_in?.id && data.date_payment;
  const next = payment && !['paid','already_paid','not_required'].includes(payment.state)
    ? payCard.render(payment, safe, {id:'week-date-pay', title:'Date payment', busy:ctx.busy})
      + '<button id="to-calendar" class="secondary" data-target="calendar" type="button">Review date preferences</button>'
    : data.mode==='locked_in' ? `<section class="card guidance">
    <h2>${safe(action?.headline || 'Next step')}</h2>
    <p>${safe(action?.body || 'Plan your weekend together.')}</p>
    ${planning ? `<button id="to-calendar" data-target="${prefs?'align':'calendar'}" class="primary" type="button">${safe(planningLabel || (showTimes ? 'Choose times' : 'Review preferences'))}</button>` : secondaryAction ? `<button class="primary" data-week-nav="${safe(action.destination.key)}">${safe(action.cta||'Continue')}</button>` : ''}
    </section>` : `<section class="card"><h2>Next step</h2><p>${safe(nextStepText(ctx))}</p>${data.fixed_test_pair?'<p><strong>Test mode:</strong> you have an assigned partner.</p>':''}</section>`;
  return `
    <div class="p-week-header wk-head">
      <span class="p-week-title">This week</span>
      <span class="wk-range">${safe(rangeOnly(data.clock?.week, data.clock?.week))}</span>
      <span class="p-now-pill">NOW · ${safe(String(data.clock?.day || '').toUpperCase())} ${String(data.clock?.hour ?? 0).padStart(2, '0')}:${String(journey?.clock?.minute ?? 0).padStart(2, '0')} IST</span>
    </div>
    <div class="wk-stage-row">
      <span class="wk-stage" role="status" aria-live="polite">${safe(stage)}</span>
      <span class="wk-countdown" data-countdown aria-hidden="false">${safe(countdownFor(data))}</span>
    </div>
    ${!paired && data.waiting && arrivalText(data.waiting) ? `<p class="wk-arrive">Your matches arrive <strong>${safe(arrivalText(data.waiting))}</strong></p>` : ''}
    <div class="wk-progress" aria-hidden="true"><span class="wk-progress-fill wk-p-${Math.max(0, states.indexOf('today') + 1)}"></span></div>

    <div class="p-day-strip">${grid.days.map((d, i) => {
      const dateNum = dateOfMonth(data.clock?.week, d.day);
      const dots = (byDay[d.day] || []).slice(0, 4);
      const icon = dayIcon(byDay[d.day]);
      return `<button type="button" class="p-day-btn ${i === selectedIdx ? 'is-selected' : (d.is_today ? 'is-today' : '')} day-${states[i]}" data-day="${i}" aria-label="${safe(DAY_FULL_NAMES[d.day] || d.day)}${d.is_today ? ', today' : ''}${dots.length ? `, ${dots.length} event${dots.length === 1 ? '' : 's'}` : ''}" ${i === selectedIdx ? 'aria-current="date"' : ''}>
        <span class="p-day-letter">${safe(d.day[0])}</span>
        <span class="p-day-date">${dateNum != null ? safe(dateNum) : safe(d.day)}</span>
        ${icon ? `<i class="icon-slot p-day-icon" data-icon="${icon}" aria-hidden="true"></i>` : ''}
        <span class="p-day-dots">${dots.map((m) => `<span class="p-day-dot tone-${safe(CATEGORY_COLOR[m.tone] ? m.tone : 'muted')}"></span>`).join('')}</span>
      </button>`;
    }).join('')}</div>
    ${dayLegend()}
    ${next}${simClock}${rehearsalCopy}

    <div class="p-day-label-row">
      <span class="p-day-label">${safe(DAY_FULL_NAMES[selected.day] || selected.day)}${selected.is_today ? ' · today' : ''}</span>
      ${!selected.is_today ? '<button type="button" class="p-text-link" id="p-today-jump">Today</button>' : ''}
    </div>
    ${dateHero(ctx)}
    <div class="p-event-list" data-swipe-days>${events.length ? events.map((m) => eventCard(m, selected.day, matchBySlot, ctx)).join('') : '<p class="hint wk-day-empty"><i class="icon-slot" data-icon="calendar" aria-hidden="true"></i> Nothing scheduled this day.</p>'}</div>

    ${pageExplainer('week', safe)}
    <details class="tw-video" ${videoOpen ? 'open' : ''}><summary>How the week works (short video)</summary>
      <div class="tw-video-body" data-video-body>${videoOpen ? videoPlayerHtml(CALENDAR_VIDEO, safe) : ''}</div></details>`;
}

// The date-set hero: the confirmed (or awaiting-signatures) date, from the week read model's
// own compact date_plan. Paying, signing, directions and the calendar file live on the
// date-plan screen (plan.js), so every action here opens it — no second copy of those flows.
function dateHero(ctx) {
  const {data, safe} = ctx;
  const plan = data.date_plan;
  if (!plan?.datetime) return '';
  const when = dateTime(plan.datetime.length <= 16 ? plan.datetime + ':00+05:30' : plan.datetime);
  const signed = plan.status === 'confirmed';
  const action = ctx.journey?.next_action;
  const debrief = ['debrief','next_step_agreement','post_debrief'].includes(action?.date_context?.phase);
  const label = debrief ? 'Date completed' : signed ? 'Signed by both of you' :
    ctx.journey?.current_date_plan?.venue_step ? 'Venue pending' :
    plan.readiness?.label || 'Date proposed';
  const planOk = ctx.journey?.surfaces?.find((s) => s.key === 'plan')?.eligible;
  return `<section class="p-card wk-hero" aria-labelledby="wk-hero-title"><span class="wk-hero-eyebrow">YOUR DATE</span>
    <h2 id="wk-hero-title">${safe(when || 'This weekend')}</h2><p>${safe(label)}</p>
    ${planOk ? `<div class="wk-hero-actions"><button type="button" class="primary" data-week-nav="plan">${action?.destination?.key==='plan' ? safe(action.cta || 'Open date plan') : 'Open date plan'} <i class="icon-slot" data-icon="forward" aria-hidden="true"></i></button>${signed&&!debrief?'<button type="button" class="secondary" data-week-nav="plan">Directions and calendar</button>':''}</div>` : ''}</section>`;
}

function eventCard(m, day, matchBySlot, ctx) {
  const { safe } = ctx;
  const key = `${day}:${m.key || m.label}`;
  const open = expandedKey === key;
  const slot = MATCH_KEY_TO_SLOT[m.key];
  const match = slot ? matchBySlot[slot] : null;
  const navHere = m.key === 'calendar_closes' && !ctx.data.date_plan
    ? null : NAV_FOR_MOMENT[m.key];
  const navEligible = navHere && ctx.journey?.surfaces?.find((s) => s.key === navHere.surface)?.eligible
    && (navHere.surface !== 'calendar' || confirmDateAvailable(ctx));
  const hasDetail = !!(m.means || (match && match.status !== 'not_yet_revealed') || navEligible);

  const plain = plainMoment(m, day);
  const row = `<div class="p-event-row">
      <span class="p-event-dot tone-${safe(CATEGORY_COLOR[m.tone] ? m.tone : 'muted')}"></span>
      <span class="p-event-text"><span class="p-event-title">${safe(plain?.label || m.full_label || m.label)}</span>${plain?.hint ? `<span class="p-event-hint">${safe(plain.hint)}</span>` : ''}</span>
      ${ctx.data.activity_status?.[m.key] ? `<span class="activity-complete"><i class="icon-slot" data-icon="check" aria-hidden="true"></i> ${safe(ctx.data.activity_status[m.key])}</span>` : ''}
      <span class="p-event-time">${safe(plain?.time || m.time || String(m.hour).padStart(2, '0')+':00')}</span>
    </div>`;
  const detail = open ? `<div class="p-event-detail">
      ${m.means ? `<p class="hint wk-means">${safe(m.means)}</p>` : ''}
      ${match && match.status !== 'not_yet_revealed' ? matchSlot(match, safe, ctx.journey?.async_rehearsal?.enabled, ctx.folds?.chemistry?.data?.activities) : ''}
      ${navEligible ? `<button type="button" class="p-outline-cta" data-week-nav="${safe(navHere.surface)}">${safe(navHere.label)} <i class="icon-slot" data-icon="forward" aria-hidden="true"></i></button>` : ''}
    </div>` : '';

  return hasDetail
    ? `<div class="p-event-card" data-tone="${safe(m.tone)}"><button type="button" class="p-event-toggle" data-event="${safe(key)}" aria-expanded="${open}">${row}</button>${detail}</div>`
    : `<div class="p-event-card is-static" data-tone="${safe(m.tone)}">${row}</div>`;
}

function matchSlot(m, safe, rehearsal = false, myActivities = {}) {
  if (m.status === 'acted') return `<p class="wk-decided">${m.candidate ? safe(m.candidate.display_name) + ' — ' : ''}<i class="icon-slot" data-icon="check" aria-hidden="true"></i> Your decision: ${safe(m.action==='interest'?'Interested':'Pass')}. ${m.action==='interest'?"Waiting for their response. If you both say Interested before the window closes, you’ll match and can plan your date.":'This match will not come back. Next: review another revealed match when available.'}</p>${m.candidate?safetyActions('match',m.id,safe):''}`;
  if (m.status === 'no_response') return '<p class="hint wk-closed">Window closed with no response.</p>';
  if (m.status === 'closed') return '<p class="hint wk-closed">This window has closed.</p>';
  const c = m.candidate;
  return `<div class="candidate-card wk-reveal${shouldReveal(m.id) ? ' is-new' : ''}" data-match="${safe(m.id)}" data-reveal-id="${safe(m.id)}">
    <div class="wk-card-top"><span class="muted">${rehearsal ? 'Stays open during this test journey' : `Window closes ${safe(m.window_closes_at)}`}</span>${!rehearsal && deadlineText(m.window_closes_at) ? `<span class="wk-deadline"><i class="icon-slot" data-icon="calendar" aria-hidden="true"></i> ${safe(deadlineText(m.window_closes_at))}</span>` : ''}</div>
    ${c ? `<div class="candidate-name">${safe(c.display_name)}</div><div class="muted">${safe(c.city)}</div>
    ${c.photo ? `<img class="profile-portrait" src="${safe(c.photo)}" alt="Profile portrait">${c.avatar?'<p class="hint">AI avatar · Verification pending</p>':''}` : avatarMarkup({name: c.display_name, size: 'lg', alt: 'Profile picture'}, safe)}
    ${matchChecks(c.verification_summary,safe)}
    ${c.employment_category?`<p>Employment category: ${safe(c.employment_category)} <small>Self-declared</small></p>`:''}
    <div class="match-panels">
    <details><summary>Vision</summary>${c.avatar&&c.photo?`${m.viewer_avatar?.photo?`<img class="avatar-mini" src="${safe(m.viewer_avatar.photo)}" alt="Your avatar">`: ''}<img class="avatar-mini" src="${safe(c.photo)}" alt="Match avatar"><p class="hint">AI avatar · Verification pending</p>`:''}<p>${safe(c.vision_template||'Individual Vision')}</p>
    <div class="chips">${(c.visions || []).map(v=>`<span>${safe(v.key)} · ${safe(Array.isArray(v.stance)?v.stance.join(', '):v.stance||'')}</span>`).join('')}</div>
    <p>Future children: ${safe(({want:'Want children',no:'Do not want additional children',open:'Open to children',undecided:'Undecided'})[c.kids_intent]||'Undecided')}</p></details>
    <details><summary>Stats</summary>${c.avatar&&c.photo?`${m.viewer_avatar?.photo?`<img class="avatar-mini" src="${safe(m.viewer_avatar.photo)}" alt="Your avatar">`: ''}<img class="avatar-mini" src="${safe(c.photo)}" alt="Match avatar"><p class="hint">AI avatar · Verification pending</p>`:''}<div class="stat-grid">${Object.entries(c.stats || {}).filter(([k,v])=>v!=null && !['health_shared','health_openness'].includes(k)).map(([k,v])=>`<div>${k==='height_cm'?'Height':safe(k.replaceAll('_',' '))}: ${safe(k==='height_cm'?heightLabel(v):optionLabel(k,v))} <small>${c.verified_fields?.includes(k)?'<i class="icon-slot" data-icon="check" aria-hidden="true"></i> Verified':'Self-declared'}</small></div>`).join('')}</div>
    <p>Ethnicity: ${safe((c.ethnicity||[]).join(', ')||'Not shared')} · self-declared</p>
    </details><details><summary>Bio</summary>${c.health?.consent ? `<h3>Shared health &amp; accessibility</h3><p>${safe((c.health.categories||[]).map(k=>c.health_labels?.[k]||k).join(', '))}</p><p>${safe(c.health.note||'')}</p><p class="hint">Self-declared; not medically verified.</p>` : '<p class="hint">Health/accessibility not shared. This does not indicate absence of a condition.</p>'}</details>
    <details><summary>Chemistry</summary>${c.avatar&&c.photo?`${m.viewer_avatar?.photo?`<img class="avatar-mini" src="${safe(m.viewer_avatar.photo)}" alt="Your avatar">`: ''}<img class="avatar-mini" src="${safe(c.photo)}" alt="Match avatar"><p class="hint">AI avatar · Verification pending</p>`:''}<p>Shared interests: ${safe(Object.entries(c.activities||{}).filter(([k,v])=>['good','improve'].includes(v)&&['good','improve'].includes(myActivities[k])).map(([k])=>k).join(', ')||'None recorded yet')}</p>${Object.entries(c.activities||{}).filter(([,v])=>v!=='no').map(([k,v])=>`<p>${safe(k)} · ${safe(({good:'Enjoys / skilled',improve:'Developing',maybe:'Open to trying'})[v]||v)}</p>`).join('')||'<p>Interests not shared yet.</p>'}
    ${c.partner_any?.length?`<p class="hint">Your answer doesn’t matter to this match for: ${safe(c.partner_any.join(', '))}.</p>`:''}<details><summary>Not for me</summary>${Object.entries(c.activities||{}).filter(([,v])=>v==='no').map(([k])=>`<p>${safe(k)}</p>`).join('')||'<p>None shared.</p>'}</details></details></div>` : ''}
    ${dateArea(m.date_area,safe)}${meetingArea(m.meeting_area,safe)}
    ${m.their_interest && !m.meeting_area ? '<p class="hint">They are already interested in you — saying Interested will match you.</p>' : ''}
    ${m.allowed_actions?.includes('pass') ? '<textarea class="pass-reason" placeholder="Optional — why you\'re passing" maxlength="1000"></textarea>' : ''}
    <div class="action-row">
      ${m.allowed_actions?.includes('pass') ? `<button class="secondary act wk-pass" data-match="${safe(m.id)}" data-action="pass" type="button">Pass</button>` : ''}
      ${m.allowed_actions?.includes('interest') ? `<button class="primary act wk-interest" data-match="${safe(m.id)}" data-action="interest" type="button" ${m.meeting_area&&!m.meeting_area.options.length?'disabled':''}>${m.meeting_area?'Interested · agree to area':'Interested'}</button>` : ''}
    </div>
    ${safetyActions('match',m.id,safe)}
  </div>`;
}

// round4-fixes-spec.md §7: the calendar explainer video. Never autoplays
// (no `autoplay`, `preload="metadata"` so opening it fetches at most the
// header), plays inline rather than forcing full screen on iOS. The source
// comes from config.js; until the file exists, the element's `error` event
// (bind() below) swaps it for a placeholder.
// dec3 item 2: the one themed player (ui/videoPlayer.js); the <video> keeps its tw-video-player class.
export function videoPlayerHtml(video, safe) {
  return videoPlayer({id: 'week-explainer', src: video.src, poster: video.poster, title: 'How the week works', label: 'How the week works, short video', videoClass: 'tw-video-player'}, safe);
}
const VIDEO_PLACEHOLDER = '<p class="hint tw-video-placeholder">The explainer video is on its way — it is not available yet.</p>';

export function bind(root, ctx) {
  const { session, run, patch, navigateTo, refreshJourney, journey } = ctx;
  root.querySelectorAll('[data-discovery-page]').forEach(button=>button.addEventListener('click',()=>run(async()=>{
    const data=ctx.data;
    const passed=button.dataset.discoveryPage==='passed'?Number(button.dataset.page):data.passed_page||1;
    const proposals=button.dataset.discoveryPage==='proposals'?Number(button.dataset.page):data.proposals_page||1;
    patch(await session.get(`/api/v1/discovery?passed_page=${passed}&proposals_page=${proposals}`));
  })));
  root.querySelectorAll('[data-discovery-action]').forEach(button=>button.addEventListener('click',()=>run(async()=>{
    await session.post('/api/v1/discovery/decision',{candidate_id:button.dataset.discoveryId,action:button.dataset.discoveryAction});
    patch(await session.get('/api/v1/week'));
  })));
  root.querySelectorAll('[data-proposal]').forEach(button=>button.addEventListener('click',()=>run(async()=>{
    const area=button.closest('section').querySelector('[data-meeting-area]');
    if(area&&!area.reportValidity())return;
    await session.post('/api/v1/discovery/confirm',{proposal_id:button.dataset.proposal,...(area?{meeting_area:area.value}:{})});
    await refreshJourney();patch(await session.get('/api/v1/week'));
  })));


  root.querySelectorAll('.p-day-btn').forEach((btn) => btn.addEventListener('click', () => run(async () => {
    const next = Number(btn.dataset.day);
    const current = root.querySelector('.p-day-btn.is-selected')?.dataset.day;
    slideDir = current != null && next !== Number(current) ? (next > Number(current) ? 'left' : 'right') : null;
    selectedDay = next;
  })));
  // item 17: swipe left / right on the day's cards moves one day (same as tapping the strip).
  const list = root.querySelector('[data-swipe-days]');
  if (list && slideDir) { list.classList.add(`wk-slide-${slideDir}`); slideDir = null; }
  let startX = null, startY = null;
  list?.addEventListener('pointerdown', (e) => { startX = e.clientX; startY = e.clientY; });
  list?.addEventListener('pointerup', (e) => {
    if (startX == null) return;
    const dx = e.clientX - startX, dy = e.clientY - startY; startX = null;
    if (Math.abs(dx) < 60 || Math.abs(dx) < Math.abs(dy) * 1.5) return;
    const days = [...root.querySelectorAll('.p-day-btn')];
    const current = days.findIndex((b) => b.classList.contains('is-selected'));
    const target = days[current + (dx < 0 ? 1 : -1)];
    target?.click();
  });
  // item 17: the countdown ticks in place (text only, never a re-render, so no scroll jump).
  if (countdownTimer) { clearInterval(countdownTimer); countdownTimer = null; }
  const countdown = root.querySelector('[data-countdown]');
  const clock = ctx.data?.clock;
  if (countdown && clock && !clock.held && !SIMULATED.has(clock.mode)) {
    countdownTimer = setInterval(() => {
      if (!countdown.isConnected) { clearInterval(countdownTimer); countdownTimer = null; return; }
      const text = countdownFor(ctx.data);
      if (countdown.textContent !== text) countdown.textContent = text;
    }, 60000);
  }
  // item 17: a revealed match plays its soft reveal once; remember it after it has been shown.
  root.querySelectorAll('[data-reveal-id]').forEach((card) => markRevealed(card.dataset.revealId));
  // Always the real "today", never the openMatchDayIdx smart default —
  // a "Today" action that didn't land on today would defeat its own point.
  root.querySelector('#p-today-jump')?.addEventListener('click', () => run(async () => {
    const idx = ctx.data?.schedule?.grid?.days?.findIndex((d) => d.is_today);
    selectedDay = idx != null && idx >= 0 ? idx : null;
  }));
  root.querySelectorAll('[data-event]').forEach((btn) => btn.addEventListener('click', () => run(async () => {
    expandedKey = expandedKey === btn.dataset.event ? null : btn.dataset.event;
  })));
  root.querySelectorAll('[data-week-nav]').forEach((btn) => btn.addEventListener('click', () => navigateTo(btn.dataset.weekNav)));

  const videoBody = root.querySelector('[data-video-body]');
  const watchForMissingFile = () => {
    const player = videoBody?.querySelector('video');
    player?.addEventListener('error', () => { videoBody.innerHTML = VIDEO_PLACEHOLDER; }, { once: true });
  };
  watchForMissingFile();
  if (videoBody) bindVideoPlayers(videoBody);
  root.querySelector('details.tw-video')?.addEventListener('toggle', (e) => {
    videoOpen = e.target.open;
    if (!videoBody) return;
    if (videoOpen && !videoBody.querySelector('video, .tw-video-placeholder')) { videoBody.innerHTML = videoPlayerHtml(CALENDAR_VIDEO, ctx.safe); hydrateIcons(videoBody); watchForMissingFile(); bindVideoPlayers(videoBody); }
    else if (!videoOpen) { videoBody.querySelector('video')?.pause(); videoBody.innerHTML = ''; }
  });

  root.querySelector('#to-calendar')?.addEventListener('click', e => navigateTo(e.currentTarget.dataset.target));
  if (ctx.data?.mode === 'locked_in' && ctx.data.lock_in?.id) {
    payCard.bind(root, {
      open: () => navigateTo('pay', {product:'date_mechanics', reference:ctx.data.lock_in.id, returnTo:'week'}),
      openPolicy: () => ctx.payments?.openPolicy?.()
    });
  }
  root.querySelectorAll('.demo-step').forEach((btn) => btn.addEventListener('click', () => run(async () => {
    await session.post('/api/v1/simulated-clock', { advance_hours: Number(btn.dataset.advance) });
    // The clock moving can change everything about this screen — reveal
    // timing, phase, prepared state — so reload both the week and the
    // shared journey/status rather than patching a field by hand.
    patch(await ensurePrepared(session, await session.get('/api/v1/week')));
    await refreshJourney();
  })));
  root.querySelectorAll('.act').forEach((btn) => btn.addEventListener('click', async () => {
    // item 17: Pass is final for this week's match, so it asks first; Interested goes straight through.
    if (btn.dataset.action === 'pass' && !(await confirmAction({title: 'Pass on this match?', body: 'This match will not come back this week. Your reason, if you wrote one, stays private.', confirm: 'Pass', cancel: 'Keep deciding'}))) return;
    return run(async () => {
    const matchId = btn.dataset.match;
    const action = btn.dataset.action;
    const card = btn.closest('.candidate-card');
    const area = action==='interest' && card?.querySelector('[data-meeting-area]');
    if(area&&!area.reportValidity())return;
    const reason = action === 'pass' ? card.querySelector('.pass-reason')?.value.trim() || null : undefined;
    const body = action === 'pass' ? { action, pass_reason: reason } : { action };
    if(area)body.meeting_area=area.value;
    else if(action==='interest') {
      const shown=ctx.data.matches?.find(m=>m.id===matchId)?.date_area;
      if(shown) body.meeting_area=shown.id;
    }
    // `replayed:true` on the response means this exact decision was already
    // recorded (§3 idempotency) — either way the reload below shows the
    // real current state, so there's nothing further to special-case here.
    await session.post(`/api/v1/matches/${encodeURIComponent(matchId)}/actions`, body);
    // The action endpoint returns only the decision, not the whole week —
    // reload the week (and journey/status, for lock-in/tab changes) rather
    // than hand-patch a single slot, since mutual interest can restructure
    // the entire list (§2.3: lock-in clears every other candidate).
    patch(await session.get('/api/v1/week'));
    await refreshJourney();
    });
  }));
}
