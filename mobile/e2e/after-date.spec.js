import {test,expect} from '@playwright/test';
const base={lock_in_id:'pair/one',gate:{status:'open',round:1,my_confirmed:false,partner_confirmed:false},questions:[{key:'time_together',text:'Would a weekly date work for you?',kind:'choice'}],asked:[],my_answers:{},report:{headline:'Choose topics.',complete:false,lines:[]},reflection:{test_mode:true,my_ready:false,partner_ready:false},my_prerequisites:{met:false,vision_met:true,chemistry_missing:['intimacy_pace'],stats_missing:[]}};
async function mount(page,module,data,params={}){
 await page.goto('/');
 await page.evaluate(async({module,data,params})=>{
  const screen=await import(`/src/screens/${module}.js`);
  const root=document.createElement('main');root.className='container';root.style.maxWidth='460px';document.body.replaceChildren(root);
  window.sent=[];
  const initial=structuredClone(data);
  const ctx={data,safe:v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),journey:{clock:{day:'Thu',hour:18},current_lock_in:{partner_name:'Your match',name_hidden:true,partner_summary:{city:'Bangalore',age:33}},current_date_plan:{datetime:'2026-10-03T19:30',status:'confirmed'},milestones:['first_date']},params,refreshJourney:async()=>{},navigateTo:(...args)=>window.sent.push({navigation:args}),session:{put:async(path,body)=>{window.sent.push({path,body});return module==='boundaries'?{...initial,answers:{...initial.answers,[path.split('/').pop()]:body.value}}:data;},post:async(path,body)=>{window.sent.push({path,body});return data;}},patch:next=>{ctx.data=next;root.innerHTML=screen.render(ctx);screen.bind(root,ctx);},run:async(fn)=>{try{await fn();}catch(e){window.failure=e.message;}}};
  root.innerHTML=screen.render(ctx);screen.bind(root,ctx);
 },{module,data,params});
}
for(const width of [375,414,430])test(`relationship questions usable at ${width}px and enlarged layout`,async({page})=>{
 await page.setViewportSize({width,height:896});await mount(page,'gate',base);
 await page.getByLabel('Would a weekly date work for you?').check();
 await page.getByLabel('Your own question').fill('How do we balance family time?');
 await page.getByRole('button',{name:'Send topics for review'}).click();
 expect(await page.evaluate(()=>window.sent[0])).toEqual({path:'/api/v1/lock-ins/pair%2Fone/gate/propose-topics',body:{round:1,proposal_id:null,question_keys:['time_together'],custom_question:'How do we balance family time?'}});
 await expect(page.getByRole('button',{name:'Finish reflection (test)'})).toHaveCount(0);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBeTruthy();
 if(width===414)await page.screenshot({path:'test-results/relationship-414.png',fullPage:true});
 await mount(page,'gate',{...base,asked:[{key:'time_together',prompt:'A weekly date?'}],my_answers:{time_together:'Comfortable'},report:{complete:true}});
 await page.evaluate(()=>document.body.style.zoom='2');
 await page.getByRole('button',{name:'Complete profile',exact:true}).scrollIntoViewIfNeeded();
 await page.getByRole('button',{name:'Complete profile',exact:true}).click();
 expect(await page.evaluate(()=>window.sent.at(-1))).toEqual({navigation:['boundaries',{focusKey:'intimacy_pace',returnTo:'gate'}]});
});
test('contact acceptance sends chosen handle to owned request',async({page})=>{
 await mount(page,'afterDate',{lock_in_id:'pair/one',contact_channels:['instagram'],contact_requests:[{id:'r/one',channel:'instagram',status:'pending',sent_by_me:false}],agreements:{contact_share:{mine:true,partner:false}},home_invites:[],expectation_flags:[],next_level:{questions:[],answers:[]}});
 await page.getByLabel('Your handle or profile URL').fill('@myprofile');
 await page.getByRole('button',{name:'Accept sharing',exact:true}).click();
 expect(await page.evaluate(()=>window.sent[0])).toEqual({path:'/api/v1/lock-ins/pair%2Fone/contact-requests/r%2Fone/response',body:{response:'accepted',contact_value:'@myprofile'}});
 await expect(page.getByRole('button',{name:'Propose visit'})).toBeDisabled();
});

