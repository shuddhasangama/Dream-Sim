import {icon} from '../icons.js';
import {labels as boundaryLabels} from './boundaries.js';
import {skeleton} from '../ui/skeleton.js';   // dec3 item 4: skeletons, never a bare "Loading…"
import * as payCard from '../ui/payCard.js';
import { pairContext } from './pairContext.js';
import {relationshipSteps} from '../ui/relationshipSteps.js';
import {confirmAction} from '../ui/confirmSheet.js';
export function nextStep(d) {
 if(!d.gate)return 'Start your conversation.';
 if(d.gate.status!=='open')return 'Return Home for your next step.';
 if(d.proposal&&!d.proposal.accepted)return d.proposal.mine?'Waiting for your partner to review the topics.':'Review your partner’s topics.';
 if(!d.asked?.length&&!d.my_questions_submitted)return 'Choose up to three topics.';
 if((d.asked||[]).some(q=>!d.my_answers?.[q.key]))return 'Answer the open questions below.';
 if(!d.report?.complete)return 'Your answers are saved. Waiting for your partner.';
 if(d.reflection?.test_mode&&!d.reflection.my_ready)return 'Review your answers, then finish reflection.';
 if(!d.may_confirm)return 'Waiting for both partners to finish reflection.';
 if(!d.gate.my_confirmed)return 'Choose whether to move to Relationship.';
 if(!d.gate.partner_confirmed)return 'Waiting for your partner’s choice.';
 if(!d.my_prerequisites?.met)return 'Complete the missing profile details below.';
 if(!d.gate.my_exclusivity_ack)return 'Acknowledge exclusivity below.';
 if(d.payment?.state==='waiting_for_match')return 'Your share is paid. Waiting for your match to pay.';
 if(d.payment&&!['paid','already_paid','not_required'].includes(d.payment.state))return 'Check your relationship entry payment below.';
 if(!d.gate.my_entry_complete)return 'Read and sign your relationship agreement.';
 if(!d.partner_prerequisites_met||!d.gate.partner_entry_complete||!d.gate.partner_exclusivity_ack)return 'Your steps are done. Waiting for your partner.';
 return 'You are both ready. Select Enter Relationship.';
}
export function checklist(pre,s){
 const items=[];
 const group=(title,key,missing,total)=>{
   if(!missing.length)return '';
   return `<h3>${title} · ${total-missing.length} of ${total}</h3>${missing.map(field=>{
     const label=boundaryLabels[field]||field[0].toUpperCase()+field.slice(1).replaceAll('_',' ');
     const pace=pre.pacing;
     if(key==='boundaries' && pace && [...(pace.follows_pace||[]),'health_openness'].includes(field) && !pace.visible?.includes(field))
       return `<p>${s(label)} · ${pace.has_pace?`Available after reflection (${s(String(pace.hours_until_health??24))} hours remaining)`:'Save your comfortable pace first'}</p>`;
     const attrs=`data-profile="${key}" data-field="${s(field)}"`;
     items.push(attrs);
     return `<button class="text-button" ${attrs}>${s(label)}</button>`;
   }).join('')}`;
 };
 const list=group('Vision','vision',pre.vision_met?[]:['vision'],1)
   +group('Stats','stats',pre.stats_missing||[],pre.stats_total||3)
   +group('Review boundaries','boundaries',pre.chemistry_missing||[],pre.boundaries_total||Object.keys(boundaryLabels).length);
 return list+(items.length?`<button class="secondary" ${items[0]}>Complete profile</button>`:'');
}

