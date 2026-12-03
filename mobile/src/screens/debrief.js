import {skeleton} from '../ui/skeleton.js';   // dec3 item 4: skeletons, never a bare "Loading…"
import {confirmAction} from '../ui/confirmSheet.js';
// Date feedback (§2.5). Flag/decision options come from DateDebrief's own
// green_flag_options/red_flag_options/decision_options — never a hardcoded
// list. flagsValid() is the one bit of this screen worth unit-testing on
// its own (at least two green flags, up to two red).

export function flagsValid(green, red) {
  return Array.isArray(green) && green.length >= 2 && green.length <= 20 && Array.isArray(red) && red.length <= 2;
}

const DECISION_COPY = {
  continue: { label: 'Another date together', warn: null },
  relationship: { label: 'Move to Relationship', warn: null },
  pass: { label: 'Pass', warn: "One No is Enough — this ends things and releases you both immediately, no explanation owed." },
};

export function render(ctx) {
  const { data, safe } = ctx;
  if (!data) return skeleton('default');
  const f = data.my_feedback;
  if(data.next_step) {
    const step=data.next_step;
    return `<section class="intro"><span class="eyebrow">GURU · NEXT STEP</span><h1>${step.needs_response?'Choose your next step':'Waiting for your partner'}</h1></section>
      <section class="card"><p><strong>Date completed</strong></p><p>${safe(step.message)}</p>
      <p>Your original choices are saved. Another date needs agreement; there is no deadline.</p>
      ${step.my_response==='discuss'?'<p>Discussion selected. This does not accept another date. You can take time and return here.</p>':''}
      <div class="action-row">${step.options.map(value=>`<button type="button" class="secondary" data-next-step="${value}">${{continue:'Yes, another date',discuss:'Discuss with Guru',end:'End this pairing'}[value]}</button>`).join('')}</div>
      <p class="hint">Ending this pairing releases both of you.</p></section>`;
  }
  const needsFlags = !flagsValid(f.green_flags, f.red_flags);

  if (!data.feedback_open && !f.decision) {
    return `<section class="intro"><span class="eyebrow">DEBRIEF</span><h1>Not open yet</h1></section><section class="card"><p>Feedback opens ${safe(data.opens_at)}.</p></section>`;
  }
  if (needsFlags) {
    return `<section class="intro"><span class="eyebrow">DEBRIEF</span><h1>How did it go?</h1><p>Guru · Save what you noticed, then choose your next step.</p></section>
      <section class="card"><form id="flags-form">
        <div class="field"><label>Pick at least 2 green flags</label><div class="flag-grid" data-max="20">${(data.green_flag_options || []).map((g) => `<button type="button" class="flag" data-group="green" data-value="${safe(g)}">${safe(g)}</button>`).join('')}</div></div>
        <div class="field"><label>Up to 2 red flags — optional</label><div class="flag-grid red" data-max="2">${(data.red_flag_options || []).map((r) => `<button type="button" class="flag" data-group="red" data-value="${safe(r)}">${safe(r)}</button>`).join('')}</div></div>
        ${['green','red'].map(group => `<div class="field"><label for="custom-${group}">Add a ${group} flag</label><input id="custom-${group}" maxlength="16" placeholder="Up to 16 characters"><button type="button" class="secondary" data-add-flag="${group}">Add</button></div>`).join('')}
        <label class="checkbox-row"><input type="checkbox" name="share_feedback"> Share these green and red flags with my match through Guru (optional)</label>
        <label class="checkbox-row"><input type="checkbox" name="together_photo"> We took a selfie together</label>
        <label class="checkbox-row"><input type="checkbox" name="bill_photo"> We photographed the bill</label>
        <button class="primary" type="submit" disabled>Save feedback</button>
      </form></section>`;
  }
  if (!f.decision) {
    return `<section class="intro"><span class="eyebrow">DEBRIEF</span><h1>What's next?</h1></section>
      <section class="card"><p>Feedback saved. Now, what's next?</p>
        <p class="hint">Another date together keeps you in Dating with this partner. Move to Relationship requests the next stage; both partners must choose it and complete any required relationship steps. If your choices differ, Guru helps you agree on what happens next.</p>
        <form id="decision-form">
          <textarea name="reason" maxlength="2000" placeholder="Optional — only used if you pass"></textarea>
          <div class="action-row" style="flex-wrap:wrap;">
            ${(data.decision_options || []).map((d) => `<button type="submit" name="decision" value="${safe(d)}" class="${d === 'pass' ? 'secondary' : d === 'relationship' ? 'primary' : 'secondary'}">${safe(DECISION_COPY[d]?.label || d)}</button>`).join('')}
          </div>
          <p class="warn">${safe(DECISION_COPY.pass.warn)}</p>
        </form></section>`;
  }
  return `<section class="intro"><span class="eyebrow">DEBRIEF</span><h1>Saved</h1></section>
    <section class="card"><p>You said: ${safe(DECISION_COPY[f.decision]?.label || f.decision)}. ${data.partner_submitted ? '' : 'Waiting on your match.'}</p>
    ${data.resolution !== 'pending' ? `<p class="hint">Result: ${safe(data.resolution.replaceAll('_', ' '))}</p>` : ''}</section>`;
}

