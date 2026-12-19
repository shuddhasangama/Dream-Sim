// Chemistry (§2.6, spec item 11), ported from templates/chemistry.html.
// One bucket pick per activity, all from GET /api/v1/profile/chemistry's
// own activity_options/buckets/activities — never a hardcoded activity
// list or glyph set. The "overlap" card and the pacing/boundary answers
// that used to live on this page aren't in this endpoint's JSON shape
// (they're web-route-only additions) — the "what moved out of here" note
// below is kept as-is rather than inventing overlap data this build can't
// see.
//
// road-fixes-clock-spec.md §2 found and fixed a server-side bug here
// (evolution_api.chemistry_read forwarded the raw skills_json blob
// instead of its own `activities` key). round3-fixes-spec.md §1: that fix
// was reported done without ever independently re-reading the value back
// — "Saved" was shown on nothing stronger than "the PUT didn't throw",
// which cannot tell a genuine save apart from a 200 whose own response
// body silently doesn't match what was submitted. There is no client-side
// way to distinguish "the server's deployed code still has the old bug"
// from "the client's optimism is unearned" without actually reading the
// value back — so this now does exactly that: after the PUT succeeds, a
// SEPARATE GET confirms the server's own independent read-back matches
// what was submitted, and only THEN is "Saved" shown. Every request and
// response is logged (console.info/console.error) so a real device
// session can be inspected afterwards, not just this build's own preview.

import {pageExplainer} from '../explainers.js';   // dec3 item 1a
import * as leaveGuard from '../leaveGuard.js';
import {icon} from '../icons.js';
import {summaryChevron, section, bindCollapsibles} from '../ui/collapsible.js';
import {createHaptics} from '../ui/haptics.js';
import {skeleton} from '../ui/skeleton.js';
import {formValues} from '../ui/form.js';   // 4 Dec: a missing form is empty, never a crash

// chemistry-ui: a light tap when a save is confirmed (no-op on the web preview).
const haptics = createHaptics({native: !!globalThis.Capacitor?.isNativePlatform?.()});

// vis-chem: one comparable value for "what the server last confirmed" vs "the form".
export function snapshot(d) {
  const acts = Object.entries(d?.activities || {}).sort(([a], [b]) => a.localeCompare(b));
  return JSON.stringify([acts, [...(d?.partner_any || [])].sort(), [...(d?.custom_activities || [])].sort()]);
}

// chemistry-ui (owner, 2 Dec): a premium, calm Chemistry screen in the DhaShu theme. Same data and
// rules as before (the server's own activity list and answers, minimum 4, up to four of the member's
// own, partner flag, one Save, read-back before "Saved"); only the presentation changed:
// a Newsreader header with a live counter + progress ring, activities as cards in collapsible groups
// (our own chevron, never the browser triangle), each answer a real radio group, a dashed "Add your
// own" card, and a sticky Save bar. Groups are presentation only: every activity is always listed.
export const GROUPS = [
  ['active', 'Active and sport', ['Running', 'Swimming', 'Badminton', 'Tennis', 'Football', 'Cricket', 'Basketball', 'Fitness training', 'Cycling', 'Yoga']],
  ['outdoors', 'Outdoors and travel', ['Hiking', 'Walking', 'Scuba diving', 'Gardening', 'Travel']],
  ['creative', 'Creative', ['Cooking', 'Photography', 'Pottery', 'Painting']],
  ['culture', 'Culture and fun', ['Salsa', 'Live gigs', 'Stand-up', 'Music', 'Movies', 'Reading', 'Board games', 'Gaming', 'Volunteering']],
];
export const OWN_GROUP = ['own', 'Your own and more'];
const ICON_FOR = {Cooking: 'cook', Hiking: 'hike', Walking: 'run', Salsa: 'music', Tennis: 'racket', Badminton: 'racket', Yoga: 'yoga',
  Photography: 'camera', 'Board games': 'dice', Gaming: 'dice', 'Live gigs': 'music', Music: 'music', Cycling: 'bike', Pottery: 'palette',
  Painting: 'palette', 'Stand-up': 'mic', 'Scuba diving': 'wave', Swimming: 'wave', Running: 'run', 'Fitness training': 'run',
  Football: 'ball', Cricket: 'ball', Basketball: 'ball', Reading: 'book', Movies: 'film', Gardening: 'leaf', Travel: 'travel', Volunteering: 'heart'};
