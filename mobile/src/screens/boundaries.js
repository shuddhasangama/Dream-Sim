import {skeleton} from '../ui/skeleton.js';   // dec3 item 4: skeletons, never a bare "Loading…"
// Own-profile expectations; server visibility rules remain authoritative.
export async function load(session) {return session.get('/api/v1/profile/chemistry');}
export const labels={physical_boundary:'How would you like to be greeted?',intimacy_pace:'Your comfortable pace',intimacy_importance:'How important is physical intimacy to you?',intimacy_notes:'Anything else about your boundaries?',health_openness:'Openness to discussing sexual health and contraception',intimacy_goals:'What does intimacy mean to you?',vibes_to_keep_alive:'What would you like to keep alive together?',love_language:'How do you show affection?',communication_preference:'How do you prefer to communicate?',appreciation_style:'What helps you feel appreciated?'};
import {relationshipSteps} from '../ui/relationshipSteps.js';
const groups=[
 ['Greeting & pace',['physical_boundary','intimacy_pace']],
 ['Intimacy & health',['intimacy_importance','intimacy_notes','health_openness']],
 ['Affection & communication',['love_language','communication_preference','appreciation_style']],
 ['Shared goals',['intimacy_goals','vibes_to_keep_alive']]
];
export function render({data:d,safe:s,journey,params}) {
 if(!d)return skeleton('default');
 const entry=params?.returnTo==='gate';
 const after=entry||journey?.milestones?.some(k=>['first_date','relationship'].includes(k));
 const keys=after?(d.entry_keys||[]):['physical_boundary'];
 const visible=keys.filter(k=>!['intimacy_pace','intimacy_importance','intimacy_notes','health_openness'].includes(k)||d.pacing?.visible?.includes(k));
 const form=k=>{
   const saved=d.answers?.[k]||'', value=d._drafts?.[k]??saved;
   const status=d._saving===k?'Saving…':d._failed===k?'Could not save. Try again.':value!==saved?'Unsaved':saved?'✓ Answer saved':'';
   return `<section class="${entry?'clause':'card'}"><form id="answer-${s(k)}" data-entry="${s(k)}">
     ${entry&&k==='health_openness'&&d.options?.[k]?`<fieldset><legend>Are you open to discussing sexual health and contraception?</legend>
       <div class="relationship-choices">${d.options[k].map(v=>`<label><input type="radio" name="value" required value="${s(v)}" ${value===v?'checked':''}>${s(({yes:'Yes',when_relevant:'When relevant',prefer_not_yet:'Prefer not yet'})[v]||v)}</label>`).join('')}</div></fieldset>`:`<label>${s(labels[k]||k)}${d.options?.[k]?`<select name="value" required><option value="">Choose…</option>${d.options[k].map(v=>`<option value="${s(v)}" ${value===v?'selected':''}>${s(v.replaceAll('_',' ').replaceAll('-',' '))}</option>`).join('')}</select>`:`<textarea name="value" maxlength="4000" required>${s(value)}</textarea>`}</label>`}
     <p role="status" class="hint"><strong data-answer-status class="${status.startsWith('✓')?'bgv-badge good':''}">${status}</strong></p>
     <button class="secondary">${d._failed===k?'Retry':'Save answer'}</button></form></section>`;
 };
 const note='<p>Your preferences are not permission. You can change your mind. Write “Prefer not to discuss yet” where appropriate.</p>';
 if(entry){
   const missing=keys.filter(k=>!d.answers?.[k]);
   const focus=d._failed||d._saving||(!d._focused&&params.focusKey)||missing.find(k=>visible.includes(k));
   return relationshipSteps(1)+`<section class="card relationship-review"><h2>Review boundaries</h2>
    <p>${keys.length-missing.length} of ${keys.length} saved</p>${note}
    ${groups.map(([title,fields])=>{
     const list=fields.filter(k=>keys.includes(k));
     if(!list.length)return '';
     return `<details class="clause" ${list.includes(focus)||list.some(k=>d._drafts?.[k]!=null)?'open':''}>
      <summary>${title} · ${list.filter(k=>d.answers?.[k]).length}/${list.length}</summary>
      ${list.filter(k=>visible.includes(k)).map(form).join('')}
      ${list.some(k=>!visible.includes(k))?'<p>Save your comfortable pace first to unlock these questions.</p>':''}</details>`;
    }).join('')}
    <button type="button" class="${missing.length?'secondary':'primary'}" id="back-to-review">Return to conversation</button></section>`;
 }
 return `<h1>Boundaries &amp; expectations</h1>${note}${visible.map(form).join('')}${after&&!d.pacing?.health_open?`<p>Health discussion opens after pace and its reflection interval. ${journey?.async_rehearsal?.enabled?'In the beta, both partners can complete the test reflection in the Relationship conversation.':s(d.pacing?.hours_until_health??24)+' hours remain.'}</p>`:''}`;
}

export function bind(root,ctx){
 const d=ctx.data;
 if(!d||ctx.busy)return;
 root.querySelector('#back-to-review')?.addEventListener('click',()=>ctx.goBack());
 root.querySelectorAll('[data-entry]').forEach(f=>{
   const key=f.dataset.entry, input=f.elements.namedItem('value');
   const focus=()=>f.querySelector('[name=value]').focus({preventScroll:true});
   if(ctx.params?.focusKey===key&&!d._focused){
     d._focused=true;
     requestAnimationFrame(()=>{if(f.isConnected){focus();f.scrollIntoView({block:'center'});}});
   }
   function changed(){
     const saved=d.answers?.[key]||'', dirty=input.value!==saved;
     d._drafts??={};
     if(dirty)d._drafts[key]=input.value;
     else delete d._drafts[key];
     const badge=f.querySelector('[data-answer-status]');
     badge.className=!dirty&&saved?'bgv-badge good':'';
     badge.textContent=dirty?'Unsaved':saved?'✓ Answer saved':'';
     if(d._failed===key){delete d._failed;f.querySelector('button').textContent='Save answer';}
   }
   f.addEventListener('input',changed);
   f.addEventListener('change',changed);
   f.addEventListener('submit',e=>{
     e.preventDefault();
     const value=input.value.trim();
     if(!value){focus();return;}
     changed();
     d._saving=key;
     ctx.run(async()=>{
       let fresh;
       try{
         fresh=await ctx.session.put(`/api/v1/profile/chemistry/entries/${encodeURIComponent(key)}`,{value});
         if(!fresh.answers?.[key])throw new Error('Answer was not confirmed.');
       }catch(error){
         delete d._saving;
         d._failed=key;
         throw error;
       }
       if(ctx.isCurrent&&!ctx.isCurrent())return;
       const drafts={...d._drafts};
       delete drafts[key];
       ctx.patch({...fresh,_drafts:drafts,_focused:true});
       await ctx.refreshJourney().catch(()=>{});
     });
   });
 });
}
