import * as plans from '../signupVision.js';
import * as leaveGuard from '../leaveGuard.js';
import {visionCompletion} from './home.js';   // dec3: the same rule as Home's Vision ring
import {statusChip} from '../ui/chip.js';
import {skeleton} from '../ui/skeleton.js';   // dec3 item 4: skeletons, never a bare "Loading…"
import {pageExplainer} from '../explainers.js';   // dec3 item 1a
import * as planRows from '../ui/planRows.js';   // vis-vision: same plan rows as signup
import {progressBar} from '../ui/limitChoice.js';   // dec3 phone fixes D: the shared form kit
import {formValues} from '../ui/form.js';   // 4 Dec: a missing form is empty, never a crash
// Vision & Evolution (§2.6, round3-fixes-spec.md §7). `goals` are the real,
// current pillars (Intimacy / Travel together / Kids / Cohabitate) and their
// sub-selections; `pillar_options` is where every pillar's fixed sub-selection
// list comes from — never hardcoded here — and `detail_explanation` is the
// spec's own copy. All validation (Intimacy mandatory, two pillars minimum,
// Kids/Cohabitate need a sub-selection, Naturally needs Physical) lives on the
// server; this screen only offers choices and shows the server's own refusal.
//
// Add Detail (§7.2) is additive only: a pillar or sub-selection not already
// present. Declare a Change (§7.3) adds and/or removes sub-selections within
// one existing pillar, needs disclosure, and is only open while Reality Check
// is (`rc_open`) — when it is not, the reason is shown instead of a silently
// disabled form.

export function label(key) { return key.charAt(0).toUpperCase() + key.slice(1).replace(/_/g, ' '); }

const stanceOf = (goal) => (Array.isArray(goal?.stance) ? goal.stance : goal?.stance ? [goal.stance] : []);