export const activityIcon = (name) => ICON_FOR[name] || 'sparkle';

// Every activity in exactly one group, in the server's order; unknown and own ones go last.
export function grouped(names, custom = []) {
  const placed = new Set();
  const out = GROUPS.map(([key, title, members]) => {
    const items = names.filter((n) => members.includes(n) && !custom.includes(n));
    items.forEach((n) => placed.add(n));
    return {key, title, items};
  });
  out.push({key: OWN_GROUP[0], title: OWN_GROUP[1], items: names.filter((n) => !placed.has(n))});
  return out.filter((g) => g.items.length || g.key === OWN_GROUP[0]);
}

export const ringText = (count, minimum) => (count >= minimum ? `${count} chosen` : `${count} of ${minimum} chosen`);
export const ringPercent = (count, minimum) => Math.max(0, Math.min(100, Math.round((count * 100) / Math.max(1, minimum))));
export function ring(count, minimum) {
  const pct = ringPercent(count, minimum), done = count >= minimum;
  return `<div class="chem-ring${done ? ' is-done' : ''}" data-chem-ring aria-hidden="true"><svg class="chem-ring-svg" width="56" height="56" viewBox="0 0 44 44"><circle class="chem-ring-track" cx="22" cy="22" r="18" pathLength="100"/><circle class="chem-ring-fill" cx="22" cy="22" r="18" pathLength="100" stroke-dasharray="${pct} 100" data-chem-ring-fill/></svg><span class="chem-ring-num" data-chem-ring-num>${count}</span></div>`;
}

export const skeletonChemistry = () => skeleton('chemistry');   // the shared, layout-matched shape