function topicList(d,s){
 const pending=d.proposal, asked=d.asked||[];
 if(pending&&!d._change){
  return `<h2>${pending.mine?'Your suggestions':'Your partner’s suggestions'}</h2>
   <ol>${asked.map(q=>`<li class="clause">${s(q.prompt)}</li>`).join('')}</ol>
   ${pending.mine?'<p>Waiting for your partner to review these topics.</p>':'<button class="primary" data-gate="accept-topics">Agree and answer</button>'}
   <button class="secondary" data-local="change">Suggest a change</button>`;
 }
 const custom=asked.find(q=>q.key.startsWith('custom_'));
 const options=(d.questions||[]).filter(q=>q.kind==='choice'||q.key==='exclusivity_check');
 return `<h2>Choose your topics</h2><p>Choose up to three questions for both of you to answer.</p>
 <form id="gate-ask">${options.map(q=>`<label class="checkbox-row clause">
  <input type="checkbox" name="question" value="${s(q.key)}" ${asked.some(a=>a.key===q.key)?'checked':''}>
  <span>${q.label?`<strong>${s(q.label)}</strong><br>`:''}${s(q.text)}</span></label>`).join('')}
  <label>Your own question (optional)<textarea name="custom" maxlength="300">${s(custom?.prompt||'')}</textarea></label>
  <p role="status" id="selected-count"></p><button class="primary">Send topics for review</button>
  ${pending?'<button type="button" class="secondary" data-local="cancel">Cancel changes</button>':''}</form>`;
}
function editor(q,d,s){
 const value=d.my_answers?.[q.key]||'', [choice,...note]=value.split('\n');
 const input=q.options?.length?`<div class="relationship-choices">${q.options.map(o=>`<label>
   <input required type="radio" name="value" value="${s(o)}" ${choice===o?'checked':''}>${s(o.replaceAll('_',' '))}</label>`).join('')}</div>
   ${q.kind==='choice'?`<label>Note (optional)<textarea name="note" maxlength="3970">${s(note.join('\n'))}</textarea></label>`:''}`
   :`<label>Your answer<textarea name="value" required maxlength="4000">${s(value)}</textarea></label>`;
 return `<form data-answer="${s(q.key)}">${input}
   <label class="checkbox-row"><input type="checkbox" name="share" ${d.my_sharing?.[q.key]?'checked':''}>
   ${d.proposal?'Share my answer and note if we both opt in':'Share my answer once we both answer'}</label>
   <button class="primary">Save answer</button>${value?'<button type="button" class="text-button" data-local="cancel">Cancel edit</button>':''}</form>`;
}
function answers(d,s,editing,locked){
 return d.asked.map(q=>{
  const value=d.my_answers?.[q.key], partner=d.partner_answers?.[q.key];
  const fmt=v=>s(q.kind==='scale'?v.replaceAll('_',' '):v);
  const other=partner?fmt(partner):d.partner_answered?.includes(q.key)?'Private':'Waiting';
  return `<article class="clause"><h3>${s(q.prompt)}</h3>${editing===q.key?editor(q,d,s):value?
   `<div class="relationship-comparison"><div><strong>You</strong><p>${fmt(value)}</p></div>
   <div><strong>Your partner</strong><p>${other}</p></div></div>
   <span class="bgv-badge good">${icon('check',{size:16})} Saved${d.my_sharing?.[q.key]?'':' privately'}</span>
   ${!locked&&!editing?`<button type="button" data-edit="${s(q.key)}" class="text-button">Edit</button>`:''}`:'<p>To answer</p>'}</article>`;
 }).join('');
}
export function render(ctx) {
 const {data:d,safe:s}=ctx;
 if(!d)return skeleton('default');
 const g=d.gate, pre=d.my_prerequisites||{}, questions=d.asked||[];
 const refresh='<button class="text-button" type="button" id="gate-refresh">Refresh progress</button>';
 const page=(step,body)=>relationshipSteps(step)+
  `<details class="card guidance"><summary>How this works</summary><p>Agree on up to three topics and answer separately. Review your boundaries during the 12-hour pause. If you both choose exclusivity, each person pays, signs and completes a live face check.</p></details>
  <section class="card relationship-review">${body}</section>${g?.status==='open'?refresh+pairContext(ctx):''}`;
 if(!g)return page(0,'<h2>Relationship conversation</h2><button class="primary" data-gate="raise">Start the conversation</button>');
 if(g.status!=='open')return page(g.status==='progressed'?3:0,(g.status==='progressed'?
   '<h2>You’re in a relationship</h2><p>You both signed and completed your face checks.</p>':'<h2>Conversation closed</h2>')+
   '<button class="primary" data-nav="dashboard">Return home</button>');
 const decline='<button class="text-button" data-gate="decline">Stay in Dating</button>';
 if(!questions.length||d.proposal&&!d.proposal.accepted)return page(0,topicList(d,s)+decline);
 const locked=g.my_confirmed||g.partner_confirmed;
 const missing=questions.filter(q=>!d.my_answers?.[q.key]);
 const editing=locked?null:d._edit||missing[0]?.key;
 const compare=answers(d,s,editing,locked);
 if(editing||!d.report?.complete)return page(0,`<h2>Your answers · ${questions.length-missing.length} of ${questions.length}</h2>
  ${d.proposal?'<p>Answers stay private unless you both answer and opt in.</p>':'<p>Continue with the questions already saved here.</p>'}
  ${d.report?.complete?'<p>Changing an answer or its visibility restarts the 12-hour pause.</p>':''}
  ${compare}${!editing?'<p role="status">Waiting for your partner’s answers.</p>':''}${decline}`);
 const review=`<details ${!d.may_confirm?'open':''}><summary>Review your conversation</summary>${compare}
  ${locked?'':'<p>Changing an answer or its visibility restarts the 12-hour pause.</p>'}</details>`;
 const boundaries='<button class="secondary" data-profile="boundaries">Review boundaries</button>';
 if(!pre.met)return page(1,`<h2>Your conversation</h2>${compare}
   ${locked?'':'<p>Editing an answer restarts the 12-hour pause.</p>'}
   <h2>Complete your profile</h2>${checklist(pre,s)}${decline}`);
 if(!d.may_confirm){
  const r=d.reflection||{};
  return page(1,`<h2>Time to reflect</h2><p>${r.started?`${s(String(r.remaining))} hours left before you can confirm.`:s(r.note||'Take 12 hours to review your conversation.')}</p>
   ${r.test_mode?r.my_ready?'<p>Waiting for your partner to finish reflection.</p>':'<button class="primary" data-gate="reflection-ready">Finish reflection (test)</button>':''}
   ${review}${boundaries}${decline}`);
 }
 if(!g.my_confirmed||!g.my_exclusivity_ack){
  const mismatch=d.analysis?.must_resolve?.some(item=>item.question_key==='exclusivity_check');
  return page(1,`<h2>Ready to be exclusive?</h2>${review}${boundaries}
    ${mismatch?'<p>Discuss your different expectations about exclusivity and update your answers before continuing.</p>':
    `<form id="confirm-entry"><label class="checkbox-row"><input type="checkbox" required>I agree to an exclusive relationship with my partner.</label>
    <p>Once either person confirms, conversation answers are locked.</p>
    <button class="primary">${g.my_confirmed?'Acknowledge exclusivity':'Move to Relationship'}</button></form>`}${decline}`);
 }
 if(!g.partner_confirmed||!g.partner_exclusivity_ack||!d.partner_prerequisites_met)
  return page(1,`<h2>You’ve confirmed</h2><p>Waiting for your partner to finish their review.</p>${review}${decline}`);
 if(d.payment&&!['paid','already_paid','not_required'].includes(d.payment.state))
  return page(2,`<p>Each person pays separately. The playbook opens once both payments are confirmed.</p>${payCard.render(d.payment,s,{id:'entry-pay',title:'Relationship entry'})}${review}`);
 const ready=g.my_entry_complete&&g.partner_entry_complete;
 return page(ready?3:2,`<h2>Your agreement</h2><p>You · ${g.my_entry_complete?'Complete':'To complete'}</p>
  <p>Your partner · ${g.partner_entry_complete?'Complete':'Waiting'}</p>
  ${ready?'<button class="primary" data-gate="enter-relationship">Enter Relationship</button>':g.my_entry_complete?'<p>Your steps are complete. Waiting for your partner.</p>':''}
  <button class="${g.my_entry_complete?'secondary':'primary'}" id="entry-agreement">${g.my_entry_complete?'Review signed agreement':'Read and sign agreement'}</button>${review}`);
}

