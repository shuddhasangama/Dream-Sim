import {relationshipSteps} from '../ui/relationshipSteps.js';
import {finishChoice} from './guruSharing.js';
import {datePlaybook, bindDatePlaybook} from '../datePlaybook.js';
import {skeleton} from '../ui/skeleton.js';   // dec3 item 4: skeletons, never a bare "Loading…"
import { pairContext } from './pairContext.js';
import { panel as identityPanel, bindPanel as bindIdentity } from './identity.js';
import * as faceMatch from '../faceMatch.js';
// Agreement ceremony (§2.4): playbook → sign → face, order-enforced. No
// journey/status surface exists for this screen (its path always needs a
// specific plan id), so it defines its own load() — main.js's loadScreen()
// calls this instead of the generic surface lookup.
//
// The client only ever offers the ONE action matching `data.step` — never a
// picker of "which step to do" — so there is no path through this UI that
// submits a step out of order, on top of the server's own validation.

const STEP_ORDER = ['playbook', 'sign', 'face', 'done'];

// The one action this screen will ever offer for a given server-reported
// step — null once done, since there's nothing left to advance. Exported so
// the step-order guarantee ("never offer a step other than the current
// one") is testable without a DOM: render() below never branches on
// anything but this same `data.step`, so there is structurally no path to
// showing two steps' forms at once, let alone the wrong one.
export function legalAction(step) {
  return STEP_ORDER.includes(step) && step !== 'done' ? step : null;
}

export function agreementPath(params) {
 if(params.coupleId)return `/api/v1/couples/${encodeURIComponent(params.coupleId)}/checkpoints/${encodeURIComponent(params.source)}`;
 return params.lockInId ? `/api/v1/lock-ins/${encodeURIComponent(params.lockInId)}/agreements/${encodeURIComponent(params.kind)}` : `/api/v1/date-plans/${encodeURIComponent(params.planId)}/agreement`;
}
export async function load(session, params) {
  return session.get(agreementPath(params));
}

