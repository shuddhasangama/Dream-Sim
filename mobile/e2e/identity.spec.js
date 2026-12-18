import {test,expect} from '@playwright/test';

test('a signed date uses the Signzy live check with consent and returns to Done',async({page})=>{
 await page.goto('/');
 await page.evaluate(async()=>{
  const screen=await import('/src/screens/ceremony.js');
  const links=await import('/src/ui/deepLinks.js');
  window.route=links.parse('dhashu://agreement/face');
  const root=document.createElement('main');
  document.body.replaceChildren(root);
  const base='/api/v1/date-plans/date1/agreement';
  const face={enabled:true,operation:'liveness_secure',state:'not_started',can_request:true,
    reference_ready:true,consent_version:'v1',consent_text:'Test agreement only',user_message:'Ready'};
  const data={step:'face',identity:{enabled:true,status:'not_captured',live_check:face}};
  window.sent=[];
  const ctx={params:{planId:'date1'},data,safe:String,refreshJourney:async()=>{},
   faceBrowser:{addListener:async(_,cb)=>{window.closedCapture=cb;return {remove(){}};},open:async({url})=>{window.opened=url;}},
   run:async fn=>{await fn();paint();},patch:value=>{ctx.data=value;},
   session:{get:async path=>{if(path!==base)throw Error(path);return data;},post:async(path,body)=>{
    window.sent.push({path,body});
    if(path===base+'/liveness')return Object.assign(face,{state:'awaiting_capture',session_id:'flow1',can_complete:true,
      capture_url:'https://liveliness-preproduction.signzy.app/example'});
    if(path===base+'/liveness/complete')return Object.assign(face,{state:'matched',can_complete:false});
    if(path===base+'/steps' && face.state==='matched')return {complete:true,step:'done',partner_complete:true};
    throw Error(path);
   }}};
  function paint(){root.innerHTML=screen.render(ctx);screen.bind(root,ctx);}
  paint();
 });
 expect(await page.evaluate(()=>window.route.kind)).toBe('agreement-return');
 await expect(page.locator('#identity-camera')).toHaveCount(0);
 await page.locator('#face-match-start').click();
 expect(await page.evaluate(()=>window.sent)).toEqual([]);
 await page.locator('#face-match-consent').check();
 await page.locator('#face-match-start').click();
 await expect(page.locator('#face-hosted-complete')).toBeVisible();
 expect(await page.evaluate(()=>window.opened)).toBe('https://liveliness-preproduction.signzy.app/example');
 await page.evaluate(()=>window.closedCapture());
 await expect(page.getByRole('heading',{name:'All set'})).toBeVisible();
 const base='/api/v1/date-plans/date1/agreement';
 expect(await page.evaluate(()=>window.sent)).toEqual([
  {path:base+'/liveness',body:{consent:true,consent_version:'v1'}},
  {path:base+'/liveness/complete',body:{session_id:'flow1'}},
  {path:base+'/steps',body:{step:'face'}}
 ]);
});

