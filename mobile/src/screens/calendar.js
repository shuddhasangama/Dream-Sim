import {skeleton} from '../ui/skeleton.js';   // dec3 item 4: skeletons, never a bare "Loading…"
import { slotPicker, mealTimes } from './slotPicker.js';
import * as payCard from '../ui/payCard.js';
import {areaChoices} from '../ui/areas.js';
import {exclusiveAny,bindFilters,bindLimits,refreshCounts} from '../ui/limitChoice.js';
import {dietLabel} from '../choiceLabels.js';   // next-fixes item 8
// Date calendar (§2.4). Structured {day, meal_slot} objects throughout, per
// the spec's explicit instruction — never the old web app's "day|meal" form
// string. Every option list (valid_slots, alignment.options.*) comes from
// PlanningCalendar itself, never hardcoded here.

const MEAL_LABELS = { breakfast: 'Breakfast', lunch: 'Lunch', coffee: 'Coffee', dinner: 'Dinner' };

function choices(data, safe, payLocked) {
  const { booking, overlap = [] } = data;
  if (!data.editable || payLocked) return '';
  if (data.selection_open === false) {
    return '<p class="hint">Choose a time and neighbourhood on Thursday from noon.</p>';
  }
  const areas = booking?.neighbourhoods || [];
  const shared = areas.filter(p => booking.shared_neighbourhoods?.includes(p.id));
  const p = data.time_proposal;
  if (p) {
    const area = areas.find(a=>a.id===p.neighbourhood) ||
      data.date_neighbourhoods?.options?.find(a=>a.id===(p.neighbourhood || data.date_neighbourhoods.agreed));
    return `<section class="card"><h2>${p.mine?'Your proposed time':'Your match’s suggestion'}</h2>
      <p>${safe(p.day)} · ${safe(MEAL_LABELS[p.meal_slot])} · ${safe(mealTimes[p.meal_slot])}${area?' · '+safe(area.name):booking?.search_all_shared?' · '+shared.map(a=>safe(a.name)).join(' or '):''}</p>
      ${p.mine ? '<p role="status">Waiting for your match to confirm.</p>' :
        `<button class="primary confirm-slot" type="button" data-day="${safe(p.day)}" data-meal="${safe(p.meal_slot)}" data-proposal="${safe(p.id)}" data-area="${safe(p.neighbourhood||'')}">Accept and confirm</button>`}
      <p class="hint">Changing availability clears this proposal.</p></section>`;
  }
  const offered = areas.filter(p => booking.offered_neighbourhoods?.includes(p.id));
  function button(slot, area, flexible) {
    const {day, meal_slot:meal} = slot;
    const label = `${safe(day)} · ${safe(MEAL_LABELS[meal])} ${safe(mealTimes[meal])}${area ? ` · ${safe(area.name)}` : ''}`;
    return `<div class="slot"><span>${label}</span>
      <button class="primary confirm-slot" type="button" data-day="${safe(day)}" data-meal="${safe(meal)}"
        ${area ? `data-area="${safe(area.id)}"` : ''} ${flexible ? 'data-accept="yes"' : ''}
        ${!flexible && booking && !booking.ready ? 'disabled' : ''} style="width:auto;margin:0">Propose</button></div>`;
  }
  function options(times, places, flexible) {
    const location = places.length > 1 ? `<label>Meeting area<select id="proposed-area">${booking?.search_all_shared?'<option value="">All shared areas</option>':''}${places.map(a =>
      `<option value="${safe(a.id)}">${safe(a.name)}</option>`).join('')}</select></label>` : '';
    return location + times.map(slot => button(slot, places.length === 1 ? places[0] : null, flexible)).join('');
  }
  if (overlap.length && (!booking || booking.ready)) {
    return `<section class="card"><h2>You're both free</h2>
      <p>Propose one option for your match to confirm.</p>
      ${options(overlap, shared, false)}</section>`;
  }
  if (offered.length && booking.offered_slots?.length) {
    const places = shared.length ? shared : offered;
    const times = overlap.length ? overlap : booking.offered_slots;
    return `<section class="card"><h2>${shared.length ? 'Different times' : overlap.length ? 'Different areas' : 'Different times and areas'}</h2>
      <p>Your match offered these options. Propose one for them to confirm.</p>
      ${options(times, places, true)}
      <p class="hint">None work? Change your times or date areas below, or try again next Wednesday.</p></section>`;
  }
  if (overlap.length) return `<section class="card"><p>Choose a shared area to continue.</p>${overlap.map(s => button(s, null, false)).join('')}</section>`;
  if (data.partner_submitted && data.my_slots?.length) return '<p role="status">No shared time yet. Change your times below or ask your match to save new offers.</p>';
  return '';
}

