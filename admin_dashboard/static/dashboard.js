'use strict';
const $ = id => document.getElementById(id);
const labels={overview:'Overview',users:'Users',sessions:'Sessions',checks:'Verification & errors',marketing:'Marketing',audit:'Access audit',activities:'Activity review',markets:'City readiness',waitlist:'Waitlist invites',problems:'Problem reports',guru:'Guru',signzy:'Signzy pauses',payments:'Payments',resets:'Verification resets',providers:'Provider status'};
let payFilter={},sessFilter={},userSort='',memberId=null;
let section='overview',page=1,query='',csrf='',busy=false,serial=0,cohort='',cohortLabel='',checkFilter=null,detailId=null,canViewUsers=false;
// Owner icon rule (1 Dec): the admin's copy of DhaShu's own SVG icon set (mobile/src/icons.js, same
// drawings): 24 px grid, 1.8 px round strokes, currentColor only, decorative (aria-hidden). No emoji.
const ICON_PATHS={check:'<path d="M5 12.5l4.2 4.2L19 7"/>',success:'<circle class="f" cx="12" cy="12" r="8.5"/><path class="cut" d="M8 12.3l2.7 2.7L16.2 9.5"/>',warning:'<path class="f" d="M12 3.8L21 19.5H3z"/><path class="cut" d="M12 10v4.2"/><circle cx="12" cy="16.9" r=".6" class="dot cut"/>',no:'<circle class="f" cx="12" cy="12" r="8.5"/><path class="cut" d="M6 18L18 6"/>',todo:'<circle class="f" cx="12" cy="12" r="8.5"/>',pause:'<rect class="f" x="7" y="5.5" width="3.2" height="13" rx="1"/><rect class="f" x="13.8" y="5.5" width="3.2" height="13" rx="1"/>',back:'<path d="M19 12H5.5"/><path d="M11 6.5L5.5 12l5.5 5.5"/>'};
function icon(name){const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');for(const [k,v] of Object.entries({class:'icon icon-'+name,viewBox:'0 0 24 24',width:'18',height:'18',fill:'none',stroke:'currentColor','stroke-width':'1.8','stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true',focusable:'false'}))svg.setAttribute(k,v);svg.innerHTML=ICON_PATHS[name];return svg;}
function iel(tag,name,text,cls){const node=el(tag,undefined,cls);node.append(icon(name),document.createTextNode(' '+text));return node;}
function el(tag,text,cls){const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(cls)node.className=cls;return node;}
function date(value){if(value===null||value===undefined||value==='')return '—';let d;if(typeof value==='number'||/^\d{10}(\.\d+)?$/.test(String(value)))d=new Date(Number(value)*1000);else d=new Date(value);if(Number.isNaN(d.valueOf()))return String(value);return new Intl.DateTimeFormat('en-IN',{timeZone:'Asia/Kolkata',dateStyle:'medium',timeStyle:'short'}).format(d)+' IST';}
function human(key){const names={user_id:'Account',bgv_status:'Verification',auth_enabled:'Login enabled',verified_phone:'Phone verified',last_seen_at:'Last active',created_at:'Created',signup_flow:'Signup flow',account_last_active_at:'Account last active'};return names[key]||key.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase());}
const timeFields=new Set(['sent_at','used_at','created_at','updated_at','occurred_at','signed_in_at','access_expires_at','expires_at','revoked_at','last_seen_at','account_last_active_at','paused_until']);
function userTools(){if(section!=='users'||memberId||query)return;const root=$('report');const form=el('form',undefined,'filters filter-row');const lab=el('label',undefined,'filter-field');lab.append(el('span','Sort'));const s=el('select');
 for(const [v,t] of [['','Newest first'],['active','Recently active'],['oldest','Oldest first'],['account','Account id']]){const o=el('option',t);o.value=v;o.selected=userSort===v;s.append(o);}lab.append(s);form.append(lab);
 s.addEventListener('change',()=>{userSort=s.value;page=1;load();});root.append(form);}