export function render(ctx) {
  const { data, safe } = ctx;
  if (!data) return skeleton('default');
  const dateCopy = data.plan_id && data.clauses?.length && (data.complete || ['playbook','done'].includes(data.step))
    ? datePlaybook(data) : '';
  const review=data.kind==='relationship_entry' && data.conversation?.length && ['playbook','sign'].includes(data.step)
    ? `<details class="card" ${data.step==='playbook'?'open':''} style="overflow-wrap:anywhere"><summary>Your relationship conversation</summary>
      ${data.conversation.map(q=>{
        const answer=(who,value)=>{
          const text=q.kind==='scale'?String(value).replaceAll('_',' '):String(value);
          const body=`<p style="white-space:pre-wrap">${safe(text)}</p>`;
          return text.length>180?`<details><summary>${who} · Read answer</summary>${body}</details>`
            :`<p>${who} · ${safe(text)}</p>`;
        };
        return `<div class="clause"><strong>${safe(q.question)}</strong>${answer('You',q.mine??'Unanswered')}${answer('Your match',q.partner??(q.answered?'Private':'Waiting for answer'))}</div>`;
      }).join('')}</details>` : '';
  const stepIndex = STEP_ORDER.indexOf(data.step);
  const track = data.kind==='relationship_entry'?relationshipSteps(2):`<div class="step-track">${STEP_ORDER.map((s, i) => `<div class="step-node ${i < stepIndex || data.complete ? 'done' : i === stepIndex ? 'current' : ''}">${safe(s)}</div>`).join('')}</div>`;

  if (data.complete || data.step === 'done') {
    return `<section class="intro"><span class="eyebrow">AGREEMENT</span><h1>All set</h1></section>${pairContext(ctx)}${track}
      <section class="card guidance"><p>${data.partner_complete ? '<i class="icon-slot" data-icon="check" aria-hidden="true"></i> Both partners have completed this agreement.' : '<i class="icon-slot" data-icon="check" aria-hidden="true"></i> Your steps are complete. Waiting for your partner.'}</p>
      <details><summary>Read your signed playbook</summary>${dateCopy || (data.clauses||[]).map(c=>`<p>${safe(typeof c==='string'?c:c.text||[c.title,c.body].filter(Boolean).join(' — '))}</p>`).join('')}</details>
      ${data.signature_receipt ? `<p>Signed on ${safe(data.signature_receipt.signed_at_utc)}. Your signature and agreed terms are recorded.</p>` : ''}
      ${ctx.params?.coupleId ? `<button id="advance-stage" class="primary" ${data.partner_complete?'':'disabled'}>Continue to ${safe(data.to_stage)}</button>` : ''}
      ${ctx.params?.returnTo==='guru' ? `<p>${safe(data.shareNotice||'Return to Guru to review your sharing choices.')}</p>` : ''}
      <button id="to-debrief" class="primary" type="button">${ctx.params?.returnTo==='guru'?'Return to Guru':'Return to your journey'} <i class="icon-slot" data-icon="forward" aria-hidden="true"></i></button></section>`;
  }
  if (data.step === 'playbook') {
    return `<section class="intro"><span class="eyebrow">AGREEMENT · 1 of 3</span><h1>Rules of engagement</h1></section>${pairContext(ctx)}${track}${review}
      <section class="card">${dateCopy || (data.clauses || []).map((c) => `<div class="clause">${safe(typeof c === 'string' ? c : c.text || c.label || c.term || [c.title,c.body].filter(Boolean).join(' — '))}</div>`).join('') || '<p class="hint">Nothing further to review — continue when ready.</p>'}</section>
      <button id="do-playbook" class="primary" type="button">I've read this <i class="icon-slot" data-icon="forward" aria-hidden="true"></i></button>`;
  }
  if (data.step === 'sign') {
    return `<section class="intro"><span class="eyebrow">AGREEMENT · 2 of 3</span><h1>Sign</h1></section>${pairContext(ctx)}${track}${review}
      <section class="card"><form id="sign-form">
        <p>Typing your name and selecting Sign records your agreement to these terms, with the current date and time. This is an electronic acknowledgement, not a certificate-based digital signature.</p>
        <div class="field"><label for="signed_name">Your name</label><input id="signed_name" name="signed_name" required maxlength="160"></div>
        ${(data.acknowledgements || []).map((a) => `<label class="checkbox-row"><input type="checkbox" name="ack" value="${safe(a.key)}" required> ${safe(a.label)}</label><p class="hint" style="margin:-6px 0 10px 26px;">${safe(a.term)}</p>`).join('')}
        <button class="primary" type="submit">Sign</button>
      </form></section>`;
  }
  if (data.step === 'face') {
    const live = data.identity?.live_check;
    if (live) return `<section class="intro"><span class="eyebrow">AGREEMENT · 3 of 3</span><h1>Confirm it’s you</h1></section>${pairContext(ctx)}${track}
      <p>Your signature is saved. This Signzy ${live.sandbox === false ? 'live' : 'test'} check applies only to this ${ctx.params?.kind==='contact_share'?'contact-sharing agreement':ctx.params?.kind==='relationship_entry'?'relationship agreement':'date'}.</p>
      ${faceMatch.render(live,safe)}
      ${live.state==='matched' ? '<button id="finish-live" class="primary">Finish agreement</button>' : ''}
      ${live.state==='pending' ? '<p id="live-wait" role="status">Checking again shortly…</p>' : ''}`;
    if (data.identity?.enabled) return `<section class="intro"><span class="eyebrow">AGREEMENT · 3 of 3</span><h1>Identity check</h1></section>${pairContext(ctx)}${track}
      ${identityPanel(data.identity,safe)}
      ${data.identity.agreement_match ? (data.identity.agreement_match.state === 'matched' ? '<button id="do-face" class="primary" type="button">Finish agreement</button>' : '<p>Your signature is saved.</p>') : (data.identity.verified || data.identity.can_complete) ? `<p>${data.identity.test_approved?'Use your test-approved capture':'Use your valid identity check'} for this agreement. This does not capture a new photo or rerun BGV.</p><button id="do-face" class="primary" type="button">Complete this agreement’s identity step</button>` : '<p>Your signature is saved. Return here once your identity check is approved.</p>'}`;
    return `<section class="intro"><span class="eyebrow">AGREEMENT · 3 of 3</span><h1>Verify it's you</h1></section>${pairContext(ctx)}${track}
      <section class="card"><p>${data.face_simulation_available ? "This is a beta simulation — it doesn't run a real biometric check." : 'Verification is not available in this build yet.'}</p>
      <button id="do-face" class="primary" type="button" ${data.face_simulation_available ? '' : 'disabled'}>Verify <i class="icon-slot" data-icon="forward" aria-hidden="true"></i></button></section>`;
  }
  return `<section class="intro"><h1>Agreement</h1></section>${pairContext(ctx)}${track}`;
}

export async function checkLive(ctx, retrieve=false) {
  const base = agreementPath(ctx.params);
  let fresh = await ctx.session.get(base);
  const live = fresh.identity?.live_check;
  if (retrieve && fresh.step==='face' && live?.can_complete && live.session_id) {
    await ctx.session.post(base+'/liveness/complete', {session_id:live.session_id});
    fresh = await ctx.session.get(base);
  }
  if (fresh.step==='face' && fresh.identity?.live_check?.state==='matched') {
    fresh = await ctx.session.post(base+'/steps', {step:'face'});
    await ctx.refreshJourney().catch(()=>{});
  } else if (ctx.params.planId && (fresh.complete || fresh.step==='done')) {
    await ctx.refreshJourney();
  }
  if (ctx.isCurrent && !ctx.isCurrent()) return;
  fresh=await finishChoice(ctx,fresh);
  if (ctx.isCurrent && !ctx.isCurrent()) return;
  ctx.patch(fresh);
  if (ctx.params.planId && (fresh.complete || fresh.step==='done')) ctx.returnToPlan?.();
  return fresh;
}