export function render(ctx) {
  const { data, safe } = ctx;
  if (!data) return skeleton('default');
  const { alignment, valid_slots = [], my_slots = [], payment } = data;
  const booking = data.booking;

  // Use the server's journey clock for both real weeks and accelerated rehearsals.
  const clock = ctx.journey?.clock;
  const waitingForSlots = !data.current_plan_id && !(clock?.day === 'Wed' && clock.hour >= 18
    || ['Thu','Fri','Sat','Sun'].includes(clock?.day));
  const needsPreferences = data.preferences_ready === false || !!alignment?.my_missing?.length || booking?.state === 'your_preferences';
  const preferencesOnly = ctx.preferencesOnly || needsPreferences || (data.preferences_reviewed === false && !valid_slots.length);
  if (data.current_plan_id) return `<section class="card guidance"><h1>Date plan saved</h1>
    <p>Review the time, place and bill. Each of you signs separately.</p>
    <button id="view-plan" class="primary" type="button">View date plan</button></section>`;
  // payments-verify: date planning opens only when BOTH members have paid their date share.
  const offer = payment?.offer;
  const payLocked = !!offer && !['paid', 'already_paid', 'not_required'].includes(offer.state);
  const neighbourhoods = data.date_neighbourhoods;
  return `<section class="intro"><span class="eyebrow">CALENDAR</span><h1>${preferencesOnly?"Date preferences":waitingForSlots?"Plan your date":my_slots.length?"Your saved times":"Choose your times"}</h1><p>${waitingForSlots?"Weekend slots open Wednesday at 6:00 PM. You can save date preferences now.":preferencesOnly?"Review your neighbourhoods, budget, diet and cuisines before choosing availability.":"Save your times. From Thursday at noon, choose one plan together."}</p></section>

    ${!needsPreferences && payLocked ? payCard.render(offer, safe, {id:'date-pay', title:'Date payment', busy:ctx.busy}) : ''}
    ${!payLocked && data.partner_preferences ? `<details class="card"><summary>Your match’s preferences</summary>
      <p>${data.partner_preferences.slots.map(s=>safe(s.day)+' '+safe(mealTimes[s.meal_slot])).join(' · ')}</p>
      <p>${safe(dietLabel(data.partner_preferences.diet))} · ${safe(asArray(data.partner_preferences.cuisine).join(', '))} · ${safe(asArray(data.partner_preferences.budget).join(', '))}</p>
      ${booking?.offered_neighbourhoods?.length ? `<p>${booking.neighbourhoods.filter(p=>booking.offered_neighbourhoods.includes(p.id)).map(p=>safe(p.name)).join(', ')}</p>` : ''}
    </details>` : ''}
    ${!waitingForSlots && !preferencesOnly ? choices(data, safe, payLocked) : ''}
    <details class="card" ${needsPreferences || (preferencesOnly && !payLocked) ? 'open' : ''}><summary><strong>${needsPreferences ? 'Date preferences' : '<i class="icon-slot" data-icon="check" aria-hidden="true"></i> Date preferences saved'}</strong></summary>
      ${alignment.my_missing.length ? `<p class="warn">Still needed: ${alignment.my_missing.map(safe).join(', ')}</p>` : ''}
      ${alignment.partner_missing.length ? `<p class="hint">Waiting on your match for: ${alignment.partner_missing.map(safe).join(', ')}</p>` : ''}
      <form id="alignment-form"><fieldset ${!data.editable ? 'disabled' : ''}>
        ${neighbourhoods?.no_overlap?'<p role="status">No shared neighbourhood yet. Review your areas for this date.</p>':''}
        <div class="field"><label>Diet</label>
          <select name="diet">${alignment.options.diet.map((d) => `<option value="${safe(d)}" ${d === alignment.mine.diet ? 'selected' : ''}>${safe(dietLabel(d))}</option>`).join('')}</select>
        </div>
        <div class="field"><label>Budget</label><div class="chips">${alignment.options.budget.map((b) => `<label class="checkbox-row"><input type="checkbox" name="budget" value="${safe(b)}" ${asArray(alignment.mine.budget).includes(b) ? 'checked' : ''}> ${safe(b)}</label>`).join('')}</div></div>
        <div class="field"><label>Cuisine</label><div class="chips">${alignment.options.cuisine.map((c) => `<label class="checkbox-row"><input type="checkbox" name="cuisine" value="${safe(c)}" ${asArray(alignment.mine.cuisine).includes(c) ? 'checked' : ''}> ${safe(c)}</label>`).join('')}</div></div>
        ${neighbourhoods?.agreed ? `<p>Agreed meeting area · <strong>${safe(neighbourhoods.options[0]?.name || 'Unavailable — contact support')}</strong></p><input type="hidden" name="date_neighbourhood" value="${safe(neighbourhoods.agreed)}">` : neighbourhoods?.options?.length ? areaChoices({places:neighbourhoods.options,chosen:asArray(neighbourhoods.mine),safe,name:'date_neighbourhood',legend:'Date neighbourhoods · up to five',dropdown:true}) : ''}
        ${neighbourhoods?.shared_names?.length?`<p>Shared date areas · ${neighbourhoods.shared_names.map(safe).join(' or ')}</p>`:''}
        <button class="secondary" type="submit">Save preferences</button></fieldset>
      </form>
    </details>

    ${booking && !neighbourhoods?.options?.length && !neighbourhoods?.shared_names?.length ? `<section class="card"><h2>Where to meet · choose up to 5 areas</h2><p role="status">${safe(waitingForSlots && ['no_slot_overlap','your_slots','waiting_slots'].includes(booking.state) ? 'Choose areas where you would like to meet.' : booking.message)}</p><p class="hint">These areas apply to all your selected time slots.</p>
      ${booking.market ? `<p class="hint">${safe(booking.market.city)} · Restaurant search will use shared neighbourhoods, within 1–3 km.</p>` : ''}
      ${booking.editable && booking.neighbourhoods.length ? `<form id="neighbourhood-form"><div class="chips">${booking.neighbourhoods.map(p => `<label class="checkbox-row"><input type="checkbox" name="neighbourhood" value="${safe(p.id)}" ${booking.mine.includes(p.id) ? 'checked' : ''}> ${safe(p.name)}</label>`).join('')}</div><p class="hint">Save the areas you are comfortable meeting in. These are the areas you offer for this date.</p><button class="secondary" type="submit">Save neighbourhoods</button></form>` : ''}
      ${booking.shared_neighbourhoods?.length ? `<p>Shared areas: ${booking.neighbourhoods.filter(p => booking.shared_neighbourhoods.includes(p.id)).map(p => safe(p.name)).join(', ')}</p>` : ''}
      ${booking.snapshot ? `<p>${booking.snapshot.neighbourhoods.map(p => safe(p.name)).join(', ')} · ${booking.snapshot.cuisines.map(safe).join(', ')} · ${booking.snapshot.budget_bands.map(safe).join(', ')}</p>` : ''}
      ${booking.mine?.length && !booking.shared_neighbourhoods?.length ? `<p>Your areas: ${booking.neighbourhoods.filter(p => booking.mine.includes(p.id)).map(p => safe(p.name)).join(', ')}</p>` : ''}
      <p class="hint">This saves your date preferences. It does not reserve a table or collect a restaurant deposit.</p></section>` : ''}

    ${waitingForSlots || payLocked || needsPreferences ? '' : preferencesOnly ? `${data.preferences_ready || data.preferences_reviewed ? '<button id="choose-availability" class="primary" type="button">Next: choose availability <i class="icon-slot" data-icon="forward" aria-hidden="true"></i></button>' : ''}` : `<section class="card">
      <h2>${my_slots.length ? '<i class="icon-slot" data-icon="check" aria-hidden="true"></i> Your availability saved' : 'Your weekend availability'}</h2>
      <p role="status">${!my_slots.length ? 'Select at least one time and save. Either of you can start.' : data.partner_submitted ? 'Both of you have saved times.' : 'Waiting for your match to submit availability. You can still edit yours.'}</p>
      ${my_slots.length ? '<details class="saved-availability"><summary>Edit saved times</summary>' : ''}
      <form id="availability-form">
        ${slotPicker(valid_slots, my_slots, safe, !data.editable || payLocked)}
        <p class="hint">From Thursday noon, your match can see saved times, date areas and dining preferences.</p>
        <button class="primary" type="submit" ${!data.editable || payLocked || !my_slots.length ? 'disabled' : ''}>Save availability</button>
      </form>
      ${my_slots.length ? '</details>' : ''}
    </section>

    `} `;
}