function table(title,rows){const root=$('report');if(title)root.append(el('h2',title));if(!rows.length){root.append(el('p','No records to show.','empty'));return;}
 const wrap=el('div',undefined,'table-wrap'),t=el('table'),thead=el('thead'),tr=el('tr'),keys=Object.keys(rows[0]);for(const k of keys)tr.append(el('th',human(k)));thead.append(tr);t.append(thead);const body=el('tbody');
 for(const row of rows){const r=el('tr');for(const k of keys){const td=el('td'),v=row[k];td.dataset.field=k;let text=v===null||v===undefined?(timeFields.has(k)?'—':'Not recorded'):timeFields.has(k)?(k==='paused_until'&&v===0?'Manual resume required':date(v)):typeof v==='boolean'?(v?'Yes':'No'):String(v);
 if(section==='checks'&&k==='checks'){const b=el('button',text,'quiet');b.addEventListener('click',()=>{checkFilter={operation:row.operation,environment:row.environment,state:row.state};page=1;$('page-title').textContent=row.operation+' · '+row.state;load();});td.append(b);}else if(section==='marketing'&&canViewUsers&&['registrations','users'].includes(k)){const b=el('button',text,'quiet');b.addEventListener('click',()=>openCohort(k==='registrations'?'city:'+row.city:'payment:'+row.mode,k==='registrations'?row.city+' registrations':row.mode+' payments'));td.append(b);}else if(section==='overview'&&k==='accounts'&&v!==null){const filter=row.stage!==undefined?'stage:'+row.stage:{'Vision saved':'vision','Stats saved':'stats','Signup submitted':'submitted'}[row.milestone];if(filter){const b=el('button',text,'quiet');b.addEventListener('click',()=>openCohort(filter,row.stage||row.milestone));td.append(b);}else td.textContent=text;}else if(canViewUsers&&k==='user_id'){const b=el('button',text,'quiet');b.addEventListener('click',()=>detail(text));td.append(b);}else if(k==='status'||k==='state'||k==='bgv_status'){const cls=['verified','matched','Access valid'].includes(text)?'good':['pending','queued','Refresh available'].includes(text)?'warn':'';td.append(el('span',text,'status '+cls));}else td.textContent=text;r.append(td);}body.append(r);}t.append(body);wrap.append(t);root.append(wrap);
}
function fail(error,button){$('report-error').hidden=false;$('report-error').textContent=error.message;if(button)button.disabled=false;}
// prd-waitlist: create an invite (link shown once), optionally text it, and follow its status.
function renderWaitlist(data){const root=$('report');
 root.append(el('p',`Invite codes are single-use and expire after ${data.invite_days} days. The link is shown once; only a hash is kept.`+(data.can_send?' SMS sending is on (MSG91).':' SMS sending is off: copy the link and share it yourself.'),'muted'));
 root.append(el('h2','People waiting'));
 if(!data.entries.length)root.append(el('p','No one is waiting.','empty'));
 for(const entry of data.entries){const card=el('form',undefined,'card');card.append(el('p',`${entry.contact} · ${entry.city} · ${entry.status}`));
  let phone=null;if(data.can_send){const label=el('label','Mobile number to text (optional, not stored)');phone=el('input');phone.type='tel';phone.maxLength=16;phone.placeholder='+91XXXXXXXXXX';label.append(phone);card.append(label);}
  const button=el('button',data.can_send?'Create invite (and text it)':'Create invite link');const out=el('p','');out.setAttribute('role','status');
  card.append(button,out);card.addEventListener('submit',async e=>{e.preventDefault();button.disabled=true;
   try{const body={entry_id:entry.entry_id};if(phone&&phone.value.trim())body.phone=phone.value.trim();const made=await api('/api/waitlist/invites',{method:'POST',body:JSON.stringify(body)});
    out.textContent=`Code ${made.code} · ${made.link} · ${made.status==='sent'?'Text sent.':'Copy this link now; it is not shown again.'}`;
    const copy=el('button','Copy link','quiet');copy.type='button';copy.addEventListener('click',()=>navigator.clipboard?.writeText(made.link));card.append(copy);}
   catch(error){fail(error,button);}});root.append(card);}
 root.append(el('h2','Invites'));
 table('',data.invites.map(i=>({contact:i.contact,city:i.city,status:i.status,created_at:i.created_at,expires_at:i.expires_at,sent_at:i.sent_at,used_at:i.used_at})));
 for(const invite of data.invites.filter(i=>i.status==='pending')){const b=el('button',`Mark ${invite.contact} as sent`,'quiet');b.addEventListener('click',async()=>{b.disabled=true;try{await api('/api/waitlist/invites/sent',{method:'POST',body:JSON.stringify({invite_id:invite.invite_id})});await load();}catch(error){fail(error,b);}});root.append(b);}
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// guru-batch Part 5: "Test Guru AI" sends one fixed prompt with the server's own key and shows only the outcome.
function renderGuru(data){const root=$('report');
 const line=el('p',`AI replies: ${data.ai_configured?'configured':'not configured'}${data.model?' · model '+data.model:''}`);line.id='guru-ai-line';root.append(line);
 const button=el('button','Test Guru AI');const out=el('div',undefined,'card');out.hidden=true;
 button.addEventListener('click',async()=>{button.disabled=true;out.hidden=false;out.replaceChildren(el('p','Testing…'));
  try{const r=await api('/api/guru/test-ai',{method:'POST',body:'{}'});line.textContent=`AI replies: ${r.configured?'configured':'not configured'}${r.model?' · model '+r.model:''}`;out.replaceChildren(el('h2',`Result: ${r.result}`),el('p',`Configured: ${r.configured?'yes':'no'} · Model: ${r.model||'not set'} · Latency: ${r.latency_ms===null?'—':r.latency_ms+' ms'}`));
   if(r.detail)out.append(el('p',r.detail));if(r.reply)out.append(el('blockquote',r.reply));}
  catch(error){out.replaceChildren(el('p',error.message));}finally{button.disabled=false;}});
 root.append(button,out);table('Reply ratings (counts only, no text)',data.rows||[]);
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// speed-verify add-on 5: Signzy pauses — error code, when it paused, how it resumes and the last automatic re-check.
function renderSignzy(data){const root=$('report');const rows=data.rows||[];
 const active=rows.filter(r=>r.active);const banner=el('section',undefined,'card state-banner '+(active.length?'is-bad':'is-good'));
 banner.append(iel('h2',active.length?'no':'success',active.length?`${active.length} active pause${active.length>1?'s':''}`:'No active pause'));
 for(const r of active)banner.append(el('p',`${r.environment} · ${r.operation==='*'?'all checks':r.operation} · ${r.error_code} · since ${date(r.paused_at)} · resume: ${r.resume}`));
 root.append(banner);if(rows.some(r=>!r.active))root.append(el('h2','History'));
 root.append(el('p',`Authentication pauses re-check themselves after ${(data.backoff_minutes||[]).join(', ')} minutes (then hourly) and resume when the provider accepts the credentials. Billing and credit pauses need a manual resume.`));
 if(!rows.length)root.append(el('p','No provider pauses recorded.'));
 for(const r of rows.filter(x=>!x.active)){const card=el('div',undefined,'card');card.append(el('h2',`Resolved · ${r.error_code}`),
   el('p',`${r.environment} · ${r.operation==='*'?'all checks':r.operation} · paused ${date(r.paused_at)} · resume: ${r.resume}`),
   el('p',`Re-checks: ${r.recheck_count} · last ${r.last_recheck_at?date(r.last_recheck_at):'—'}${r.active&&r.next_recheck_at?' · next '+date(r.next_recheck_at):''}`));
  if(r.resume_reason)card.append(el('p','Resolved: '+r.resume_reason));root.append(card);}
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// payments-verify A5: Admin › Payments — filters, refund with a reason (owner only, audited).
function rupees(minor){return '₹'+(Number(minor||0)/100).toLocaleString('en-IN');}
function renderPayments(data){const root=$('report');
 root.append(el('p',data.test_mode?`Billing mode: ${data.mode} · Test payments (no real money moves).`:`Billing mode: ${data.mode}.`));
 root.append(el('p',data.webhook_last_received_at?`Webhook last received: ${date(data.webhook_last_received_at)}`:`Webhook last received: never. ${data.webhook_hint||''}`,data.webhook_last_received_at?'muted':'warn-line'));
 const form=el('form',undefined,'card filters filter-row');
 for(const [key,options] of [['status',['','paid','refunded','pending','failed','cancelled','not_completed']],['product',['','verification','date_mechanics','relationship_entry','engagement_marriage','guru']],['mode',['','test','live','sandbox','live_pilot']]]){
  const label=el('label',undefined,'filter-field');label.append(el('span',human(key)));const select=el('select');select.name=key;for(const o of options){const opt=el('option',o?human(o):'All');opt.value=o;opt.selected=(payFilter[key]||'')===o;select.append(opt);}label.append(select);form.append(label);}
 const apply=el('button','Apply filters');form.append(apply);if(Object.keys(payFilter).length){const clear=el('button','Clear','quiet');clear.type='button';clear.addEventListener('click',()=>{payFilter={};load();});form.append(clear);}form.addEventListener('submit',e=>{e.preventDefault();payFilter={};for(const s of form.querySelectorAll('select'))if(s.value)payFilter[s.name]=s.value;load();});root.append(form);
 const abuse=Object.entries(data.abuse_24h||{}).filter(([,v])=>v.events);
 root.append(el('p',abuse.length?'Last 24 hours: '+abuse.map(([k,v])=>`${human(k)} ${v.events} (${v.members} member${v.members===1?'':'s'})`).join(' · '):'Last 24 hours: no suspicious payment activity.'));
 const totals=Object.entries(data.paid_totals||{});if(totals.length)root.append(el('p','Paid: '+totals.map(([k,v])=>human(k)+' '+rupees(v)).join(' · ')));
 root.append(el('p',`${(data.payments||[]).length} result${(data.payments||[]).length===1?'':'s'}`,'result-count'));
 if(!(data.payments||[]).length){root.append(el('p',Object.keys(payFilter).length?'No payments match these filters. Clear them to see every payment.':'No payments yet. Test payments appear here as soon as a member pays.','empty'));}
 for(const p of data.payments||[]){const card=el('div',undefined,'card');
  card.append(el('h2',`${human(p.product)} · ${rupees(p.amount)}${p.test_payment?' · Test':''}`),el('p',`Member ${p.member} · ${p.status.replaceAll('_',' ')} · ${date(p.created_at)}${p.paid_until?' · paid until '+date(p.paid_until):''}${p.subscription_status?' · subscription '+p.subscription_status:''}`));
  if(p.refund_reason)card.append(el('p','Refund reason: '+p.refund_reason));
  if(p.can_refund){const reason=el('input');reason.placeholder='Reason for the refund';reason.maxLength=300;reason.setAttribute('aria-label','Reason for the refund');const b=el('button','Refund in full');
   b.addEventListener('click',async()=>{if(reason.value.trim().length<5){fail(new Error('Give a reason of at least 5 characters.'));return;}if(!confirm(`Refund ${rupees(p.amount)} in full? The step it unlocked closes again.`))return;b.disabled=true;
    try{await api('/api/payments/refund',{method:'POST',body:JSON.stringify({purchase_id:p.id,reason:reason.value.trim()})});await load();}catch(error){fail(error,b);}});card.append(reason,b);}
  root.append(card);}
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// payments-verify B6: "Reset this step" for verification stuck as outcome unknown / stalled.
function renderResets(data){const root=$('report');
 root.append(el('p','Check with the provider first that no result was produced and no charge completed. A reset only lets the member start this step again; nothing is sent to the provider.'));
 if(!(data.rows||[]).length)root.append(el('p','No verification steps are stuck.','empty'));
 for(const r of data.rows||[]){const card=el('div',undefined,'card');const who=el('button',`Member ${r.user_id}`,'link');who.addEventListener('click',()=>openMember(r.user_id));
  card.append(el('h2',`${r.label} · ${r.state}`));const line=el('p');line.append(who,document.createTextNode(` · ${r.provider} · ${r.age_hours===null?'—':r.age_hours+' h'} · Next: ${r.next_action||''}`));card.append(line);
  if(r.resettable===false){card.append(el('p','Not resettable here: '+r.why_not,'muted'));root.append(card);continue;}
  const check=el('label','I checked with the provider: no result and no completed charge');const box=el('input');box.type='checkbox';check.prepend(box);
  const reason=el('input');reason.placeholder='Reason (what the provider said)';reason.maxLength=300;reason.setAttribute('aria-label','Reason');const b=el('button','Reset this step');
  b.addEventListener('click',async()=>{if(!box.checked||reason.value.trim().length<10){fail(new Error('Confirm the provider check and give a reason of at least 10 characters.'));return;}b.disabled=true;
   try{await api('/api/verification/reset',{method:'POST',body:JSON.stringify({user_id:r.user_id,step:r.step,reason:reason.value.trim(),provider_checked:true})});await load();}catch(error){fail(error,b);}});
  card.append(check,reason,b);root.append(card);}
 table('Recent resets',(data.history||[]).map(h=>({user_id:h.user_id,step:h.step,previous_state:h.previous_state,reason:h.reason,by:h.actor,created_at:h.created_at})));
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// full-journey: Provider status. A live check runs only when the owner presses "Check now" (5 per
// 10 minutes, audited). Results show OK or the exact problem and which setting to fix; never a key.
const providerNames={signzy:'Signzy',razorpay:'Razorpay',msg91:'MSG91',openai_text:'OpenAI · Guru (text)',openai_images:'OpenAI · Avatar (images)',firebase:'Firebase (push)',sentry:'Sentry'};
function providerResult(box,r){box.replaceChildren();const head=iel('p',r.status==='ok'?'success':r.status==='not_configured'?'todo':'warning',r.status==='ok'?'OK':r.status==='not_configured'?'Not configured':'Problem','provider-status is-'+r.status);box.append(head);
 const list=el('ul',undefined,'provider-items');for(const i of r.items||[]){const li=el('li',undefined,i.ok?'is-ok':'is-problem');li.append(iel('strong',i.ok?'check':'no',i.label));if(i.detail)li.append(el('span',' · '+i.detail));if(i.fix)li.append(el('span',' · Fix: '+i.fix,'provider-fix'));list.append(li);}
 box.append(list);if(r.latency_ms!==undefined)box.append(el('p',`${r.latency_ms} ms · checked ${date(r.checked_at||Math.floor(Date.now()/1000))}`,'muted'));}
function renderProviders(data){const root=$('report');
 root.append(el('p','Each check makes one safe request with the server\'s own settings. Nothing runs until you press Check now. Keys are never shown and no member data is sent. Up to 5 checks per 10 minutes; every check is recorded in the access audit.','muted'));
 for(const key of data.providers){const card=el('section',undefined,'card provider-card');card.append(el('h2',providerNames[key]||key));const box=el('div',undefined,'provider-result');box.append(el('p','Not checked yet.','muted'));
  const button=el('button','Check now');button.addEventListener('click',async()=>{button.disabled=true;button.textContent='Checking…';
   try{providerResult(box,await api('/api/providers/check',{method:'POST',body:JSON.stringify({provider:key})}));}catch(error){box.replaceChildren(el('p',error.message,'provider-status is-problem'));}finally{button.disabled=false;button.textContent='Check now';}});
  card.append(button);
  const extra=(label,path,show)=>{const b=el('button',label,'quiet');b.addEventListener('click',async()=>{b.disabled=true;const old=b.textContent;b.textContent='Working…';try{const r=await api(path,{method:'POST',body:'{}'});show(r);}catch(error){box.replaceChildren(el('p',error.message,'provider-status is-problem'));}finally{b.disabled=false;b.textContent=old;}});card.append(b);};
  if(key==='firebase')extra('Send test push to my phone','/api/providers/test-push',r=>box.replaceChildren(iel('p',r.result==='sent'?'success':'warning',r.detail)));
  if(key==='sentry')extra('Send Sentry test','/api/providers/sentry-test',r=>box.replaceChildren(iel('p',r.sent?'success':'warning',r.sent?`Sent. Event id ${r.event_id}. ${r.detail}`:`${r.detail}${r.fix?' · Fix: '+r.fix:''}`)));
  if(key==='openai_images')extra('Test avatar (built-in sample picture)','/api/providers/test-avatar',r=>{box.replaceChildren(iel('p',r.result==='ok'?'success':'warning',r.detail+(r.latency_ms?` · ${r.latency_ms} ms`:'')));if(r.image){const img=el('img');img.src=r.image;img.alt='Sample avatar generated from the built-in picture';img.className='provider-avatar';box.append(img);}});
  card.append(box);root.append(card);}
 if(!data.owner_member_set)root.append(el('p','To send a test push to your phone, set DHASHU_OWNER_MEMBER_ID to your own member id on dhashu-admin.','muted'));
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
function toast(text){const t=el('div',text,'admin-toast');t.setAttribute('role','status');document.body.append(t);setTimeout(()=>t.classList.add('is-on'),10);setTimeout(()=>{t.classList.remove('is-on');setTimeout(()=>t.remove(),300);},2200);}
function openMember(id){if(!canViewUsers)return;memberId=id;$('page-title').textContent='Member '+id;load();}
// 12: member detail (owner / support), read-only, masked, audited on the server.
function renderMember(data){const root=$('report');const back=iel('button','back','Back','quiet');back.addEventListener('click',()=>{memberId=null;$('page-title').textContent=labels[section];load();});root.append(back);
 const a=data.account;const card=el('section',undefined,'card');card.append(el('h2',`Member ${a.user_id}`),el('p',`${a.phone} · ${a.city} · ${a.signup_flow} · journey ${a.journey_state} · verification ${a.bgv_status} · login ${a.auth_enabled?'enabled':'disabled'} · last active ${date(a.last_seen_at)}`));root.append(card);
 table('Sessions',data.sessions||[]);table('Verification steps',data.verification||[]);table('Payments',(data.payments||[]).map(p=>({...p,amount:rupees(p.amount)})));table('Problem reports (no message text)',data.problems||[]);
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=true;}
// 5: sessions: filters by member and status; owner revokes one session or all of a member's (reason required).
function renderSessions(data){const root=$('report');const owner=$('admin-role').textContent==='owner';
 const form=el('form',undefined,'card filters filter-row');const m=el('label',undefined,'filter-field');m.append(el('span','Member'));const mi=el('input');mi.value=sessFilter.member||'';mi.placeholder='Member id';mi.maxLength=128;m.append(mi);
 const st=el('label',undefined,'filter-field');st.append(el('span','Status'));const ss=el('select');for(const o of ['',...data.statuses]){const opt=el('option',o||'All');opt.value=o;opt.selected=(sessFilter.status||'')===o;ss.append(opt);}st.append(ss);
 form.append(m,st,el('button','Apply filters'));form.addEventListener('submit',e=>{e.preventDefault();sessFilter={};if(mi.value.trim())sessFilter.member=mi.value.trim();if(ss.value)sessFilter.status=ss.value;page=1;load();});root.append(form);
 root.append(el('p',`${data.total} session${data.total===1?'':'s'}`,'result-count'));for(const n of data.notes||[])root.append(el('p',n,'muted'));
 if(owner&&sessFilter.member){const all=el('button',`Revoke all sessions for ${sessFilter.member}`,'danger');all.addEventListener('click',async()=>{const reason=prompt('Reason (shown in the audit):');if(!reason||reason.trim().length<3)return;all.disabled=true;try{const r=await api('/api/sessions/revoke-member',{method:'POST',body:JSON.stringify({user_id:sessFilter.member,reason:reason.trim()})});toast(`Revoked ${r.revoked}`);await load();}catch(error){fail(error,all);}});root.append(all);}
 if(!data.rows.length){root.append(el('p','No sessions match these filters.','empty'));}
 const wrap=el('div',undefined,'table-wrap'),t=el('table');const head=el('tr');for(const h of ['Reference','Account','Type','Status','Signed in','Expires','Last active',...(owner?['']:[])])head.append(el('th',h));const thead=el('thead');thead.append(head);t.append(thead);const body=el('tbody');
 for(const r of data.rows){const tr=el('tr');const who=el('button',r.user_id,'link');who.addEventListener('click',()=>openMember(r.user_id));const acc=el('td');acc.append(who);
  tr.append(el('td',r.reference),acc,el('td',r.type),el('td',r.status),el('td',date(r.signed_in_at)),el('td',date(r.expires_at)),el('td',date(r.account_last_active_at)));
  if(owner){const td=el('td');if(r._session_id&&r.status!=='Revoked'){const b=el('button','Revoke','quiet');b.addEventListener('click',async()=>{const reason=prompt('Reason (shown in the audit):');if(!reason||reason.trim().length<3)return;b.disabled=true;try{await api('/api/sessions/revoke',{method:'POST',body:JSON.stringify({session_id:r._session_id,reason:reason.trim()})});toast('Revoked');await load();}catch(error){fail(error,b);}});td.append(b);}tr.append(td);}
  body.append(tr);}
 t.append(body);wrap.append(t);root.append(wrap);
 $('pagination').hidden=!(data.has_more||page>1);$('page-number').textContent='Page '+page;$('previous').disabled=page<=1;$('next').disabled=!data.has_more;$('updated').textContent='Updated '+date(data.generated_at);}
function render(data){const root=$('report');root.replaceChildren();
 if(section==='signzy'){renderSignzy(data);return;}
 if(section==='payments'){renderPayments(data);return;}
 if(section==='resets'){renderResets(data);return;}
 if(section==='waitlist'&&data.invites){renderWaitlist(data);return;}
 if(section==='guru'){renderGuru(data);return;}
 if(section==='providers'){renderProviders(data);return;}
 if(memberId&&data.account){renderMember(data);return;}
 if(section==='sessions'&&data.statuses){renderSessions(data);return;}
 if(section==='activities'&&data.suggestions&&!data.suggestions.length){root.append(el('p','No activity suggestions to review. Members\' own activities appear here when someone adds one that is not on the list yet.','empty'));$('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=page<=1;$('page-number').textContent='Page '+page;$('previous').disabled=page<=1;$('next').disabled=true;return;}   // adithya-merge: an empty later page keeps Previous
 if(data.markets){
   root.append(el('p','Weekly matches and dates need all four of Verification, Payments, Restaurants and Support ready, and the city not paused. Pausing stops new allocations; existing dates continue.'));
   for(const item of data.markets){const card=el('form',undefined,'card market-card');card.append(el('h2',item.name));
     const need=['verification','payments','restaurants','support'].filter(k=>!item[k]).map(human);
     card.append(iel('p',item.paused?'pause':need.length?'warning':'success',item.paused?'Paused: no new matches or dates':need.length?'Not ready: needs '+need.join(', '):'Ready for dates',item.paused||need.length?'market-summary is-bad':'market-summary is-good'));
     for(const key of ['discovery','verification','payments','restaurants','support','paused']){const label=el('label',undefined,'switch-row');const input=el('input');input.type='checkbox';input.setAttribute('role','switch');input.name=key;input.checked=!!item[key];label.append(el('span',human(key)),input);card.append(label);}
     const button=el('button','Save readiness');card.append(button);card.addEventListener('submit',async e=>{e.preventDefault();const values={};for(const input of card.querySelectorAll('input'))values[input.name]=input.checked;
       if(values.paused!==!!item.paused&&!confirm(values.paused?`Pause ${item.name}? No new matches or dates start; existing dates continue.`:`Un-pause ${item.name}? New matches and dates can start again.`))return;button.disabled=true;
       try{await api('/api/markets/readiness',{method:'POST',body:JSON.stringify({code:item.id,values})});toast('Saved');await load();}catch(error){$('report-error').hidden=false;$('report-error').textContent=error.message;button.disabled=false;}
     });root.append(card);
   }
 }
 if(data.suggestions){
   root.append(el('p','Map suggestions to a curated activity. Existing canonical answers win conflicts; previous answers are archived.'));
   for(const item of data.suggestions){const card=el('div',undefined,'card');card.append(el('h2',item.name),el('p',item.state));
     const choice=el('select');for(const name of data.activity_options){const option=el('option',name);option.value=name;choice.append(option);}
     const button=el('button','Approve mapping');button.addEventListener('click',async()=>{button.disabled=true;try{await api('/api/activities/review',{method:'POST',body:JSON.stringify({name:item.name,canonical:choice.value})});await load();}catch(error){$('report-error').hidden=false;$('report-error').textContent=error.message;button.disabled=false;}});
     card.append(choice,button);root.append(card);
   }
 }
 if(data.launch){const cards=el('div',undefined,'cards launch-cards');for(const c of data.launch){const card=el('button',undefined,'card launch-card');card.type='button';card.append(el('span',c.label,'launch-label'),el('strong',c.value===null?'—':String(c.value),'launch-value'));card.addEventListener('click',()=>select(c.section));cards.append(card);}root.append(el('h2','Launch'),cards);}
 if(data.metrics){const cards=el('div',undefined,'cards');for(const m of data.metrics){const c=el('div',undefined,'card');const number=el(m.filter&&m.value!==null?'button':'p',m.value===null?'Not recorded':Number(m.value).toLocaleString('en-IN'),'metric');if(number.tagName==='BUTTON'){number.type='button';number.setAttribute('aria-label','View '+m.label);number.addEventListener('click',()=>openCohort(m.filter,m.label));}c.append(el('p',m.label,'metric-label'),number,el('p',m.note,'note'));cards.append(c);}root.append(cards);}
 if(data.groups)table('Journey stages',data.groups);if(data.funnel)table('Recorded signup milestones',data.funnel);
 if(cohort||data.account||checkFilter){const back=iel('button','back',data.account?'Back to list':checkFilter?'Back to verification counts':'Back to overview','quiet');back.addEventListener('click',()=>{if(data.account){detailId=null;$('page-title').textContent=cohortLabel||labels[section];load();}else select(checkFilter?'checks':'overview');});root.prepend(back);}if(data.account){table('Account',data.account);if(Array.isArray(data.account)&&data.account[0]&&data.account[0].user_id){const full=el('button','Full member page (sessions, verification, payments, reports)','quiet');const id=data.account[0].user_id;full.addEventListener('click',()=>openMember(id));$('report').append(full);}}if(data.account&&data.can_lock)lockControls(root,data.account[0]);if(data.lock_history&&data.lock_history.length)table('Lock history',data.lock_history);if(data.checks)table('Recent verification records',data.checks);
 if(data.rows){userTools();table('',data.rows);}if(data.stuck_by_step)table('Where members are in verification',data.stuck_by_step);if(data.stuck)table('Members still verifying (blocked first)',data.stuck.map(m=>({user:m.user_id,step:m.step,state:m.state,blocked_by:m.blocker||'—',waiting_days:m.days??'—'})));if(data.pauses)table('Active provider pauses',data.pauses);if(data.errors)table('Recent application errors',data.errors);
 if(data.cities)table('Registrations by city',data.cities);if(data.payments)table('Captured payments by mode',data.payments);
 if(data.unavailable)table('Integrations still needed',data.unavailable.map(x=>({metric:x,status:'Not connected'})));
 const notes=el('div',undefined,'notes');for(const note of data.notes||[])notes.append(el('p',note));root.append(notes);
 $('updated').textContent='Updated '+date(data.generated_at);$('pagination').hidden=!('has_more' in data);$('page-number').textContent='Page '+page;$('previous').disabled=page<=1;$('next').disabled=!data.has_more;
}
function lockControls(root,account){const locked=!!account.locked;const box=el('div',undefined,'lock-controls');const note=el('p',locked?'Locked: this member cannot sign in.':'Locking signs this member out everywhere and blocks sign-in.');const button=el('button',locked?'Unlock member':'Lock member',locked?'quiet':'danger');button.addEventListener('click',async()=>{const reason=window.prompt((locked?'Reason for unlocking':'Reason for locking')+' (10-500 characters, recorded in the audit log):');if(reason===null)return;button.disabled=true;try{await api(locked?'/api/members/unlock':'/api/members/lock',{method:'POST',body:JSON.stringify({user_id:account.user_id,reason})});await load();}catch(error){$('report-error').hidden=false;$('report-error').textContent=error.message;button.disabled=false;}});box.append(note,button);root.append(box);}
async function detail(user_id){detailId=user_id;$('page-title').textContent='User support summary';await load();}
async function api(path,opts={}){const response=await fetch(path,{credentials:'same-origin',...opts,headers:{'Content-Type':'application/json',...(opts.method?{'X-CSRF-Token':csrf}:{}),...opts.headers}});let data;try{data=await response.json();}catch{data={error:'The dashboard service could not return this report.'};}if(!response.ok){if(response.status===401&&path!=='/api/login')showLogin();throw new Error(data.error||'Request failed.');}return data;}
function showLogin(){$('workspace').hidden=true;$('login').hidden=false;$('report').replaceChildren();csrf='';}
async function load(){const requestId=++serial;busy=true;$('refresh').disabled=true;$('report-error').hidden=true;$('report').setAttribute('aria-busy','true');
 try{const data=memberId?await api('/api/members/'+encodeURIComponent(memberId)):detailId?await api('/api/user-summary',{method:'POST',body:JSON.stringify({user_id:detailId})}):checkFilter?await api('/api/check-records?'+new URLSearchParams({...checkFilter,page})):section==='users'&&query?await api('/api/search/users',{method:'POST',body:JSON.stringify({q:query,page})}):await api('/api/reports/'+section+'?page='+page+(cohort?'&filter='+encodeURIComponent(cohort):'')+(section==='payments'?'&'+new URLSearchParams(payFilter):'')+(section==='sessions'?'&'+new URLSearchParams(sessFilter):'')+(section==='users'&&userSort?'&sort='+userSort:''));if(requestId===serial)render(data);}
 catch(error){if(requestId===serial){$('report-error').textContent=error.message;$('report-error').hidden=false;$('report').replaceChildren();$('pagination').hidden=true;}}
 finally{if(requestId===serial){busy=false;$('refresh').disabled=false;$('report').setAttribute('aria-busy','false');}}
}
async function openWorkspace(){const identity=await api('/api/session');csrf=identity.csrf;canViewUsers=identity.sections.includes('users');if(identity.demo)document.querySelector('header .eyebrow').textContent='LOCAL PREVIEW · SAMPLE DATA';$('fees-policy').textContent=identity.payment_mode||(identity.payment_bypass?'Bypass (dev)':'Payments off');$('fees-policy').dataset.mode=identity.payment_mode||'';$('admin-email').textContent=identity.email;$('admin-role').textContent=identity.role;$('navigation').replaceChildren();section=identity.sections.includes('overview')?'overview':identity.sections[0];
 for(const name of Object.keys(labels)){if(!identity.sections.includes(name))continue;const b=el('button',labels[name]);b.dataset.section=name;b.addEventListener('click',()=>select(name));$('navigation').append(b);} $('login').hidden=true;$('workspace').hidden=false;select(section);}
function openCohort(filter,label){select('users',filter,label);}
function select(name,filter='',label=''){cohort=filter;cohortLabel=label;checkFilter=null;detailId=null;memberId=null;section=name;page=1;query='';$('user-search').value='';$('page-title').textContent=cohortLabel||labels[name];$('search-area').hidden=name!=='users';for(const b of $('navigation').children)b.classList.toggle('active',b.dataset.section===name);load();}
$('login-form').addEventListener('submit',async e=>{e.preventDefault();const b=e.target.querySelector('button');b.disabled=true;$('login-error').textContent='';try{await api('/api/login',{method:'POST',body:JSON.stringify({email:$('email').value,password:$('password').value,code:$('code').value})});$('password').value='';$('code').value='';await openWorkspace();}catch(error){$('login-error').textContent=error.message;}finally{b.disabled=false;}});
$('logout').addEventListener('click',async()=>{try{await api('/api/logout',{method:'POST',body:'{}'});serial++;showLogin();}catch(error){$('report-error').hidden=false;$('report-error').textContent=error.message;}});
$('refresh').addEventListener('click',()=>{if(!busy)load();});$('search-form').addEventListener('submit',e=>{e.preventDefault();query=$('user-search').value.trim();cohort='';cohortLabel='';detailId=null;$('page-title').textContent='Users';page=1;load();});$('clear-search').addEventListener('click',()=>select('users'));$('previous').addEventListener('click',()=>{if(page>1&&!busy){page--;load();}});$('next').addEventListener('click',()=>{if(!busy){page++;load();}});
openWorkspace().catch(()=>showLogin());
