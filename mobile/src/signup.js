import * as verification from './screens/verification.js';
import * as reach from './screens/reach.js';
import * as vision from './signupVision.js';
import * as chemistry from './screens/chemistry.js';
import * as signupStats from './signupStats.js';
import {confirmAction} from './ui/confirmSheet.js';
import { editableFieldsForm, changedFields, fieldErrorsFromServer, fieldsEqual, withSubmittedValues } from './statsFields.js';

export const needsSignup = user => !!user && ['onboarding','dating'].includes(user.journey_state) && user.bgv_status !== 'verified';

export const SIGNUP_STEPS = ['Vision', 'Stats', 'Chemistry', 'Verification'];

// Signup presentation for authenticated onboarding accounts.
// Initial persistence still uses the existing protected profile APIs.
export function createSignup({session, run, safe, finish, getBusy=()=>false, later=()=>{}}) {
  let step = 0, data = null, dirty = false, error = '', draft = [];
  let visionDraft = null, modern=false, reachData=null, showingReach=false, pausedNote='', submitRetryAt=0;
  const key = () => SIGNUP_STEPS[step].toLowerCase();
  async function load() {
    data = step===3 ? await verification.load(session) : step===1&&modern?{...await session.get('/api/v1/signup/state/lite'),options:await session.catalog('signup-options')}:await session.get(`/api/v1/profile/${key()}`);
    if(step===0){
      if(modern&&!visionDraft&&data.schema_version===2&&Array.isArray(data.goals)&&data.goals.length)visionDraft={plan:data.template_key,pillars:Object.fromEntries(data.goals.map(g=>[g.key,g.stance||[]])),focus:'Intimacy',kids_intent:data.kids_intent};
      data={...data,_signupVision:visionDraft||vision.empty()};
    }
    dirty = false; error = ''; draft = [];
  }
  function ctx() {
    return {session, run, safe, data, busy:getBusy(), onboarding:true, onSaved: async()=>{step=2;await load();}, patch(next) {
      data = next;
      if(step===0&&next._signupVision){visionDraft=next._signupVision;dirty=!!next._signupDirty;draft=[];}
      if(step===2){dirty=!next._saved;draft=[];}
      if (next._saved) { dirty = false; error = ''; draft = []; }
    }};
  }
  return {
    // ui-ux 5: hardware back on signup steps (0 = first step, nothing to go back to).
    currentStep() { return showingReach ? 1 : step; },
    async begin() { showingReach=false;reachData=null;step=0;data=null;visionDraft=null;const status=await session.get('/api/v1/signup/state/lite');modern=!!status.modern;if(modern)step=status.next_step;await load(); },
    // speed-verify Part B: the automatic signup -> Home handoff. On the Verification step the
    // poller asks the server (which re-checks every requirement itself) whether the member is
    // admitted. Once identity is confirmed it submits the signup the member already filled in,
    // exactly as "Check approval and continue" does; nothing is decided on the device.
    async handoff(now = Date.now()) {
      if(showingReach||step!==3)return 'stay';
      const st=await session.get('/api/v1/signup/state/lite');
      if(st.admitted)return 'home';
      if(st.modern&&st.next_step>=3&&st.identity_confirmed&&!st.submitted&&now>=submitRetryAt){
        submitRetryAt=now+60000;   // a refused submit (e.g. payment not confirmed yet) is retried once a minute at most
        try{const after=await session.post('/api/v1/signup/complete',{});if(after?.admitted)return 'home';}catch(error){if(error?.status===401)throw error;}
      }
      return 'stay';
    },
    async refreshStatus() {
      if(showingReach||step!==3||!verification.canAutoRefresh(data)||document.activeElement?.closest?.('form')||document.querySelector('#avatar-consent:checked'))return false;
      const folds=[...document.querySelectorAll('.verification-fold[open]')].map(e=>e.id);
      try{const next=await verification.load(session);
      if(showingReach||step!==3||!verification.canAutoRefresh(data))return false;
      if(!data.digilocker?.session?.identity&&next.digilocker?.session?.identity&&next.avatar?.can_capture&&!folds.includes('verification-avatar'))folds.push('verification-avatar');
      data={...next,_verificationFolds:folds};return true;}catch(error){if(error?.status===401)throw error;data={...data,_statusError:'Status updates paused. Check your connection.'};return step===3;}
    },
    render() {
      if(showingReach)return `<button id="signup-reach-back" class="primary" type="button">Continue setup</button>${reach.render({data:reachData,safe,onboarding:true,signupStep:step})}`;
      const body = !data ? '<p>Loading your profile…</p>'
        : step === 0 ? vision.render(ctx())
        : step === 2 ? chemistry.render(ctx())
        : step === 3 ? verification.render(ctx())
        : modern ? signupStats.render(ctx())
        : `<section class="card"><h1>Your Stats</h1><p>Tell us about yourself. Save your details to continue.</p>
          ${editableFieldsForm(data, safe, 'signup-stats')}
          ${(data.rows || []).filter(r=>!r.editable).map(r=>`<p class="hint">${safe(r.key.replaceAll('_',' '))}: ${safe(r.value)} · locked by your current journey</p>`).join('')}
          </section>`;   // bug-reach: "Saved." and errors show by the Save button (editableFieldsForm)
      return `<section class="card signup-intro" data-signup-step="${step}"><span class="eyebrow">CREATE YOUR PROFILE</span>
        <h2>Step ${step + 1} of 4 · ${SIGNUP_STEPS[step]}</h2>
        <p>Choose what matters to you, then complete your details and verification.</p>
        <div class="signup-meter" role="progressbar" aria-label="Profile setup progress" aria-valuemin="1" aria-valuemax="4" aria-valuenow="${step + 1}" aria-valuetext="Step ${step + 1} of 4, ${SIGNUP_STEPS[step]}"><span class="w${step}"></span></div>
        <ol class="signup-progress">${SIGNUP_STEPS.map((label,i)=>`<li class="${i<step?'is-complete':''}" ${i===step?'aria-current="step"':''}><span class="signup-step-number">${i<step?'✓':i+1}</span><span>${label}</span></li>`).join('')}</ol></section>
        ${body}${error ? `<p class="warn" role="alert">${safe(error)}</p>` : ''}
        <div class="signup-actions">
          ${step>1?'<button id="signup-reach" type="button" class="secondary">Explore REACH</button>':''}
          ${step ? '<button id="signup-back" class="secondary" type="button">Previous step</button>' : ''}
          ${step===1&&modern?'':`<button id="signup-next" class="primary" type="button">${step===3?'Check approval and continue':'Continue to '+SIGNUP_STEPS[step+1]}</button>`}
          ${step<3?'<button id="signup-verification" class="secondary" type="button">Go to identity &amp; background checks</button>':'<p class="hint">Your profile stays in setup while verification is pending.</p>'}
          ${step>0&&step<3?'<button id="signup-reload" class="text-button" type="button">Discard unsaved edits and reload this step</button>':''}
          <button id="signup-later" class="text-button" type="button">Save and continue later</button>
        </div>`;
    },
    bind(root) {
      if(showingReach){
        reach.bind(root,{session,run,safe,data:reachData,patch:next=>{reachData=next;}});
        root.querySelector('#signup-reach-back')?.addEventListener('click',()=>run(async()=>{showingReach=false;}));
        return;
      }
      root.querySelector('#signup-reach')?.addEventListener('click',()=>run(async()=>{
        if(dirty){error='Save your edits before opening REACH.';return;}
        reachData=await session.get('/api/v1/reach');if(reachData.discovery?.prepare_request)reachData={...reachData,discovery:await session.post('/api/v1/discovery/prepare',{})};showingReach=true;
      }));
      const inputs = ()=>[...root.querySelectorAll('form input, form select, form textarea')];
      if (dirty && draft.length) inputs().forEach((input,i)=>{
        if(draft[i]) { input.value=draft[i].value; input.checked=draft[i].checked; }
      });
      const remember = ()=>{
        dirty = true;
        draft = inputs().map(input=>({value:input.value,checked:input.checked}));
      };
      if(step===1||step===2)root.querySelectorAll('form:not(#digilocker-start):not(#digilocker-complete):not(#signup-vision-form)').forEach(form=>{
        form.addEventListener('input', remember);
        form.addEventListener('change', remember);
      });
      if (step === 0) {
        vision.bind(root, ctx());
      }
      if(step===1&&modern)signupStats.bind(root,ctx());
      if (step === 2) chemistry.bind(root, ctx());
      if (step === 3) verification.bind(root, ctx());
      root.querySelector('#signup-stats')?.addEventListener('submit', e=>{
        e.preventDefault();
        const form = e.target;
        run(async()=>{
          const {fields, errors, entered} = changedFields(form, data);
          if (errors) { data = {...withSubmittedValues(data, entered), _fieldErrors: errors, _saved:false}; return; }
          try {
            if (Object.keys(fields).length) await session.patch('/api/v1/profile/stats', {fields});
            const confirmed = await session.get('/api/v1/profile/stats');
            const values = Object.fromEntries(confirmed.rows.map(r=>[r.key,r.value]));
            if (!Object.keys(fields).every(k=>fieldsEqual(values[k],fields[k]))) throw new Error('Could not confirm your saved values. Reload and check.');
            data = {...confirmed, _saved:true}; dirty = false; error = ''; draft = [];
          } catch (e) {
            const parsed = fieldErrorsFromServer(e.message, data);
            data = {...withSubmittedValues(data, entered), _saved:false, _fieldErrors:parsed.byField, _error:parsed.general || e.message};
          }
        });
      });
      async function move(delta) {
        if(step===0&&delta===1){
          try{await vision.save(session,data);dirty=false;draft=[];error='';}
          catch(e){data={...data,_error:e.message};return;}
        }
        if (dirty) { error = 'Save your edits before continuing, or discard them using the link below.'; return; }
        if (step + delta === 4) { await finish(); return; }
        const previous = step;
        step += delta;
        try { await load(); } catch (e) { step = previous; throw e; }
      }
      root.querySelector('#signup-verification')?.addEventListener('click', ()=>run(async()=>{
        if(dirty){error='Save your edits before opening verification.';return;}
        const previous=step;step=3;try{await load();}catch(e){step=previous;throw e;}
      }));
      root.querySelector('#signup-next')?.addEventListener('click', ()=>run(()=>move(1)));
      root.querySelector('#signup-back')?.addEventListener('click', ()=>run(()=>move(-1)));
      root.querySelector('#signup-reload')?.addEventListener('click', ()=>run(load));
      // ui-ux 3: "Save and continue later". Vision is saved here; Stats and Chemistry are
      // saved by their own Save buttons (unsaved typing is never silently dropped: the
      // member is asked first). The server remembers the step (signup/state next_step),
      // so the next sign-in opens this same step.
      root.querySelector('#signup-later')?.addEventListener('click', async ()=>{
        if(step!==0&&dirty&&!(await confirmAction({title:'Leave with unsaved edits?',body:'Your saved answers are kept. Edits on this step that you have not saved yet will be lost.',confirm:'Leave for now',cancel:'Keep editing',danger:true})))return;
        run(async()=>{
          // Vision: save a chosen plan; with nothing chosen yet there is nothing to keep.
          if(step===0&&data?._signupVision?.plan){
            try{await vision.save(session,data);}
            catch(e){data={...data,_error:e.message};return;}
          }
          dirty=false;draft=[];error='';
          await later(SIGNUP_STEPS[step]);
        });
      });
    },
  };
}