async function mount(page,cancel=false){
 await page.goto('/');
 await page.evaluate(async(cancel)=>{
  const screen=await import('/src/screens/identity.js');
  const root=document.createElement('main');root.className='container';document.body.replaceChildren(root);
  window.sent=[];
  const data={enabled:true,status:'not_captured',consent_text:'I consent to private storage and BGV review.',consent_version:'identity-image-v1'};
  const ctx={data,safe:v=>String(v??''),session:{post:async(path,body)=>{if(window.failSave){window.failSave=false;throw Error("offline");} window.sent.push({path,body});}},run:async fn=>{try{await fn();}catch(e){if(e.message!=="offline")throw e;}}};
  root.innerHTML=screen.render(ctx);
  screen.bindPanel(root,ctx,data,async()=>{},async()=>{
   if(cancel)throw new Error('User cancelled');
   const canvas=document.createElement('canvas');canvas.width=320;canvas.height=400;
   return {dataUrl:canvas.toDataURL('image/jpeg')};
  });
 },cancel);
}
test('capture preview stays local until explicit consent and save',async({page})=>{
 await page.setViewportSize({width:375,height:812});await mount(page);
 await expect(page.getByRole('button',{name:'Save private image'})).toBeDisabled();
 await page.getByRole('button',{name:'Take a face photo'}).click();
 await expect(page.getByAltText('Review your identity image before uploading')).toBeVisible();
 expect(await page.evaluate(()=>window.sent)).toEqual([]);
 await expect(page.getByRole('button',{name:'Save private image'})).toBeDisabled();
 expect(await page.evaluate(()=>window.sent)).toEqual([]);
 await page.getByRole('checkbox').check();
 await page.getByRole('button',{name:'Save private image'}).click();
 const sent=await page.evaluate(()=>window.sent);
 expect(sent).toHaveLength(1);expect(sent[0].body.consent).toBe(true);
 expect(sent[0].body.image).toContain('data:image/jpeg;base64,');
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
});
test('cancelling camera does not upload or strand the capture control',async({page})=>{
 await mount(page,true);await page.getByRole('button',{name:'Take a face photo'}).click();
 await expect(page.getByRole('button',{name:'Take a face photo'})).toBeEnabled();
 await expect(page.getByRole('button',{name:'Save private image'})).toBeDisabled();
 expect(await page.evaluate(()=>window.sent)).toEqual([]);
});
test('retaking the photo requires fresh consent and a failed save can be retried',async({page})=>{
 await mount(page);
 const save=page.locator('#identity-upload');
 const consent=page.locator('#identity-form input');
 await page.locator('#identity-camera').click();
 await consent.check();
 await expect(save).toBeEnabled();
 await page.getByRole('button',{name:'Retake photo'}).click();
 await expect(consent).not.toBeChecked();
 await expect(save).toBeDisabled();
 await consent.check();
 await page.evaluate(()=>{ window.failSave=true; });
 await save.click();
 await expect(page.locator('#identity-note')).toContainText('Upload not confirmed');
 await expect(page.locator('#identity-preview')).toBeVisible();
 await expect(save).toBeEnabled();
 await save.click();
 await expect(page.locator('#identity-preview')).toBeHidden();
 expect(await page.evaluate(()=>window.sent.length)).toBe(1);
});

for (const outcome of ['matched','mismatch','review']) {
 test('Signzy consent and agreement completion with '+outcome,async({page})=>{
  await page.goto('/');
  await page.evaluate(async outcome=>{
   const screen=await import('/src/screens/ceremony.js');
   const root=document.createElement('main');
   document.body.replaceChildren(root);
   window.sent=[];
   const view=state=>({step:'face',identity:{enabled:true,status:'captured',agreement_match:{
    state,sandbox:true,consent_text:'Compare these photos',consent_version:'v1',reference:'pair'
   }}});
   const ctx={params:{planId:'one'},safe:v=>String(v??''),data:view('ready'),
    run:async fn=>{ctx.busy=true;paint();try{await fn();}finally{ctx.busy=false;paint();}},
    refreshJourney:async()=>{},patch:data=>{ctx.data=data;},
    session:{get:async()=>view(outcome),post:async(path,body)=>{
     window.sent.push({path,body});
     return path.endsWith('/face-match')?view('pending'):{step:'done',complete:true};
    }}};
   function paint(){root.innerHTML=screen.render(ctx);screen.bind(root,ctx);}
   paint();
  },outcome);
  const button=page.getByRole('button',{name:'Compare and finish'});
  await expect(button).toBeDisabled();
  await page.locator('#compare-face input').check();
  expect(await page.evaluate(()=>window.sent)).toEqual([]);
  await button.click();
  await expect(page.locator('#compare-progress')).toContainText('Signzy is comparing');
  const base='/api/v1/date-plans/one/agreement';
  const sent=[{path:base+'/face-match',body:{consent:true,consent_version:'v1',reference:'pair'}}];
  if(outcome==='matched'){
   await expect(page.getByRole('heading',{name:'All set'})).toBeVisible();
   sent.push({path:base+'/steps',body:{step:'face'}});
  }else{
   await expect(page.locator('#compare-progress')).toContainText('hello@dhashu.com');
   await expect(page.locator('#do-face')).toHaveCount(0);
  }
  expect(await page.evaluate(()=>window.sent)).toEqual(sent);
 });
}