for(const width of [320,414])test(`adjacent answers and compact calendar at ${width}px`,async({page})=>{
 await page.setViewportSize({width,height:896});
 await mount(page,'gate',{...base,my_questions_submitted:true,asked:[{key:'relationship_meaning',prompt:'What does a relationship mean to you?',kind:'text',origin:'both'}],my_answers:{relationship_meaning:'Time together'},my_sharing:{relationship_meaning:true},partner_answers:{relationship_meaning:'Being considerate'},partner_answered:['relationship_meaning'],report:{complete:true},reflection:{test_mode:true,my_ready:false}});
 await expect(page.getByText('Your conversation',{exact:true})).toBeVisible();
 await expect(page.getByText('Being considerate',{exact:true})).toBeVisible();
 const columns=page.locator('.relationship-comparison');
 const left=await columns.locator(':scope > div').first().boundingBox(),right=await columns.locator(':scope > div').last().boundingBox();
 expect(right.x).toBeGreaterThan(left.x);
 expect(Math.abs(left.y-right.y)).toBeLessThan(3);
 await page.getByRole('button',{name:'Edit',exact:true}).click();
 await page.getByRole('button',{name:'Save answer',exact:true}).click();
 expect(await page.evaluate(()=>window.sent[0].body)).toMatchObject({share_with_partner:true,value:'Time together'});
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBeTruthy();
 if(width===414)await page.screenshot({path:'test-results/adjacent-answers-414.png',fullPage:true});
 await mount(page,'calendar',{lock_in_id:'p',editable:true,alignment:{my_missing:[],partner_missing:[],mine:{},options:{diet:[],budget:[],cuisine:[]}},valid_slots:[{day:'Fri',meal_slot:'dinner'},{day:'Sat',meal_slot:'lunch'},{day:'Sun',meal_slot:'coffee'}],my_slots:[]});
 await expect(page.getByRole('group',{name:'Your weekend availability'})).toBeVisible();
 await page.evaluate(async()=>{ (await import('/src/icons.js')).hydrateIcons(document.body); });
 const lunch=page.getByLabel('Sat Lunch',{exact:true});
 const tick=lunch.locator('..').locator('.icon-check');
 await expect(tick).toHaveCount(1);
 await expect(tick).toBeHidden();
 const cell=await lunch.boundingBox();
 expect(cell.width).toBeGreaterThanOrEqual(44);
 expect(cell.height).toBeGreaterThanOrEqual(44);
 await lunch.click({position:{x:5,y:5}});
 await expect(lunch).toBeChecked();
 await expect(tick).toBeVisible();
 await expect(page.locator('.slot-choice .icon-check:visible')).toHaveCount(1);
 await lunch.click();
 await expect(tick).toBeHidden();
 await lunch.check();
 expect((await page.locator('.weekend-grid').boundingBox()).height).toBeLessThan(300);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBeTruthy();
 if(width===414)await page.screenshot({path:'test-results/calendar-414.png',fullPage:true});
});

test('calendar submits real choices and accepts only an explicit alternative on a narrow phone', async ({page}) => {
  await page.setViewportSize({width:320,height:720});
  const slot = {day:'Sat',meal_slot:'dinner'};
  const other = {day:'Sun',meal_slot:'lunch'};
  const data = {lock_in_id:'pair',planning_week:52,cycle:1,editable:true,preferences_reviewed:true,
    alignment:{my_missing:[],partner_missing:[],mine:{},options:{diet:[],budget:[],cuisine:[]}},
    valid_slots:[slot,other],my_slots:[],overlap:[],booking:{ready:false,market:{city:'Bengaluru'},
      neighbourhoods:[{id:'a',name:'Jayanagar'},{id:'b',name:'Indiranagar'}],mine:['a'],shared_neighbourhoods:[]}};
  await mount(page,'calendar',data);
  const save = page.getByRole('button',{name:'Save availability'});
  await expect(save).toBeDisabled();
  await expect(page.getByText(/Waiting for your match to submit/)).toHaveCount(0);
  await page.getByLabel('Sat Dinner').check();
  await save.click();
  expect(await page.evaluate(()=>window.sent[0].body)).toEqual({week:52,slots:[slot],share_offer:true,share_dining:true});
  data.my_slots=[slot];
  data.partner_submitted=true;
  data.booking.offered_neighbourhoods=['b'];
  data.booking.offered_slots=[other];
  await mount(page,'calendar',data);
  await expect(page.locator('.slot')).toContainText('Sun · Lunch 1:00 PM · Indiranagar');
  expect(await page.evaluate(()=>window.sent.length)).toBe(0);
  await page.getByRole('button',{name:'Propose',exact:true}).click();
  expect(await page.evaluate(()=>window.sent[0].body)).toEqual({...other,week:52,cycle:1,neighbourhood:'b',accept_offer:true});
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBeTruthy();
});

