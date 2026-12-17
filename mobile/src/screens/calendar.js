import {skeleton} from '../ui/skeleton.js';   // dec3 item 4: skeletons, never a bare "Loading…"
import { slotPicker } from './slotPicker.js';
import * as payCard from '../ui/payCard.js';
import {dietLabel} from '../choiceLabels.js';   // next-fixes item 8
// Date calendar (§2.4). Structured {day, meal_slot} objects throughout, per
// the spec's explicit instruction — never the old web app's "day|meal" form
// string. Every option list (valid_slots, alignment.options.*) comes from
// PlanningCalendar itself, never hardcoded here.

const MEAL_LABELS = { breakfast: 'Breakfast', lunch: 'Lunch', coffee: 'Coffee', dinner: 'Dinner' };

export function render(ctx) {
  const { data, safe } = ctx;
  if (!data) return skeleton('default');
  const { alignment, overlap = [], valid_slots = [], my_slots = [], payment } = data;
  const booking = data.booking;

  // Use the server's journey clock for both real weeks and accelerated rehearsals.
  const clock = ctx.journey?.clock;
  const waitingForSlots = !data.current_plan_id && !(clock?.day === 'Wed' && clock.hour >= 18
    || ['Thu','Fri','Sat','Sun'].includes(clock?.day));
  const preferencesOnly = ctx.preferencesOnly || data.preferences_reviewed === false;
  // payments-verify: date planning opens only when BOTH members have paid their date share.
  const offer = payment?.offer;
  const payLocked = !!offer && !['paid', 'not_required'].includes(offer.state);
  const neighbourhoods = data.date_neighbourhoods;
  return `<section class="intro"><span class="eyebrow">CALENDAR</span><h1>${preferencesOnly?"Date preferences":"Confirm Date"}</h1><p>${waitingForSlots?"Weekend slots open Wednesday at 18:00. You can save date preferences now.":preferencesOnly?"Review your neighbourhoods, budget, diet and cuisines before choosing availability.":"Set preferences, select slots, then confirm an overlap."}</p></section>

    <details class="card" ${preferencesOnly || alignment.my_missing.length ? 'open' : ''}><summary><strong>${alignment.my_missing.length ? 'Date preferences' : '<i class="icon-slot" data-icon="check" aria-hidden="true"></i> Date preferences saved'}</strong></summary>
      ${alignment.my_missing.length ? `<p class="warn">Still needed: ${alignment.my_missing.map(safe).join(', ')}</p>` : ''}
      ${alignment.partner_missing.length ? `<p class="hint">Waiting on your match for: ${alignment.partner_missing.map(safe).join(', ')}</p>` : ''}
      <form id="alignment-form"><fieldset ${!data.editable ? 'disabled' : ''}>
        <div class="field"><label>Diet</label>
          <select name="diet">${alignment.options.diet.map((d) => `<option value="${safe(d)}" ${d === alignment.mine.diet ? 'selected' : ''}>${safe(dietLabel(d))}</option>`).join('')}</select>
        </div>
        <div class="field"><label>Budget</label><div class="chips">${alignment.options.budget.map((b) => `<label class="checkbox-row"><input type="checkbox" name="budget" value="${safe(b)}" ${asArray(alignment.mine.budget).includes(b) ? 'checked' : ''}> ${safe(b)}</label>`).join('')}</div></div>
        <div class="field"><label>Cuisine</label><div class="chips">${alignment.options.cuisine.map((c) => `<label class="checkbox-row"><input type="checkbox" name="cuisine" value="${safe(c)}" ${asArray(alignment.mine.cuisine).includes(c) ? 'checked' : ''}> ${safe(c)}</label>`).join('')}</div></div>
        ${neighbourhoods?.options?.length ? `<fieldset><legend>Date neighbourhoods · up to three</legend><p class="hint">Choose where you are comfortable meeting for this date. These can differ from your usual neighbourhood.</p>${neighbourhoods.options.map(p=>`<label class="checkbox-row"><input type="checkbox" name="date_neighbourhood" value="${safe(p.id)}" ${asArray(neighbourhoods.mine).includes(p.id)?'checked':''}> ${safe(p.name)}</label>`).join('')}</fieldset>`:''}
        <button class="secondary" type="submit">Save preferences</button></fieldset>
      </form>
    </details>

    ${booking ? `<section class="card"><h2>Where to meet · choose up to 3 areas</h2><p role="status">${safe(waitingForSlots && booking.state==='no_slot_overlap' ? 'Choose areas where you would like to meet.' : booking.message)}</p><p class="hint">These areas apply to all your selected time slots.</p>
      ${booking.market ? `<p class="hint">${safe(booking.market.city)} · Restaurant search will use shared neighbourhoods, within 1–3 km.</p>` : ''}
      ${booking.editable && booking.neighbourhoods.length && !neighbourhoods?.options?.length ? `<form id="neighbourhood-form"><div class="chips">${booking.neighbourhoods.map(p => `<label class="checkbox-row"><input type="checkbox" name="neighbourhood" value="${safe(p.id)}" ${booking.mine.includes(p.id) ? 'checked' : ''}> ${safe(p.name)}</label>`).join('')}</div><p class="hint">Save the areas you are comfortable meeting in. Only shared choices are shown to your match.</p><button class="secondary" type="submit">Save neighbourhoods</button></form>` : ''}
      ${booking.shared_neighbourhoods?.length ? `<p>Shared areas: ${booking.neighbourhoods.filter(p => booking.shared_neighbourhoods.includes(p.id)).map(p => safe(p.name)).join(', ')}</p>` : ''}
      ${booking.snapshot ? `<p>${booking.snapshot.neighbourhoods.map(p => safe(p.name)).join(', ')} · ${booking.snapshot.cuisines.map(safe).join(', ')} · ${booking.snapshot.budget_bands.map(safe).join(', ')}</p>` : ''}
      <p class="hint">This saves your date preferences. It does not reserve a table or collect a restaurant deposit.</p></section>` : ''}

    ${!waitingForSlots && payLocked ? payCard.render(offer, safe, {id: 'date-pay', title: 'Plan your date'}) : ''}
    ${waitingForSlots ? '' : preferencesOnly ? `<p class="hint">Preferences saved here carry into your date calendar. You can edit them until the date is confirmed.</p>${data.preferences_reviewed ? '<button id="choose-availability" class="primary" type="button">Next: choose availability <i class="icon-slot" data-icon="forward" aria-hidden="true"></i></button>' : ''}` : `<section class="card">
      <h2>${my_slots.length ? '<i class="icon-slot" data-icon="check" aria-hidden="true"></i> Your availability saved' : 'Your weekend availability'}</h2>
      <p class="hint">${data.partner_submitted ? 'Your match has submitted theirs too.' : "Waiting on your match to submit theirs."}</p>
      <form id="availability-form">
        ${payLocked ? `<p class="hint" role="status">${offer.state === 'waiting_for_match' ? 'You have paid. Choosing times opens as soon as your match pays their share.' : 'Choosing times opens once you have both paid for this date.'}</p>` : ''}
        ${slotPicker(valid_slots, my_slots, safe, !data.editable || payLocked)}
        <button class="secondary" type="submit" ${!data.editable || payLocked ? 'disabled' : ''}>Save availability</button>
      </form>
    </section>

    ${data.current_plan_id ? `<section class="card guidance"><p>A time is already set.</p><button id="view-plan" class="primary" type="button">View date plan <i class="icon-slot" data-icon="forward" aria-hidden="true"></i></button></section>`
      : data.editable && overlap.length ? `<section class="card"><h2>You're both free</h2>${data.manual_restaurants ? '<p class="hint">Restaurant availability first. Either of you can confirm for both.</p>' : ''}${overlap.map((s) => `<div class="slot"><span>${safe(s.day)} · ${safe(MEAL_LABELS[s.meal_slot] || s.meal_slot)}${s.recommended ? ' · Restaurant options' : ''}</span><button class="primary confirm-slot" data-day="${safe(s.day)}" data-meal="${safe(s.meal_slot)}" type="button" ${booking && !booking.ready ? 'disabled' : ''} style="width:auto;margin:0;">Confirm</button></div>`).join('')}</section>`
      : `<section class="card"><p class="hint">No overlap yet — once you've both submitted availability, matching times show up here.</p></section>`}
    `} `;
}

