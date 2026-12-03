import {skeleton} from '../ui/skeleton.js';   // dec3 item 4: skeletons, never a bare "Loading…"
import * as payCard from '../ui/payCard.js';
// Relationship overview and shared agreement entry for later checkpoints.

export function render(ctx) {
  const { data, safe } = ctx;
  if (!data) return skeleton('default');
  const couple = data.couple;
  return `<section class="intro"><span class="eyebrow">Relationship</span><h1>Stage: ${safe(couple?.stage || 'relationship')}</h1>
    <p class="lede">Together since ${safe(couple?.start_date || 'this week')}. ROAD — your routine, obligations, availability and dates — is set once here and carries forward.</p></section>
    <section class="card guru-card"><div class="guru-avatar">G</div><div>Set up ROAD when you're ready. It's a one-time setup, not a weekly form — you can revisit it any time, but nothing here is forced.</div>
    <button id="open-road" class="primary" type="button" style="width:auto;padding:10px 16px;margin-top:12px;">Open ROAD <i class="icon-slot" data-icon="forward" aria-hidden="true"></i></button></section>
    <section class="card"><h2>Ending things</h2><p class="hint">If the relationship is not working, you can end it with a guided, private process.</p><button id="open-exit" class="text-button" type="button">End the relationship</button></section>
    ${data.next_stage && data.payment && !['paid','not_required'].includes(data.payment.state) ? payCard.render(data.payment, safe, {id: 'checkpoint-pay', title: data.next_stage === 'engaged' ? 'Engaged' : 'Married'}) : ''}
    ${data.next_stage ? `<section class="card"><h2>Next stage</h2><p>When you both choose to, review the agreement for ${safe(data.next_stage)}.</p><button id="open-checkpoint" class="secondary" ${data.payment && !['paid','not_required'].includes(data.payment.state) ? 'disabled' : ''}>Review next-stage agreement</button>${data.payment && !['paid','not_required'].includes(data.payment.state) ? '<p class="hint">Opens once you have both paid.</p>' : ''}</section>` : ''}`;
}

export function bind(root, ctx) {
  const { data, navigateTo } = ctx;
  payCard.bind(root,{open:()=>navigateTo('pay',{product:'engagement_marriage',reference:data.couple.id,returnTo:'relationship'}),openPolicy:()=>ctx.payments?.openPolicy?.()});
  root.querySelector('#open-checkpoint')?.addEventListener('click',()=>navigateTo('ceremony',{coupleId:data.couple.id,source:data.couple.stage,returnTo:'relationship'}));
  root.querySelector('#open-road')?.addEventListener('click', () => navigateTo('road', { coupleId: data.couple.id }));
  // e2e-flow A.3: the exit flow existed only on the server; this is the way in from the app.
  root.querySelector('#open-exit')?.addEventListener('click', () => navigateTo('exit', { coupleId: data.couple.id, stage: data.couple.stage || 'relationship' }));
}