export function render(ctx) {
  const { data, safe } = ctx;
  if (!data) return skeletonChemistry();
  const { activities = {}, activity_options = [], buckets = [], custom_activities = [], partner_any = [] } = data;
  const allActivities=[...new Set([...activity_options,...custom_activities])];
  // One Save for the whole screen, enabled only when the form differs from what the
  // server last confirmed (kept as _baseline across failed saves, so edits stay savable).
  const changed=snapshot(data)!==(data._baseline??snapshot(data));
  const minimum=minimumFor(data), count=Object.keys(activities).length;
  const closed=data._chemGroupsClosed ?? grouped(allActivities,custom_activities).map(g=>'chem-group-'+g.key);
  const row=(a)=>`<details class="activity-row${activities[a] ? ' is-chosen' : ''}${data._added===a ? ' is-new' : ''}" name="chemistry-activity"><summary>
          <span class="activity-icon" aria-hidden="true">${icon(activityIcon(a), {size: 22})}</span>${mark(!!activities[a])}<span class="activity-name">${safe(a)}</span><small data-activity-answer> · ${safe(buckets.find(b=>b[0]===activities[a])?.[2]||'Choose your answer')}</small><small data-partner-flag ${partner_any.includes(a)?'':'hidden'}> · Partner can be indifferent</small>${summaryChevron()}</summary>${custom_activities.includes(a)?`<button type="button" class="text-button" data-remove-activity="${safe(a)}" aria-label="Remove ${safe(a)}">Remove</button>`:''}
          <span class="activity-buckets" role="radiogroup" aria-label="${safe(a)}: your answer">${buckets.map((b) => `<label class="bucket-pick${activities[a] === b[0] ? ' is-selected' : ''}"><input type="radio" aria-label="${safe(a)}: ${safe(b[2])}" name="act__${safe(a)}" value="${safe(b[0])}" ${activities[a] === b[0] ? 'checked' : ''}><span class="bucket-glyph b-${safe(b[0])}"><span class="bucket-text">${safe(b[2])}</span><span class="answer-check"><i class="icon-slot" data-icon="check" aria-hidden="true"></i></span></span></label>`).join('')}</span>
          <label class="chemistry-partner-any"><input type="checkbox" name="partner_any" value="${safe(a)}" ${partner_any.includes(a)?'checked':''}> Partner preference doesn’t matter</label>
          <button type="button" class="text-button chem-clear" data-clear-activity="${safe(a)}" ${activities[a] ? '' : 'hidden'}>Clear this answer</button>
        </details>`;
  const groups=grouped(allActivities,custom_activities).map((g)=>{
    const picked=g.items.filter((a)=>activities[a]).length;
    const open=!closed.includes('chem-group-'+g.key)||g.items.includes(data._added);
    const own=g.key===OWN_GROUP[0];
    const body=`<div class="activity-table">${g.items.map(row).join('')}</div>${own?addCard(custom_activities,safe):''}`;
    return section({id:'chem-group-'+g.key,title:safe(g.title),body,open,chip:`${picked} chosen`,className:'chem-group'});
  }).join('');

  return `<div class="chem-screen${data._entered ? '' : ' chem-enter'}">
    <section class="intro chem-head"><div class="chem-head-copy"><h1 class="chem-title">Chemistry</h1>
      <p class="lede">Sort at least ${safe(minimum)} activities: choose how each one fits you. Separately, tell us when your partner’s answer doesn’t matter to you.</p></div>
      <div class="chem-progress">${ring(count, minimum)}<span class="chem-ring-text" data-chem-ring-text aria-hidden="true">${safe(ringText(count, minimum))}</span></div></section>
    ${ctx.onboarding?pageExplainer('chemistry', safe, {data}):''}

    <form id="activities-form" class="chem-form">
      <section class="card chem-card">
        <div class="chem-groups">${groups}</div>
        <p class="hint" id="activity-count" role="status">${safe(countText(count, minimum))}</p>
        <div class="chem-savebar${ctx.onboarding ? ' is-onboarding' : ''}">
          <span class="chem-savebar-count" data-chem-bar-count aria-hidden="true">${safe(ringText(count, minimum))}</span>
          <button class="primary" type="submit" id="save-chemistry" ${changed?'':'disabled'}>Save chemistry</button>
          ${data._saved ? `<p class="save-note chem-saved" role="status"><span class="chem-saved-check" aria-hidden="true">${icon('success', {size: 20})}</span>Saved.</p>` : ''}
        </div>
        ${data._error ? `<p class="warn" role="alert">${safe(data._error)}</p>` : ''}
      </section>
    </form>

    ${ctx.onboarding?'':`<section class="card"><div class="section-label">What moved out of here</div>
      <div class="hint">Intimacy expectations, openness to discussing sexual health and contraception, and your physical boundary preference used to sit on this page. They are not chemistry, and they should not be asked at sign-up. Boundaries open once a date is set; expectations open after your first date.</div>
    </section>${pageExplainer('chemistry', safe, {data})}`}</div>`;
}

// The dashed "Add your own" card (up to four of the member's own activities).
function addCard(custom, safe) {
  const full = custom.length >= 4;
  return `<div class="chemistry-add chem-add-card"><label for="custom-activity"><span class="chem-add-icon" aria-hidden="true">${icon('plus', {size: 20})}</span>Add your own activity · ${custom.length}/4</label><div><input id="custom-activity" maxlength="60" placeholder="For example, marathon running" ${full?'disabled':''}><button type="button" id="add-activity" ${full?'disabled':''}><i class="icon-slot" data-icon="plus" aria-hidden="true"></i> Add activity</button></div><p class="hint">Up to four suggestions. Choose your answer after adding. Suggestions are reviewed before joining the public list.</p></div>`;
}