export function render(ctx) {
  const { data, safe } = ctx;
  if (!data) return skeleton('default');
  const { goals = [], element_keys = [], pillar_options = {}, detail_explanation = '', rc_open = false, changes = [] } = data;
  const byKey = new Map(goals.map((g) => [g.key, g]));
  const error = data._error ? `<p class="warn q-error" role="alert">${safe(data._error)}</p>` : '';
  const saved = data._saved ? '<p class="save-note is-saved" role="status">Saved.</p>' : '';

  // Owner decision (2026-11-25): "Add detail" and "Declare a change" exist only
  // for items that HAVE detail, read from the server's pillar_options (today:
  // Intimacy). A pillar with no detailed choices (Kids, Cohabitate, Travel
  // together) gets neither action, and a panel is not rendered at all when no
  // item has detail.
  const hasDetail = (k) => (pillar_options[k] || []).length > 0;
  const detailKeys = element_keys.filter(hasDetail);
  const addable = detailKeys.flatMap((k) => {
    const held = byKey.has(k) ? stanceOf(byKey.get(k)) : [];
    return pillar_options[k].filter((o) => !held.includes(o)).map((o) => ({ pillar: k, sub: o }));
  });
  const changeable = goals.filter((g) => hasDetail(g.key));
  // dec3 (owner, 3 Dec: no dead buttons): an action is shown only when it can be used. "Add detail" only
  // when there is something to add; "Declare a change" only while Reality Check is open. Outside it, one
  // plain line says when changes open (no locked form, no disabled button).
  const fixed=data.schema_version===2 && ['grow','two','explore'].includes(data.template_key);
  const showAdd = !fixed && addable.length > 0, showChange = !fixed && changeable.length > 0 && !!rc_open;
  const changeLater = changeable.length > 0 && !rc_open;

  // dec3 phone fixes D (owner, 3 Dec): the Vision screen uses the same section cards as Stats: a titled card per
  // part with a helper line and its own count, the overall bar (Home's Vision ring rule), chips for every choice.
  const done = visionCompletion(data);
  const addDetail=showAdd ? `<details class="card form-section vision-editor" data-vision-panel="add" ${ctx.onboarding || data._panels?.add ? 'open' : ''}><summary class="form-section-head"><span class="form-section-title">Add detail</span><span class="form-section-count">${addable.length} to add</span></summary>
    <p class="hint">A pillar or choice you haven't set yet. This only ever adds — it never removes anything.</p>
    ${addable.length ? `<form id="detail-form">
      <div class="field field-cell"><label for="detail-choice" class="q-label">What to add</label>
        <select id="detail-choice" name="choice">${addable.map((a) => `<option value="${safe(a.pillar)}|${safe(a.sub)}">${safe(a.sub ? `${a.pillar} — ${a.sub}` : a.pillar)}</option>`).join('')}</select></div>
      <button class="primary" type="submit">Add</button>
    </form>` : '<p class="hint">Everything on offer is already part of your Vision.</p>'}</details>` : '';
  const history=changes.length ? `<section class="card form-section vision-section"><div class="form-section-head"><h2 class="form-section-title">History</h2><span class="form-section-count">${changes.length} ${changes.length === 1 ? 'change' : 'changes'}</span></div>${changes.map((c) => `<div class="clause">${safe(label(c.element_key))}: ${safe(c.from_value)} → ${safe(c.to_value)}</div>`).join('')}</section>` : '';
  if(ctx.homeReview){
    const draft=data._signupVision||plans.savedDraft(data);
    const body=plans.render({data:{...data,_signupVision:draft},safe,home:true,readOnly:!rc_open});
    return `${body}${saved}
      ${rc_open?`<button id="declare-plan" type="button" class="primary" ${data._signupDirty?'':'disabled'}>Declare a change</button>`:draft.plan==='custom'?addDetail:''}
      ${history}`;
  }
  return `<section class="intro"><span class="eyebrow">VISION</span><h1>Where you're headed</h1></section>
    ${pageExplainer('vision', safe)}

    <section class="card form-section vision-section" aria-labelledby="vision-yours-title"><div class="form-section-head"><span class="form-eyebrow">Your plan</span><h2 class="form-section-title" id="vision-yours-title">Your Vision</h2><span class="form-section-count">${safe(`${goals.length} ${goals.length === 1 ? 'pillar' : 'pillars'}`)}</span></div>
    <div class="chips vision-chips">${goals.map((g) => `<span class="vision-chip">${safe(g.key)}${g.key==='Intimacy'&&stanceOf(g).length ? ' · ' + safe(stanceOf(g).join(', ')) : ''}</span>`).join('') || '<p class="hint">Nothing chosen yet.</p>'}</div>
    ${detail_explanation ? `<p class="form-info">${safe(detail_explanation)}</p>` : ''}</section>
    ${ctx.onboarding ? `    <section class="card form-section vision-section"><h2 class="form-section-title">${safe(plans.planLabel(data) || 'Choose your starting point')}</h2>
      <p>Templates set your pillars. Review the choices before saving. These preferences never imply consent to an activity.</p>
      <form id="vision-template-form">
      ${planRows.render({selected: data._plan || data.template_key || 'custom', safe, attr: 'data-vision-plan', label: 'Starting point'})}
      <input type="hidden" name="template" value="${safe(data._plan || data.template_key || 'custom')}">
      <div id="template-preview"></div><label id="optional-travel" hidden><input type="checkbox" name="travel"> Travel together (optional)</label>
      <div id="custom-pillars" hidden>
      ${element_keys.map(k=>`<fieldset><legend><label><input type="checkbox" name="pillar" value="${safe(k)}" ${byKey.has(k)?'checked':''}> ${safe(k)}</label></legend>${(pillar_options[k]||[]).map(o=>`<label class="chip-option"><input type="checkbox" data-pillar-choice="${safe(k)}" value="${safe(o)}" ${stanceOf(byKey.get(k)||{}).includes(o)?'checked':''}> ${safe(o)}</label>`).join('')}</fieldset>`).join('')}
      <label class="field-cell">Future children<select name="kids_intent">${[['undecided','Undecided'],['open','Open to children'],['want','Want children'],['no','Do not want additional children']].map(([k,l])=>`<option value="${k}" ${data.kids_intent===k?'selected':''}>${l}</option>`).join('')}</select></label></div>
      <button class="primary" type="submit">Save Vision</button></form>
    </section>` : `<section class="card form-section vision-section"><div class="form-section-head"><span class="form-eyebrow">Current choices</span><h2 class="form-section-title">${safe(plans.planLabel(data) || 'Your current Vision')}</h2></div>${data.template_key ? planRows.render({selected: data.template_key, safe, attr: 'data-vision-plan', readOnly: true, label: 'Your plan'}) : ''}<p>Current choices.${showAdd && showChange ? ' Use Add detail or Declare a change below.' : showAdd ? ' Use Add detail below.' : showChange ? ' Use Declare a change below.' : ''}</p><fieldset disabled class="chip-wrap vision-held">${element_keys.map(k=>`<label class="chip-option${byKey.has(k)?' is-selected':''}"><input type="checkbox" ${byKey.has(k)?'checked':''}>${safe(k)}${k==='Intimacy'&&byKey.has(k)?' · '+safe(stanceOf(byKey.get(k)).join(', ')):''}</label>`).join('')}</fieldset></section>`}

    ${addDetail}

    ${changeLater ? `<p class="hint vision-change-later" id="vision-change-later"><i class="icon-slot" data-icon="clock" aria-hidden="true"></i> You can declare a change to your Vision during Reality Check, Sunday 9pm to Monday 11am.</p>` : ''}
    ${showChange ? `<details class="card form-section vision-editor" data-vision-panel="change" ${ctx.onboarding || data._panels?.change ? 'open' : ''}><summary class="form-section-head"><span class="form-section-title">Declare a change</span></summary>
    <p class="hint">A genuine change of mind within a pillar — adding or removing a choice. It must be disclosed to your partner and can't be made silently.</p>
    ${rc_open ? '' : '<p class="warn">Locked right now: changes can only be declared while Reality Check is open (Sunday 9pm to Monday 11am).</p>'}
    ${changeable.length ? `<form id="change-form">
      <div class="field field-cell"><label for="change-pillar" class="q-label">Pillar</label>
        <select id="change-pillar" name="pillar" ${rc_open ? '' : 'disabled'}>${changeable.map((g) => `<option value="${safe(g.key)}">${safe(g.key)}</option>`).join('')}</select></div>
      ${changeable.map((g) => `<fieldset class="change-options chip-wrap" data-pillar="${safe(g.key)}" ${g.key === changeable[0].key ? '' : 'hidden'}>
        ${(pillar_options[g.key] || []).map((o) => {
          const held = stanceOf(g).includes(o);
          const locked = held && o === 'Emotional' && data.template_key !== 'custom';   // optional on Custom (2026-11-28)
          return `<label class="chip-option"><input type="checkbox" name="${held ? 'remove' : 'add'}" value="${safe(o)}" ${rc_open&&!locked ? '' : 'disabled'}> ${locked?'Required:':held ? 'Remove' : 'Add'} ${safe(o)}</label>`;
        }).join('')}</fieldset>`).join('')}
      <label class="checkbox-row vision-disclosed"><input type="checkbox" name="disclosed_to_partner" required ${rc_open ? '' : 'disabled'}> I've disclosed this to my match</label>
      <button class="secondary" type="submit" ${rc_open ? '' : 'disabled'}>Declare change</button>
    </form>` : '<p class="hint">No pillar with choices to change yet.</p>'}
    </details>` : ''}${error}${saved}
    ${history}`;
}

