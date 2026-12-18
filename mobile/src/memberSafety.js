
export function safetyActions(kind, id, safe) {
  if (!id) return '';
  return `<details class="card member-safety" aria-label="Your comfort and safety">
    <summary><strong>Your comfort and safety</strong> · Report or block</summary><p>Something didn’t feel right?</p>
    <div class="safety-actions">${[['report','Report user'],['report_block','Report & block user'],['block','Block without reporting']].map(([action,label])=>`<button type="button" class="secondary" data-safety-action="${action}" data-safety-kind="${safe(kind)}" data-safety-id="${safe(id)}">${label}<span aria-hidden="true"> ›</span></button>`).join('')}</div>
    <p class="hint">Reports go privately to the DhaShu team, not to your match. Red flags alone do not submit a report.</p></details>`;
}

export function safetyForScreen(key, ctx) {
  if (key === 'debrief' && ctx.data?.plan_id) return safetyActions('date',ctx.data.plan_id,ctx.safe);
  if (['week','calendar','plan','align','boundaries','ceremony','after_date','escalations','next_level'].includes(key)) {
    return safetyActions('pair',ctx.journey?.current_lock_in?.id,ctx.safe);
  }
  return '';
}

export function bindSafety(root, ctx) {
  root.querySelectorAll('[data-safety-action]').forEach(button=>button.addEventListener('click',()=>openSafety(button,ctx)));
}

const reasons = [['harassment','Harassment or abuse'],['consent','Pressure or consent concerns'],['profile','Misleading profile'],['scam','Scam or money request'],['unsafe','Unsafe behaviour'],['other','Other']];
function openSafety(button,ctx) {
  if(document.querySelector('#member-safety-dialog')) return;
  const action=button.dataset.safetyAction, blocking=action!=='report', report=action!=='block';
  const dialog=document.createElement('dialog');dialog.id='member-safety-dialog';dialog.className='safety-dialog';
  dialog.setAttribute('aria-labelledby','safety-title');
  dialog.innerHTML=`<form><h2 id="safety-title">${report?(blocking?'Report & block user':'Report user'):'Block user'}</h2>
    <p>${blocking?'This ends your connection, stops further interaction through DhaShu and prevents future pairing.':'Your report goes to the DhaShu team for review. It does not automatically block this person.'}</p>
    ${report?`<label for="safety-reason">What happened?</label><select id="safety-reason" required><option value="">Choose a reason</option>${reasons.map(([v,t])=>`<option value="${v}">${t}</option>`).join('')}</select><label for="safety-details">Anything else? (optional)</label><textarea id="safety-details" maxlength="2000" rows="4" placeholder="Share what the team needs to understand. Avoid identity documents or payment credentials."></textarea>`:''}
    <p class="hint">${blocking?'Existing bookings and payments may need team follow-up; this does not automatically issue a refund.':'The report and your identity as reporter are not shown to the other person.'}</p>
    <p class="safety-error" role="alert"></p><div class="action-row"><button type="button" class="secondary" data-safety-cancel>Cancel</button><button type="submit" class="primary">${report?(blocking?'Submit report & block':'Submit report'):'Confirm block'}</button></div></form>`;
  document.body.append(dialog);dialog.showModal();
  let busy=false,done=false,requestId=crypto.randomUUID(),payloadKey='';
  const close=()=>{if(busy)return;dialog.close();dialog.remove();button.focus();if(done&&blocking)ctx.navigateTo('week');};
  dialog.querySelector('[data-safety-cancel]').addEventListener('click',close);
  dialog.addEventListener('cancel',e=>{e.preventDefault();close();});
  dialog.querySelector('form').addEventListener('submit',async e=>{
    e.preventDefault();if(busy)return;
    const reason=dialog.querySelector('select')?.value||'',details=dialog.querySelector('textarea')?.value||'';
    if(report&&!reason)return;
    const key=JSON.stringify([reason,details]);if(payloadKey&&payloadKey!==key)requestId=crypto.randomUUID();payloadKey=key;
    busy=true;dialog.querySelectorAll('button,input,select,textarea').forEach(el=>el.disabled=true);
    try {
      const result=await ctx.session.post('/api/v1/safety/actions',{context:button.dataset.safetyKind,context_id:button.dataset.safetyId,action,reason,details,request_id:requestId});
      done=true;
      dialog.innerHTML=`<h2 id="safety-title">${report?'Report received':'User blocked'}</h2><p>${result.blocked?'This person is now blocked. You will not be paired again.':'Your report has been sent privately to the DhaShu team for review.'}</p>${result.booking_review_required?'<p>The team will review any booking and payment follow-up. No refund has been issued automatically.</p>':''}<button class="primary" type="button">Done</button>`;
      dialog.querySelector('button').addEventListener('click',close);
      // Failure to refresh must never imply the already accepted report was lost.
      try {await ctx.refreshJourney();} catch {}
    } catch(error) {
      dialog.querySelector('.safety-error').textContent=error.message||'Could not send. Please retry; your explanation is still here.';
      dialog.querySelectorAll('button,input,select,textarea').forEach(el=>el.disabled=false);
    } finally {busy=false;}
  });
}

// Native Android back must dismiss the form before navigating away from the date.
export function closeSafety() {
  const dialog=document.querySelector('#member-safety-dialog');
  if(!dialog)return false;
  dialog.dispatchEvent(new Event('cancel',{cancelable:true}));
  return true;
}