// signup-pay (owner, real phone, 1 Dec): a chosen activity must look chosen. Filled brand row, a
// filled check mark (an empty ring when not chosen), bold name, and the mark's own label for
// screen readers, so the state is never colour alone. A live counter and a "Selected" summary
// row sit at the top so the member can review what they picked.
export const mark = (on) => `<span class="activity-mark${on ? ' is-on' : ''}" role="img" aria-label="${on ? 'Chosen' : 'Not chosen'}">${on ? icon('check') : ''}</span>`;
export function chosenSummary(activities, buckets, minimum, safe) {
  const picked = Object.entries(activities || {});
  const under = picked.length < minimum;
  return `<div class="chem-summary" id="chem-summary">
    <p class="chem-counter${under ? ' is-under' : ''}" id="chem-selected-count" role="status" aria-live="polite">${picked.length} selected · minimum ${minimum}</p>
    <div class="chem-selected" aria-label="Selected activities"><span class="chem-selected-label">Selected</span>${picked.length
      ? picked.map(([a, b]) => `<span class="chem-selected-item"><i class="icon-slot" data-icon="check" aria-hidden="true"></i> ${safe(a)} · ${safe(buckets.find((x) => x[0] === b)?.[2] || '')}</span>`).join('')
      : '<span class="hint">Nothing yet. Open an activity and choose your answer.</span>'}</div></div>`;
}

// Shallow map equality — {activity: bucket} has no nesting, so this is a
// real content comparison, not a reference check dressed up as one.
function activitiesEqual(a, b) {
  const ak = Object.keys(a || {}), bk = Object.keys(b || {});
  if (ak.length !== bk.length) return false;
  return ak.every((k) => a[k] === b[k]);
}

// Client answer 4: at least 4 activities, from the catalogue or the member's own.
// The server enforces the same rule (chemistry_choices.validate); this only says so first.
export const MIN_ACTIVITIES = 4;
export function minimumFor(data) { return Number.isInteger(data?.min_activities) ? data.min_activities : MIN_ACTIVITIES; }
export function countText(count, minimum) {
  return `Sorted ${count} of at least ${minimum} activities (from the list or your own).`;
}
export function activityMinimumError(activities, minimum = MIN_ACTIVITIES) {
  const count = Object.keys(activities || {}).length;
  return count < minimum ? `Sort at least ${minimum} activities (${count}/${minimum} so far).` : null;
}

