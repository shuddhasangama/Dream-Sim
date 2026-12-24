// Keep contact fields out of navigation history, screen snapshots and offline data.
import {dayMonth, time, toDate} from '../dates.js';
const names = {invitation:'Invitation', instagram:'Instagram', linkedin:'LinkedIn',
  facebook:'Facebook', phone:'Phone number', whatsapp:'WhatsApp', snapchat:'Snapchat'};
const phone = key => key==='phone' || key==='whatsapp';
const label = day => (toDate(day)?.getUTCDay()===6?'Sat ':'Sun ')+dayMonth(day);
const plan = row => row.when ? `${row.activity} · ${label(row.when.slice(0,10))}, ${time(row.when+'+05:30')} IST` : '';

// A visit holds only an opaque reference. Never resume consent after a restart.
const pending = new WeakMap();
export function rememberChoice(params, key, row) {
  pending.set(params,{key,action:row.other?'accept':'request',revision:row.revision,
    confirmation:row.confirmation,until:Date.now()+15*60*1000});
}
export function forgetChoice(params) { pending.delete(params); }
export async function finishChoice(ctx, fresh) {
  const p=ctx.params, intent=pending.get(p);
  if(!intent || !fresh.complete || p.kind!=='contact_share')return fresh;
  pending.delete(p);
  const fallback={...fresh,shareNotice:'Review your choice in Guru to check its status.'};
  if(!intent.confirmation || Date.now()>intent.until || !ctx.isCurrent())return fallback;
  const path=`/api/v1/lock-ins/${encodeURIComponent(p.lockInId)}/sharing`;
  try {
    const current=await ctx.session.get(path);
    const {key,revision,confirmation,action}=intent;
    const r=current.choices?.[key];
    const connection=ctx.journey?.current_lock_in?.id || ctx.journey?.next_action?.sharing_pair_id;
    if(!ctx.isCurrent() || (ctx.journey && connection!==p.lockInId) || !current.available || !current.signed || !r?.own || r.mine ||
       r.shared || r.limited || r.other!==(action==='accept') || revision!==r.revision ||
       confirmation!==r.confirmation || Date.now()>intent.until)return fallback;
    const result=await ctx.session.post(path,{channel:key,action,reference:revision,confirmation,
      ...(phone(key)?{}:{contact_value:r.own})});
    if(!result.choices?.[key]?.mine)return fallback;
    return {...fresh,shareNotice:names[key]+(result.choices[key].shared?' · Both agreed.':' · Request sent.')};
  } catch { return fallback; }
}

function rows(data, safe) {
  return `<p>Add your details privately. Review each choice before sending. Only your match can change their switch.</p>
   <div class="exchange-grid exchange-legend"><span>Choice</span><span>You</span><span>Match</span></div>`+
   Object.entries(names).map(([key,name])=>{
     const r=data.choices[key], invite=key==='invitation';
     const status=r.shared?'Both agreed':r.mine?'Request sent':r.other?'Your reply':r.limited?'Available next week':
       !phone(key)&&r.own?'Saved privately':'Private';
     const action=r.shared?'Manage':r.mine?'Withdraw':r.other?'Review':invite?'Plan':phone(key)?'Review':r.own?'Edit':'Add';
     const detail=invite?plan(r):r.shared?'Match · '+r.contact:r.own;
     return `<div class="exchange-grid exchange-row ${r.shared?'mutual':r.mine||r.other?'pending':''}">
      <button class="exchange-label" type="button" data-choice="${key}"><b>${name}</b> <u>${action}</u>
       ${detail?`<span>${safe(detail)}</span>`:''}<small>${status}</small></button>
      <button type="button" role="switch" aria-label="Your choice for ${name}" aria-checked="${r.mine}" class="exchange-switch" data-choice="${key}"></button>
      <span class="exchange-switch" role="switch" aria-readonly="true" aria-label="Match choice for ${name}" aria-checked="${r.other}"></span>
     </div>`;
   }).join('');
}