export function bind(root, ctx) {
  const { session, run, patch, refreshJourney } = ctx;
  const planId = encodeURIComponent(ctx.data.plan_id);

  // ui-ux 8: ending a pairing is asked on the shared confirm sheet, before anything is sent.
  root.querySelectorAll('[data-next-step]').forEach(button=>button.addEventListener('click',async()=>{
    const choice=button.dataset.nextStep;
    if(choice==='end' && !(await confirmAction({title:'End this pairing?',body:'You and your match will both be told, and this date cycle closes.',confirm:'End pairing',cancel:'Keep pairing',danger:true}))) return;
    run(async()=>{
      patch(await session.post(`/api/v1/date-plans/${planId}/feedback/next-step`,{choice}));
      await refreshJourney();
      if(choice==='discuss') ctx.navigateTo('guru');
    });
  }));

  const picked = { green: new Set(), red: new Set() };
  const submitBtn = root.querySelector('#flags-form button[type="submit"]');
  const syncEnabled = () => { if (submitBtn) submitBtn.disabled = !flagsValid([...picked.green], [...picked.red]); };
  const bindFlag = (btn) => btn.addEventListener('click', () => {
    const group = picked[btn.dataset.group];
    const max = Number(btn.closest('.flag-grid').dataset.max);
    if (group.has(btn.dataset.value)) { group.delete(btn.dataset.value); btn.classList.remove('picked'); }
    else if (group.size < max) { group.add(btn.dataset.value); btn.classList.add('picked'); if (btn.dataset.group === 'red') btn.classList.add('red'); }
    syncEnabled();
  });
  root.querySelectorAll('.flag').forEach(bindFlag);
  root.querySelectorAll('[data-add-flag]').forEach(btn => btn.addEventListener('click', () => {
    const group = btn.dataset.addFlag;
    const input = root.querySelector(`#custom-${group}`);
    const value = input.value.trim();
    const grid = root.querySelector(group === 'red' ? '.flag-grid.red' : '.flag-grid');
    if (!value || [...value].length > 16 || picked[group].size >= Number(grid.dataset.max)) return;
    let chip = [...grid.querySelectorAll('.flag')].find(x => x.dataset.value === value);
    if (!chip) {
      chip = document.createElement('button'); chip.type = 'button'; chip.className = 'flag';
      chip.dataset.group = group; chip.dataset.value = value; chip.textContent = value;
      grid.appendChild(chip); bindFlag(chip);
    }
    if (!picked[group].has(value)) chip.click();
    input.value = '';
  }));

  root.querySelector('#flags-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    if (!flagsValid([...picked.green], [...picked.red])) return;
    run(async () => {
      const form = new FormData(e.target);
      patch(await session.put(`/api/v1/date-plans/${planId}/feedback/flags`, {
        green_flags: [...picked.green], red_flags: [...picked.red],
        together_photo: form.has('together_photo'), bill_photo: form.has('bill_photo'), share_feedback: form.has('share_feedback'),
      }));
      await refreshJourney();
    });
  });

  root.querySelector('#decision-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    const decision = e.submitter?.value;
    if (!decision) return;
    run(async () => {
      const reason = new FormData(e.target).get('reason')?.trim() || null;
      patch(await session.post(`/api/v1/date-plans/${planId}/feedback/decision`, { decision, reason: decision === 'pass' ? reason : null }));
      // A mutual "relationship" decision moves journey_state and creates a
      // couple (road-fixes-clock-spec.md §1) — refresh so the new
      // Relationship tab appears immediately, not just after the next
      // unrelated navigation.
      await refreshJourney();
    });
  });
}