export function bind(root, ctx) {
  const { session, run, patch, data } = ctx;
  // The form this render drew. read() uses this reference, never a fresh lookup: the leave
  // guard is module state and can be asked "dirty?" after the root shows another screen
  // (expired session, sign-out, deep link), where a lookup finds no form and
  // new FormData(null) threw on every tap (owner phone test, 4 Dec).
  const formEl = root.querySelector('#activities-form');
  // Rendered without its form (loading, blocked): nothing here can be unsaved, so a guard
  // left armed by an earlier render is released.
  if (!formEl) { leaveGuard.disarm(); return; }
  if (data._baseline === undefined) data._baseline = snapshot(data);   // the server-confirmed state
  const baseline = data._baseline;
  // chemistry-ui: the card stagger plays on first arrival only, never on a re-render.
  const screen = root.querySelector('.chem-screen');
  if (!data._entered) { data._entered = true; setTimeout(() => screen?.classList.remove('chem-enter'), 700); }
  bindCollapsibles(root, {onToggle: (id, open) => {
    const closed = new Set(data._chemGroupsClosed ?? [...root.querySelectorAll('.chem-group')].map(el=>el.id));
    if (open) closed.delete(id); else closed.add(id);
    data._chemGroupsClosed = [...closed];
  }});
  if (data._added) { const fresh = root.querySelector('.activity-row.is-new'); fresh?.scrollIntoView?.({block: 'nearest', behavior: 'smooth'}); delete data._added; }
  function read(){
    const form=formValues(formEl),activities={};
    for(const [key,value] of form.entries())if(key.startsWith('act__'))activities[key.slice(5)]=value;
    return {activities,partner_any:form.getAll('partner_any'),custom_activities:[...(data.custom_activities||[])]};
  }
  const isDirty=()=>formEl.isConnected!==false&&snapshot(read())!==baseline;   // a form no longer on screen holds no edits
  leaveGuard.arm(isDirty);                                   // warn before leaving with unsaved changes
  const save=root.querySelector('#save-chemistry');
  formEl.addEventListener('change',event=>{
    if(save)save.disabled=!isDirty();
    const counter=root.querySelector('#activity-count');
    if(counter)counter.textContent=countText(Object.keys(read().activities).length,minimumFor(data));
    if(event.target.name==='partner_any')event.target.closest('.activity-row')?.querySelector('[data-partner-flag]')?.toggleAttribute('hidden',!event.target.checked);
  });
  root.querySelectorAll('.activity-row').forEach(row=>row.addEventListener('toggle',()=>{
    if(row.open)row.scrollIntoView({block:'nearest'});      // the opened activity is in view
  }));
  // Live chosen state: the row, its mark, the counter and the Selected summary follow every tap.
  const showChosen=()=>{
    const acts=read().activities;
    root.querySelectorAll('.activity-row').forEach(row=>{
      const name=(row.querySelector('input[type="radio"]')?.name||'').slice(5), on=!!acts[name];
      row.classList.toggle('is-chosen',on);
      const m=row.querySelector('.activity-mark');if(m){m.classList.toggle('is-on',on);m.innerHTML=on?icon('check'):'';m.setAttribute('aria-label',on?'Chosen':'Not chosen');}
      row.querySelector('[data-clear-activity]')?.toggleAttribute('hidden',!on);
    });
    const summary=root.querySelector('#chem-summary');
    if(summary)summary.outerHTML=chosenSummary(acts,data.buckets||[],minimumFor(data),ctx.safe||String);
    progress(Object.keys(acts).length);
    root.querySelectorAll('.chem-group').forEach(group=>{const chip=group.querySelector('[data-collapsible-chip]');if(!chip)return;
      const n=[...group.querySelectorAll('.activity-row')].filter(r=>r.classList.contains('is-chosen')).length;chip.textContent=`${n} chosen`;});
  };
  // chemistry-ui: the ring fills and its number counts up to the new total (instant with reduced motion).
  let shown=Object.keys(data.activities||{}).length,timer=null;
  function progress(count){
    const min=minimumFor(data),fill=root.querySelector('[data-chem-ring-fill]'),num=root.querySelector('[data-chem-ring-num]');
    fill?.setAttribute('stroke-dasharray',`${ringPercent(count,min)} 100`);
    root.querySelector('[data-chem-ring]')?.classList.toggle('is-done',count>=min);
    for(const el of root.querySelectorAll('[data-chem-ring-text],[data-chem-bar-count]'))el.textContent=ringText(count,min);
    if(!num)return;clearInterval(timer);
    const still=globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    if(still||shown===count){shown=count;num.textContent=String(count);return;}
    timer=setInterval(()=>{shown+=shown<count?1:-1;num.textContent=String(shown);if(shown===count)clearInterval(timer);},60);
  }
  root.querySelectorAll('.activity-row').forEach(row=>row.addEventListener('change',event=>{
    if(event.target.type==='radio')row.querySelector('[data-activity-answer]').textContent=' · '+(data.buckets.find(b=>b[0]===event.target.value)?.[2]||'');
    showChosen();
  }));
  root.querySelectorAll('[data-clear-activity]').forEach(btn=>btn.addEventListener('click',()=>{
    const row=btn.closest('.activity-row');
    row.querySelectorAll('input[type="radio"]').forEach(r=>{r.checked=false;r.closest('label')?.classList.remove('is-selected');});
    row.querySelector('[data-activity-answer]').textContent=' · Choose your answer';
    formEl.dispatchEvent(new Event('change',{bubbles:true}));
    showChosen();
  }));
  root.querySelector('#add-activity')?.addEventListener('click',()=>run(async()=>{
    const next=read();let name=root.querySelector('#custom-activity').value.trim();
    if(!name)return;
    const canonical=x=>x.normalize('NFKC').toLocaleLowerCase().replace(/\s+/g,' ').trim();
    const approved=data.activity_aliases?.[canonical(name)];
    if(approved){patch({...data,...next,_saved:false,_error:`Use the listed activity: ${approved}.`});return;}
    if(next.custom_activities.length>=4||[...(data.activity_options||[]),...next.custom_activities].some(x=>canonical(x)===canonical(name))){patch({...data,...next,_saved:false,_error:'Add up to four distinct activities not already listed.'});return;}
    patch({...data,...next,custom_activities:[...next.custom_activities,name],_added:name,_saved:false,_error:null});
  }));
  root.querySelectorAll('[data-remove-activity]').forEach(button=>button.addEventListener('click',()=>run(async()=>{
    const next=read(),name=button.dataset.removeActivity;delete next.activities[name];next.partner_any=next.partner_any.filter(x=>x!==name);next.custom_activities=next.custom_activities.filter(x=>x!==name);patch({...data,...next,_saved:false,_error:null});
  })));
  formEl.addEventListener('submit', (e) => {
    e.preventDefault();
    run(async () => {
      const submitted=read(),picked=submitted.activities;
      const tooFew=activityMinimumError(picked,minimumFor(data));
      if(tooFew){patch({...data,...submitted,activities:picked,_saved:false,_error:tooFew});return;}

      let putResult;
      try {
        putResult = await session.put('/api/v1/profile/chemistry/activities', submitted);
      } catch (err) {
        // A validation_error (e.g. below the server's sort-at-least-N
        // minimum) carries the server's own explanation — shown here,
        // right by the button, instead of only in the page-level notice.
        // `activities: picked` keeps the user's own taps checked on
        // re-render — nothing was written, so there is nothing truer to
        // show, and re-picking twelve radios because one save failed is
        // its own kind of broken.
        console.error('[chemistry] PUT failed', err?.message);
        patch({ ...data, ...submitted, activities: picked, _saved: false, _error: err.message || 'Could not save — try again.' });
        throw err;
      }

      // A 200 only proves the server accepted and answered the request —
      // it does not prove the write actually landed as sent (a stale
      // deployment could still return the old, wrong shape with a 200).
      // A fresh, independent GET is the same check "does it survive a
      // reload" would make manually, done automatically before "Saved"
      // is ever shown.
      let confirmed;
      try {
        confirmed = await session.get('/api/v1/profile/chemistry');
      } catch (err) {
        console.error('[chemistry] confirmation GET failed', err?.message);
        patch({ ...putResult, ...submitted, activities: picked, _baseline: baseline, _saved: false, _error: 'Saved, but could not confirm — reload to check.' });
        return;
      }

      if (!activitiesEqual(confirmed.activities, putResult.activities)||JSON.stringify([...(confirmed.custom_activities||[])].sort())!==JSON.stringify([...(putResult.custom_activities||[])].sort())||JSON.stringify([...(confirmed.partner_any||[])].sort())!==JSON.stringify([...(putResult.partner_any||[])].sort())) {
        console.error('[chemistry] MISMATCH: server read-back does not match what was submitted');  // sec-logs: no profile values
        // Keep the user's own picks checked (same reasoning as the PUT
        // failure above) — the error is explicit that this is NOT what
        // the server actually has, so nothing here is dishonest about
        // what's persisted, only about what's still on screen to retry.
        patch({ ...confirmed, ...submitted, activities: picked, _baseline: baseline, _saved: false, _error: "That didn't actually save — the server's own copy doesn't match. Try again, or reload to see what's really there." });
        return;
      }

      patch({ ...confirmed, _entered: true, _chemGroupsClosed: data._chemGroupsClosed, _saved: true, _error: null });
      haptics.tap();                                            // chemistry-ui: the Saved moment
    });
  });
}