function sheet(data,key,safe) {
  const r=data.choices[key], invite=key==='invitation', social=!invite&&!phone(key);
  const action=(what,label,kind='secondary')=>`<button type="button" class="${kind}" data-do="${what}">${label}</button>`;
  const share=r.other?'accept':'request';
  let title,content='',buttons='';
  if(r.mine) {
    title=r.shared?(invite?'Cancel this invitation?':'Stop sharing?'):'Withdraw this request?';
    content=`<p>${safe(invite?plan(r):names[key]+' · '+r.own)}</p><p>${r.shared&&!invite?
      'This hides both details in DhaShu. It cannot erase what someone already saw or saved.':'This removes your yes for this choice only.'}</p>`;
    buttons=action('withdraw',r.shared?(invite?'Cancel invitation':'Stop sharing'):'Withdraw request','primary');
  } else if(invite) {
    title=r.other?'Accept this invitation?':'Invite your match';
    content=r.other?`<p>${safe(plan(r))}</p>`:`<label>Activity<select name="activity">${data.activities.map(a=>`<option>${safe(a)}</option>`).join('')}</select></label>
      <div class="exchange-when"><label>Day<select name="day">${data.days.map(day=>`<option value="${safe(day)}">${safe(label(day))}</option>`).join('')}</select></label>
      <label>Time (IST)<input type="time" name="time" required value="17:00"></label></div>
      <p>Your match will see the activity, day and time before deciding.</p>`;
    content+='<p>This covers only this outing. It does not share contact details or create a booking.</p>';
    if(!r.limited) buttons=action(share,r.other?'Accept invitation':'Send invitation','primary');
  } else {
    title=social?'Your '+names[key]+' profile':key==='phone'?'Exchange phone numbers?':'Connect on WhatsApp?';
    const field=['facebook','linkedin'].includes(key)?'profile ID':'username';
    content=`<p>${r.other?'Your match has requested this exchange. ':''}Both of you must agree before either of you sees the other’s details.</p>`;
    if(social) {
      content+=`<label>Your ${names[key]} ${field}<input name="handle" type="text" required maxlength="65" placeholder="${field==='username'?'@username':'Profile ID'}" autocomplete="off" autocapitalize="none" spellcheck="false"></label>
        <p>Enter just your ${field}. Saving privately sends nothing.</p>`;
    } else {
      content+=r.own?`<p>Your verified number <strong>${safe(r.own)}</strong></p>`:'<p>You need a verified phone number to use this choice.</p>';
      if(key==='whatsapp') content+='<p>WhatsApp reveals your phone number. Continue only if this is your WhatsApp number.</p>';
    }
    if(!r.limited && (social||r.own)) {
      if(data.signed) buttons=action(share,r.other?'Agree and share':'Send request','primary');
      else {
        content+=`<p>Complete your contact-sharing agreement once for this match. ${social?'Save your profile privately first to keep your entry. ':''}Signing alone shares nothing.</p>`;
        buttons=action('agreement','Review contact-sharing agreement');
        if(r.confirmation && r.own){
          content+=`<p>Choose the next action to complete it automatically after verification for this match only.</p>`;
          buttons=action('confirm-agreement',r.other?'Verify and accept '+names[key]+' sharing':'Verify and send '+names[key]+' request','primary')+buttons;
        }
      }
    }
    if(social) buttons+=action('save','Save privately');
  }
  if(r.limited) content='<p>You can make one request per choice each week. Try again next week.</p>'+(social?content:'');
  if(r.other&&!r.mine) buttons+=action('decline','Not now');
  return `<h2 id="exchange-title">${title}</h2>${content}<div role="alert"></div>${buttons}${action('back','Go back','text-button')}`;
}