async function reload(session) { return session.get('/api/v1/profile/vision'); }

export function bind(root, ctx) {
  const { session, run, data } = ctx;
  const patch = next=>ctx.patch({...next,_panels:data._panels});
  root.querySelectorAll('[data-vision-panel]').forEach(panel=>panel.addEventListener('toggle',()=>{
    data._panels={...data._panels,[panel.dataset.visionPanel]:panel.open};
  }));
  if(ctx.homeReview && data.rc_open){
    const active={...data,_signupVision:data._signupVision||plans.savedDraft(data)};
    leaveGuard.arm(()=>!!data._signupDirty);
    plans.bind(root,{...ctx,data:active});
    root.querySelector('#declare-plan')?.addEventListener('click',()=>run(async()=>{
      if(!active._signupDirty)return;
      try {
        const saved=await plans.save(session,active,true);
        leaveGuard.disarm();
        patch({...saved,_saved:true});
      } catch(err){patch({...active,_saved:false,_error:err.message});}
    }));
    return;
  }
  const templateForm=root.querySelector('#vision-template-form');
  const showTemplate=()=>{
    const item=(data.presets||[]).find(p=>p.key===templateForm.elements.template.value);
    root.querySelector('#optional-travel').hidden=!['grow','two'].includes(item?.key);
    root.querySelector('#custom-pillars').hidden=item?.key!=='custom';
    root.querySelector('#template-preview').textContent=item?.choices ? Object.entries(item.choices).map(([k,v])=>k+(v.length?': '+v.join(', '):'')).join(' · ') : 'Customise your pillars below.';
  };
  // vis-vision: choosing a plan row updates the hidden template value and the rows' markers.
  root.querySelectorAll('[data-vision-plan]:not([disabled])').forEach(row=>row.addEventListener('click',()=>{
    if(!templateForm)return;
    templateForm.elements.template.value=row.dataset.visionPlan;data._plan=row.dataset.visionPlan;
    root.querySelectorAll('[data-vision-plan]').forEach(b=>{const on=b===row;b.setAttribute('aria-pressed',String(on));b.classList.toggle('is-selected',on);b.parentElement?.classList.toggle('is-selected',on);});
    showTemplate();
  }));
  if(templateForm) showTemplate();
  templateForm?.addEventListener('submit',e=>{e.preventDefault();run(async()=>{
    const form=formValues(templateForm), pillars={};
    for(const k of form.getAll('pillar')) pillars[k]=[...templateForm.querySelectorAll('[data-pillar-choice]')].filter(el=>el.dataset.pillarChoice===k&&el.checked).map(el=>el.value);
    try { patch({...await session.put('/api/v1/profile/vision/template',{template:form.get('template'),pillars,kids_intent:form.get('kids_intent'),travel:form.has('travel')}),_saved:true}); }
    catch(e){patch({...data,_error:e.message,_saved:false});}
  });});

  root.querySelector('#detail-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    run(async () => {
      const [pillar, sub] = new FormData(e.target).get('choice').split('|');
      try {
        await session.post('/api/v1/profile/vision/details', { request_id: crypto.randomUUID(), pillar, ...(sub ? { sub_selection: sub } : {}) });
      } catch (err) {
        patch({ ...data, _saved: false, _error: err.message });
        return;
      }
      patch({ ...(await reload(session)), _saved: true });
    });
  });

  const pillarSelect = root.querySelector('#change-pillar');
  pillarSelect?.addEventListener('change', () => {
    root.querySelectorAll('.change-options').forEach((f) => { f.hidden = f.dataset.pillar !== pillarSelect.value; });
  });

  root.querySelector('#change-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    run(async () => {
      const form = new FormData(e.target);
      const pillar = form.get('pillar');
      const scope = e.target.querySelector(`.change-options[data-pillar="${pillar}"]`);
      const pick = (name) => [...scope.querySelectorAll(`input[name="${name}"]:checked`)].map((i) => i.value);
      try {
        await session.post('/api/v1/profile/vision/changes', {
          request_id: crypto.randomUUID(), pillar, add: pick('add'), remove: pick('remove'),
          disclosed_to_partner: form.has('disclosed_to_partner'),
        });
      } catch (err) {
        patch({ ...data, _saved: false, _error: err.message });
        return;
      }
      patch({ ...(await reload(session)), _saved: true });
    });
  });
}