function asArray(v) { return Array.isArray(v) ? v : v ? [v] : []; }

export function bind(root, ctx) {
  bindFilters(root);bindLimits(root);
  const { session, run, patch, navigateTo } = ctx;
  const lockInId = encodeURIComponent(ctx.data?.lock_in_id);
  root.querySelector('#choose-availability')?.addEventListener('click',()=>navigateTo('calendar'));
  payCard.bind(root, {open: () => navigateTo('pay', {product: 'date_mechanics', reference: ctx.data.lock_in_id, returnTo: 'calendar'}), openPolicy: () => ctx.payments?.openPolicy?.()});
  root.querySelector('#alignment-form')?.addEventListener('change', exclusiveAny, true);
  for (const form of root.querySelectorAll('#alignment-form, #neighbourhood-form')) {
    form.addEventListener('change', event => {
      if(event.target.matches('[data-chip-filter]'))return;
      refreshCounts(form);
      root.querySelectorAll('.pay-open, .confirm-slot, #availability-form button, #availability-form input').forEach(el => {el.disabled = true;});
    });
  }
  const dateAreas=root.querySelectorAll('[name="date_neighbourhood"]');
  const limitDateAreas=()=>{const count=[...dateAreas].filter(i=>i.checked).length;dateAreas.forEach(i=>{i.disabled=!ctx.data.editable||!i.checked&&count>=5;});};
  dateAreas.forEach(i=>i.addEventListener('change',limitDateAreas));limitDateAreas();
  const areas = root.querySelectorAll('input[name="neighbourhood"]');
  const limitAreas = () => {
    const selected = [...areas].filter(input => input.checked).length;
    areas.forEach(input => { input.disabled = !input.checked && selected >= 5; });
  };
  areas.forEach(input => input.addEventListener('change', limitAreas));
  limitAreas();

  root.querySelector('#neighbourhood-form')?.addEventListener('submit', e => {
    e.preventDefault();
    run(async () => {
      const booking = ctx.data.booking;
      patch(await session.put(`/api/v1/lock-ins/${lockInId}/neighbourhoods`, {
        scope: booking.scope, revision: booking.revision,
        neighbourhoods: new FormData(e.target).getAll('neighbourhood'),
      }));
      await ctx.refreshJourney();
    });
  });

  root.querySelector('#alignment-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    const form = new FormData(e.target);
    run(async () => {
      const body = {
        diet: form.get('diet'),
        budget: form.getAll('budget'),
        cuisine: form.getAll('cuisine'),
        ...(ctx.data.date_neighbourhoods?.options?.length ? {neighbourhoods:form.getAll('date_neighbourhood')}:{}),
      };
      patch(await session.put(`/api/v1/lock-ins/${lockInId}/alignment`, body));
      await ctx.refreshJourney();
    });
  });

  const availability = root.querySelector('#availability-form');
  availability?.addEventListener('change', () => {
    availability.querySelector('button[type="submit"]').disabled = !availability.querySelector('[name="slot"]:checked:enabled');
    root.querySelectorAll('.confirm-slot').forEach(btn => {btn.disabled = true;});
  });
  availability?.addEventListener('submit', (e) => {
    e.preventDefault();
    const form = new FormData(e.target);
    const slots = form.getAll('slot').map((v) => { const [day, meal_slot] = v.split('|'); return { day, meal_slot }; });
    if (!slots.length) return;
    run(async () => {
      const body = {slots};
      if (ctx.data.planning_week != null) {
        body.week = ctx.data.planning_week;
        body.share_offer = true;
        body.share_dining = true;
      }
      patch(await session.put(`/api/v1/lock-ins/${lockInId}/availability`, body));
      await ctx.refreshJourney();
    });
  });

  root.querySelectorAll('.confirm-slot').forEach((btn) => btn.addEventListener('click', () => run(async () => {
    const body = {day:btn.dataset.day, meal_slot:btn.dataset.meal, cycle:ctx.data.cycle, week:ctx.data.planning_week};
    const area = btn.dataset.area || root.querySelector('#proposed-area')?.value;
    if (area) body.neighbourhood = area;
    if (btn.dataset.accept) body.accept_offer = true;
    if (btn.dataset.proposal) body.proposal_id = btn.dataset.proposal;
    const plan = await session.post(`/api/v1/lock-ins/${lockInId}/date-plan`, body);
    if(!plan.time_proposal && plan.restaurant?.mode==='suggest')ctx.showNewPlan?.(plan);
    patch(plan.time_proposal ? plan : {...ctx.data, current_plan_id:plan.id, editable:false});
    await ctx.refreshJourney();
  })));

  root.querySelector('#view-plan')?.addEventListener('click', () => navigateTo('plan'));
}