test('partner accepts the reviewed topics and explicitly shares only one answer',async({page})=>{
 const question={key:'time_together',prompt:'A weekly date?',kind:'choice',options:['Comfortable','It depends','Let’s discuss','Not ready yet']};
 const proposal={id:'current',mine:false,accepted:false};
 await mount(page,'gate',{...base,proposal,asked:[question]});
 await expect(page.locator('form[data-answer]')).toHaveCount(0);
 await page.getByRole('button',{name:'Agree and answer'}).click();
 expect(await page.evaluate(()=>window.sent[0])).toEqual({path:'/api/v1/lock-ins/pair%2Fone/gate/accept-topics',body:{round:1,proposal_id:'current'}});
 await mount(page,'gate',{...base,proposal:{...proposal,accepted:true},asked:[question]});
 await expect(page.getByRole('radio')).toHaveCount(4);
 await page.getByLabel('It depends').check();
 await page.getByLabel('Note (optional)').fill('After work');
 const share=page.getByLabel(/Share my answer/);
 await expect(share).not.toBeChecked();
 await share.check();
 await page.getByRole('button',{name:'Save answer'}).click();
 expect(await page.evaluate(()=>window.sent[0].body)).toEqual({round:1,question_key:'time_together',value:'It depends\nAfter work',share_with_partner:true});
});
test('Any defaults to both shared areas without sending a single neighbourhood',async({page})=>{
 const slot={day:'Sun',meal_slot:'lunch'};
 const data={lock_in_id:'pair',editable:true,planning_week:52,cycle:1,
  alignment:{my_missing:[],partner_missing:[],mine:{},options:{diet:[],budget:[],cuisine:[]}},
  overlap:[slot],valid_slots:[slot],my_slots:[slot],date_neighbourhoods:{shared_names:['HSR Layout','Koramangala']},
  booking:{ready:true,search_all_shared:true,shared_neighbourhoods:['hsr-layout','koramangala'],
   neighbourhoods:[{id:'hsr-layout',name:'HSR Layout'},{id:'koramangala',name:'Koramangala'}]}};
 await mount(page,'calendar',data);
 await expect(page.locator('#proposed-area')).toHaveValue('');
 await page.locator('.confirm-slot').click();
 expect(await page.evaluate(()=>window.sent[0].body)).toEqual({...slot,week:52,cycle:1});
 await mount(page,'calendar',{...data,time_proposal:{...slot,id:'review-id',mine:false,neighbourhood:null}});
 await expect(page.getByText(/HSR Layout or Koramangala/).first()).toBeVisible();
 await page.getByRole('button',{name:'Accept and confirm'}).click();
 expect(await page.evaluate(()=>window.sent[0].body)).toEqual({...slot,week:52,cycle:1,proposal_id:'review-id'});
});

test('relationship review jumps to health and confirms the save without a second pause',async({page})=>{
 await page.setViewportSize({width:375,height:812});
 const keys=['intimacy_goals','vibes_to_keep_alive','love_language','communication_preference','appreciation_style',
  'physical_boundary','intimacy_pace','intimacy_importance','intimacy_notes','health_openness'];
 const answers=Object.fromEntries(keys.slice(0,-1).map(k=>[k,'Saved before']));
 await mount(page,'boundaries',{entry_keys:keys,answers,pacing:{visible:keys,health_open:true},
  options:{health_openness:['yes','when_relevant','prefer_not_yet']}},{returnTo:'gate',focusKey:'health_openness'});
 await expect(page.locator('.relationship-review details')).toHaveCount(4);
 await expect(page.locator('details[open] summary')).toContainText('Intimacy & health');
 await expect(page.getByText('9 of 10 saved')).toBeVisible();
 await page.getByLabel('When relevant').check();
 await page.locator('#answer-health_openness button').click();
 await expect(page.getByText('10 of 10 saved')).toBeVisible();
 expect(await page.evaluate(()=>window.sent[0])).toEqual({path:'/api/v1/profile/chemistry/entries/health_openness',body:{value:'when_relevant'}});
 await page.getByText(/Intimacy & health/).click();
 await expect(page.getByLabel('When relevant')).toBeChecked();
 await expect(page.locator('#answer-health_openness [data-answer-status]')).toContainText('Answer saved');
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBeTruthy();
});

test('a joint decision links to the conversation and exclusivity needs an explicit check',async({page})=>{
 await mount(page,'debrief',{resolution:'both_relationship',my_feedback:{decision:'relationship'}});
 await expect(page.locator('[data-nav=gate]')).toBeVisible();
 const d={...base,asked:[{key:'family_now',prompt:'Family now?'}],my_answers:{family_now:'Comfortable'},
  report:{complete:true},my_prerequisites:{met:true},may_confirm:true};
 await mount(page,'gate',d);
 await page.getByRole('button',{name:'Move to Relationship'}).click();
 expect(await page.evaluate(()=>window.sent)).toEqual([]);
 await page.getByLabel(/exclusive relationship/).check();
 await page.getByRole('button',{name:'Move to Relationship'}).click();
 expect(await page.evaluate(()=>window.sent[0].body)).toEqual({round:1,acknowledged:true});
});