export function bind(root, ctx) {
  const { session, run, patch, params, navigateTo } = ctx;
  const base = agreementPath(params);
  if (ctx.data?.plan_id) bindDatePlaybook(root, ctx);
  const live = ctx.data?.identity?.live_check;
  if (live && ctx.data.step==='face') {
    const active = () => !ctx.isCurrent || ctx.isCurrent();
    faceMatch.bind(root,{session,run:fn=>active() && run(fn)},live,()=>checkLive(ctx),
      ctx.faceBrowser,undefined,base+'/liveness');
    root.querySelector('#finish-live')?.addEventListener('click',()=>run(()=>checkLive(ctx)));
    const waiting = root.querySelector('#live-wait');
    if (waiting && !ctx.busy && !live.provider_paused) setTimeout(()=>{
      if (waiting.isConnected && !document.hidden && active()) run(()=>checkLive(ctx,true));
    },16000);
    return;
  }
  const reload = async () => {
    const fresh=await finishChoice(ctx,await session.get(base));
    if(ctx.isCurrent && !ctx.isCurrent())return;
    patch(fresh);
    await ctx.refreshJourney();
  };
  root.querySelector('#advance-stage')?.addEventListener('click',()=>run(async()=>{await session.post(`${base}/advance`,{});await ctx.refreshJourney();navigateTo('relationship');}));
  const check = ctx.data?.identity?.agreement_match;
  const refreshMatch = async () => {
    const fresh = await session.get(base);
    if (fresh.step === 'face' && fresh.identity?.agreement_match?.state === 'matched') {
      patch(await finishChoice(ctx,await session.post(base+'/steps', {step:'face'})));
      await ctx.refreshJourney();
    } else {
      patch(fresh);
    }
  };
  if(ctx.data?.identity?.enabled) bindIdentity(root,ctx,ctx.data.identity,check ? refreshMatch : reload);
  const compare = root.querySelector('#compare-face');
  if (compare && check?.state === 'ready') {
    const box = compare.elements.compare;
    const submit = compare.querySelector('button');
    box.checked = false;
    box.addEventListener('change', () => { submit.disabled = !box.checked || ctx.busy; });
    compare.addEventListener('submit', e => {
      e.preventDefault();
      if (!box.checked || submit.disabled) return;
      run(async () => {
        const fresh = await session.post(base+'/face-match', {
          consent:true, consent_version:check.consent_version, reference:check.reference,
        });
        patch(fresh);
        if (fresh.identity?.agreement_match?.state === 'matched') await refreshMatch();
      });
    });
  }
  if (check?.state === 'pending' && !ctx.busy) {
    const status = root.querySelector('#compare-progress');
    // Only watch the currently visible agreement. A refresh never repeats a paid request.
    const poll = async () => {
      if (!status?.isConnected || document.hidden) return;
      try {
        const fresh = await session.get(base);
        if (!status.isConnected || document.hidden) return;
        if (fresh.identity?.agreement_match?.state === 'pending') {
          setTimeout(poll, 2500);
        } else {
          run(async () => {
            patch(fresh);
            if (fresh.identity?.agreement_match?.state === 'matched') await refreshMatch();
          });
        }
      } catch {
        if (status.isConnected) status.textContent = 'Could not check the result. Tap Refresh status to try again.';
      }
    };
    setTimeout(poll, 1800);
  }

  root.querySelector('#to-debrief')?.addEventListener('click', () => params.returnTo==='guru' && params.sharingChannel
    ? navigateTo('guru',{sharingChannel:params.sharingChannel,lockInId:params.lockInId})
    : navigateTo(params.returnTo || 'plan'));

  root.querySelector('#do-playbook')?.addEventListener('click', () => run(async () => {
    await session.post(`${base}/steps`, { step: 'playbook', ...(ctx.data.document_sha256 ? {document_sha256:ctx.data.document_sha256} : {}) });
    await reload();
  }));

  root.querySelector('#sign-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    const form = new FormData(e.target);
    const payload = {step: 'sign', signed_name: form.get('signed_name').trim(), acks: form.getAll('ack'),
      ...(ctx.data.document_sha256 ? {document_sha256:ctx.data.document_sha256} : {})};
    run(async () => {
      await session.post(`${base}/steps`, payload);
      await reload();
    });
  });

  root.querySelector('#do-face')?.addEventListener('click', () => run(async () => {
    await session.post(`${base}/steps`, { step: 'face' });
    await reload();
  }));
}
