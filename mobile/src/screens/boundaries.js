import {skeleton} from '../ui/skeleton.js';   // dec3 item 4: skeletons, never a bare "Loading…"
// Own-profile expectations; server visibility rules remain authoritative.
export async function load(session) {return session.get('/api/v1/profile/chemistry');}
export const labels={physical_boundary:'How would you like to be greeted?',intimacy_pace:'Your comfortable pace',intimacy_importance:'How important is physical intimacy to you?',intimacy_notes:'Anything else about your boundaries?',health_openness:'Openness to discussing sexual health and contraception',intimacy_goals:'What does intimacy mean to you?',vibes_to_keep_alive:'What would you like to keep alive together?',love_language:'How do you show affection?',communication_preference:'How do you prefer to communicate?',appreciation_style:'What helps you feel appreciated?'};
export function render({data:d,safe:s,journey}) {
 if(!d)return skeleton('default');
 const after=journey?.milestones?.some(k=>['first_date','relationship'].includes(k));
 const keys=after?(d.entry_keys||[]):['physical_boundary'];
 const visible=keys.filter(k=>!['intimacy_pace','intimacy_importance','intimacy_notes','health_openness'].includes(k)||d.pacing?.visible?.includes(k));
 return `<h1>Boundaries &amp; expectations</h1><p>Your preferences are not permission. You can change your mind. Write “Prefer not to discuss yet” where appropriate.</p>${visible.map(k=>{
   const saved=d.answers?.[k]||'', value=d._drafts?.[k]??saved;
   const status=d._saving===k?'Saving…':d._failed===k?'Could not save. Try again.':value!==saved?'Unsaved':saved?'✓ Answer saved':'';
   return `<section class="card"><form id="answer-${s(k)}" data-entry="${s(k)}">
     <label>${s(labels[k]||k)}${d.options?.[k]?`<select name="value" required><option value="">Choose…</option>${d.options[k].map(v=>`<option value="${s(v)}" ${value===v?'selected':''}>${s(v.replaceAll('_',' ').replaceAll('-',' '))}</option>`).join('')}</select>`:`<textarea name="value" maxlength="4000" required>${s(value)}</textarea>`}</label>
     <p role="status" class="hint"><strong data-answer-status class="${status.startsWith('✓')?'bgv-badge good':''}">${status}</strong></p>
     <button class="secondary">${d._failed===k?'Retry':'Save answer'}</button></form></section>`;
 }).join('')}${after&&!d.pacing?.health_open?`<p>Health discussion opens after pace and its reflection interval. ${journey?.async_rehearsal?.enabled?'In the beta, both partners can complete the test reflection in the Relationship conversation.':s(d.pacing?.hours_until_health??24)+' hours remain.'}</p>`:''}`;
}

export function bind(root,ctx){
 const d=ctx.data;
 if(!d||ctx.busy)return;
 root.querySelectorAll('[data-entry]').forEach(f=>{
   const key=f.dataset.entry, input=f.elements.namedItem('value');
   if(ctx.params?.focusKey===key&&!d._focused){
     d._focused=true;
     requestAnimationFrame(()=>{if(f.isConnected){input.focus({preventScroll:true});f.scrollIntoView({block:'center'});}});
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
   input.addEventListener('input',changed);
   input.addEventListener('change',changed);
   f.addEventListener('submit',e=>{
     e.preventDefault();
     const value=input.value.trim();
     if(!value){input.focus();return;}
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