function asArray(v) { return Array.isArray(v) ? v : v ? [v] : []; }

export function bind(root, ctx) {
  const { session, run, patch, navigateTo } = ctx;
  const lockInId = encodeURIComponent(ctx.data.lock_in_id);
  root.querySelector('#choose-availability')?.addEventListener('click',()=>navigateTo('calendar'));
  payCard.bind(root, {open: () => navigateTo('pay', {product: 'date_mechanics', reference: ctx.data.lock_in_id, returnTo: 'calendar'}), openPolicy: () => ctx.payments?.openPolicy?.()});
  const dateAreas=root.querySelectorAll('[name="date_neighbourhood"]');
  const limitDateAreas=()=>{const count=[...dateAreas].filter(i=>i.checked).length;dateAreas.forEach(i=>{i.disabled=!ctx.data.editable||!i.checked&&count>=3;});};
  dateAreas.forEach(i=>i.addEventListener('change',limitDateAreas));limitDateAreas();
  const areas = root.querySelectorAll('input[name="neighbourhood"]');
  const limitAreas = () => {
    const selected = [...areas].filter(input => input.checked).length;
    areas.forEach(input => { input.disabled = !input.checked && selected >= 3; });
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
    run(async () => {
      const form = new FormData(e.target);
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

  root.querySelector('#availability-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    run(async () => {
      const form = new FormData(e.target);
      const slots = form.getAll('slot').map((v) => { const [day, meal_slot] = v.split('|'); return { day, meal_slot }; });
      patch(await session.put(`/api/v1/lock-ins/${lockInId}/availability`, { slots }));
      await ctx.refreshJourney();
    });
  });

  root.querySelectorAll('.confirm-slot').forEach((btn) => btn.addEventListener('click', () => run(async () => {
    await session.post(`/api/v1/lock-ins/${lockInId}/date-plan`, { day: btn.dataset.day, meal_slot: btn.dataset.meal, cycle: ctx.data.cycle });
    patch(await session.get(`/api/v1/lock-ins/${lockInId}/calendar`));
    await ctx.refreshJourney();
  })));

  root.querySelector('#view-plan')?.addEventListener('click', () => navigateTo('plan'));
}