export function bindSharing(guide,ctx) {
  const panel=guide.querySelector('#guide-sharing'), area=panel.querySelector('[data-pair]');
  if(!area||!ctx.session||ctx.busy) return;
  const lid=area.dataset.pair, path=`/api/v1/lock-ins/${encodeURIComponent(lid)}/sharing`;
  const box=area.querySelector('[data-exchanges]'), result=area.querySelector('[data-result]');
  const update=area.querySelector('[data-update]'), active=()=>panel.isConnected && panel.open && !document.hidden && (!ctx.isCurrent||ctx.isCurrent());
  let data, revision=0, timer, dialog;
  const heading=panel.querySelector('.guide-heading');
  function pending(fresh) {
    heading.querySelector('[data-count]')?.remove();
    if(!fresh?.available)return;
    const count=Object.values(fresh.choices).filter(c=>c.other&&!c.mine).length;
    if(count)heading.querySelector('small').insertAdjacentHTML('beforebegin',' <em data-count>'+count+' to review</em>');
  }
  let focus=ctx.params?.lockInId===lid && Object.hasOwn(names,ctx.params?.sharingChannel)
    ? ctx.params.sharingChannel:null;
  if(focus)panel.open=true;
  if(!panel.open && !document.hidden){
    ctx.session.get(path).then(fresh=>{
      if(!revision && panel.isConnected && !document.hidden)pending(fresh);
    }).catch(()=>{}); // Opening the panel retries and shows an actionable error.
  }
  function clear() {
    ++revision;
    clearTimeout(timer);
    data=null;
    dialog?.close();
    box.replaceChildren();
    result.textContent='';
    update.disabled=false;
  }
  async function sync(body) {
    if(!active())return;
    const seq=++revision;
    clearTimeout(timer);
    update.disabled=true;
    if(!data)result.textContent='Checking your choices…';
    try {
      const fresh=await (body?ctx.session.post(path,body):ctx.session.get(path));
      if(!active()||seq!==revision)return;
      pending(fresh);
      if(!fresh.available){clear(); result.textContent='Sharing is unavailable for this match.';return;}
      if(!body && dialog?.open) {
        const key=dialog.dataset.channel;
        if(data.choices[key].revision!==fresh.choices[key].revision || data.signed!==fresh.signed) dialog.close();
      }
      if(JSON.stringify(fresh)!==JSON.stringify(data))box.innerHTML=rows(fresh,ctx.safe);
      data=fresh;
      if(focus){
        const button=box.querySelector(`[role=switch][data-choice="${focus}"]`);
        button?.focus({preventScroll:true});
        button?.scrollIntoView({block:'center'});
        focus=null;
      }
      if(body)dialog?.close();
      result.textContent=body?({save:'Saved privately.',request:'Sent to your match.',accept:'You both agreed.',decline:'Kept private.',withdraw:'Your choice was withdrawn.'})[body.action]:'';
      timer=setTimeout(()=>sync(),15000);
    } catch(e) {
      if(seq!==revision||!active())return;
      const msg=e.status && e.status<500 ? e.message : 'Unable to check sharing. Refresh choices and try again.';
      if(body && e.status===400 && dialog?.open){
        dialog.querySelector('[role=alert]').textContent=msg;
        dialog.querySelectorAll('button').forEach(b=>b.disabled=false);
      }else{
        clear();
        result.textContent=msg;
      }
    } finally {if(seq===revision) update.disabled=false;}
  }
  function review(key) {
    if(!data||dialog?.open)return;
    const r=data.choices[key];
    dialog=document.createElement('dialog');
    dialog.className='exchange-sheet';
    dialog.setAttribute('aria-labelledby','exchange-title');
    dialog.dataset.channel=key;
    dialog.innerHTML=sheet(data,key,ctx.safe);
    const input=dialog.querySelector('[name=handle]');
    if(input) input.value=r.own||'';
    const current=dialog;
    current.addEventListener('close',()=>current.remove(),{once:true});
    current.addEventListener('click',ev=>{
      const choice=ev.target.closest('[data-do]')?.dataset.do;
      if(!choice||!active())return;
      if(choice==='back'){current.close();return;}
      if(choice==='agreement'||choice==='confirm-agreement'){
        if(input && input.value.trim()!==(r.own||'')){
          current.querySelector('[role=alert]').textContent='Save your changes privately or undo them before continuing.';
          return;
        }
        current.close();
        const params={lockInId:lid,kind:'contact_share',returnTo:'guru',sharingChannel:key};
        if(choice==='confirm-agreement')rememberChoice(params,key,r);
        ctx.navigateTo('ceremony',params);
        return;
      }
      const payload={channel:key,action:choice,reference:r.revision};
      if(input && ['save','request','accept'].includes(choice)){
        if(!input.reportValidity())return;
        payload.contact_value=input.value.trim();
      }
      if(key==='invitation'&&choice==='request'){
        const time=current.querySelector('[name=time]');
        if(!time.reportValidity())return;
        payload.activity=current.querySelector('[name=activity]').value;
        payload.when=current.querySelector('[name=day]').value+'T'+time.value;
      }
      current.querySelectorAll('button').forEach(b=>b.disabled=true);
      sync(payload);
    });
    area.append(current);
    current.showModal();
  }
  box.addEventListener('click',e=>{const key=e.target.closest('[data-choice]')?.dataset.choice;if(key)review(key);});
  update.addEventListener('click',()=>sync());
  panel.addEventListener('toggle',()=>panel.open?sync():clear());
  // Keep private values out of a suspended view. Recheck eligibility on return.
  const observer=new MutationObserver(()=>{
    if(panel.isConnected)return;
    clear();
    observer.disconnect();
    document.removeEventListener('visibilitychange',visibility);
  });
  const visibility=()=>{if(document.hidden){pending(null);clear();}else sync();};
  observer.observe(document.body,{childList:true,subtree:true});
  document.addEventListener('visibilitychange',visibility);
  if(panel.open)sync();
}