export function bind(root,ctx){
 const d=ctx.data,base=`/api/v1/lock-ins/${encodeURIComponent(d.lock_in_id)}/gate`;
 const update=async result=>{
   if(ctx.isCurrent&&!ctx.isCurrent())return;
   ctx.patch(result.advanced?{...d,gate:{...d.gate,status:'progressed'}}:result);
   await ctx.refreshJourney().catch(()=>{});
 };
 const act=(action,body={})=>ctx.run(async()=>update(await ctx.session.post(`${base}/${action}`,{
   ...(action==='raise'?{}:{round:d.gate.round}),...body
 })));
 const local=fields=>ctx.run(()=>ctx.patch({...d,_edit:null,_change:false,...fields}));
 root.querySelectorAll('form').forEach(form=>form.addEventListener('input',()=>{
   const refresh=root.querySelector('#gate-refresh');
   if(refresh)refresh.disabled=true;
 }));
 root.querySelector('#gate-refresh')?.addEventListener('click',()=>ctx.run(async()=>update(await ctx.session.get(base))));
 root.querySelectorAll('[data-edit]').forEach(b=>b.addEventListener('click',()=>local({_edit:b.dataset.edit})));
 root.querySelectorAll('[data-local]').forEach(b=>b.addEventListener('click',()=>local({_change:b.dataset.local==='change'})));
 root.querySelectorAll('[data-gate]').forEach(b=>b.addEventListener('click',async()=>{
   const action=b.dataset.gate;
   if(action==='decline'&&!await confirmAction({title:'Stay in Dating?',body:'This closes the relationship conversation for both of you.',confirm:'Stay in Dating',cancel:'Keep discussing'}))return;
   if(!ctx.isCurrent||ctx.isCurrent())act(action,action==='accept-topics'?{proposal_id:d.proposal.id}:{});
 }));
 const ask=root.querySelector('#gate-ask');
 if(ask){
  const count=()=>{
   const f=new FormData(ask), n=f.getAll('question').length+Number(!!f.get('custom').trim());
   ask.querySelector('#selected-count').textContent=n>3?'Choose at most three, including your own question.':n+' of 3 selected';
   ask.querySelector('.primary').disabled=n<1||n>3||ctx.busy;
  };
  ask.addEventListener('input',count);
  count();
  ask.addEventListener('submit',e=>{
   e.preventDefault();
   const f=new FormData(ask),custom=f.get('custom').trim();
   act('propose-topics',{proposal_id:d.proposal?.id??null,question_keys:f.getAll('question'),...(custom?{custom_question:custom}:{})});
  });
 }
 root.querySelector('#confirm-entry')?.addEventListener('submit',e=>{
  e.preventDefault();
  act(d.gate.my_confirmed?'exclusivity-ack':'confirm',{acknowledged:true});
 });
 root.querySelector('[data-answer]')?.addEventListener('submit',e=>{
  e.preventDefault();
  const f=new FormData(e.target), value=f.get('value')?.trim(), note=f.get('note')?.trim();
  if(!value)return;
  act('answer',{question_key:e.target.dataset.answer,value:note?value+'\n'+note:value,share_with_partner:f.has('share')});
 });
 payCard.bind(root,{open:()=>ctx.navigateTo('pay',{product:'relationship_entry',reference:d.lock_in_id,returnTo:'gate'}),openPolicy:()=>ctx.payments?.openPolicy?.()});
 root.querySelector('#entry-agreement')?.addEventListener('click',()=>ctx.navigateTo('ceremony',{lockInId:d.lock_in_id,kind:'relationship_entry',returnTo:'gate'}));
 root.querySelectorAll('[data-profile]').forEach(b=>b.addEventListener('click',()=>ctx.navigateTo(b.dataset.profile,{focusKey:b.dataset.field,returnTo:'gate'})));
}
