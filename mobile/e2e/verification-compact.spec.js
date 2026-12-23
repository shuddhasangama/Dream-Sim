// bgv-results 6b (owner, 2 Dec redesign; deliberately changed): "To do" is now "Your turn" for the current step, "Locked" is "Not started", "In progress" is "Working…" or "Waiting for our team".
import {test,expect} from '@playwright/test';
const fixture={employment_check_enabled:true,enabled:true,environment:'preproduction',bundle:{enabled:true,consented:true,employer_declared:true,pan_state:'received',mobile_available:true,declared_age:34},digilocker:{enabled:true,session:{state:'complete',reference_photo_available:true,identity:{name:'Arjun Mehta',age:42,dob:'1984-01-01',document_address:'SYNTHETIC DOCUMENT ADDRESS'}}},results:[{operation:'current_employer',environment:'preproduction',state:'processing',message:'Confirming your declared employer'},{operation:'individual_result',environment:'preproduction',state:'needs_review',message:'Result received for review'},{operation:'fir_search',environment:'preproduction',state:'queued',message:'Checking available records'}]};
async function preview(page,data=fixture){
 await page.goto('/');await page.getByLabel('Phone number').waitFor();
 await page.evaluate(async data=>{
  const {render}=await import('/src/screens/verification.js');
  const safe=v=>String(v??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
  document.querySelector('#app').innerHTML=render({data,safe});
 },data);
}
test('compact verification fits a narrow screen and keeps private address collapsed',async({page})=>{
 await preview(page);
 // dec3 phone fixes C (owner, 3 Dec; deliberately changed): 6 checklist rows (Name, Age, Document address, Employment,
 // Criminal court, FIR). The live face check is step 3 with its own card, so its duplicate row here is gone.
 await expect(page.locator('.bgv-row')).toHaveCount(6);
 await expect(page.locator('.verify-steps > li')).toHaveCount(5);
 await expect(page.getByText('SYNTHETIC DOCUMENT ADDRESS')).not.toBeVisible();
 const row=label=>page.locator('.bgv-row').filter({has:page.locator('.bgv-label',{hasText:new RegExp('^'+label+'$')})});
 // was 'Review age': the age difference now shows Needs attention with a plain sentence.
 await expect(row('Age').locator('.bgv-badge')).toHaveText('Needs attention');
 // verify-screen-reorg: the sentence is on the main screen (outside the fold); the Age row sits inside "View document details"
 await expect(page.locator('.verify-age-alert')).toBeVisible();
 await expect(page.locator('.verify-age-alert')).toContainText('Your profile age is different. Your profile now uses your Aadhaar age.');
 await expect(page.locator('#verification-details .bgv-row')).toHaveCount(3);
 await expect(row('Age')).toContainText('profile says 34');
 // was 'Setup needed': the live face step not started yet is now To do.
 // the face check not taken yet: its step card and the stepper say the same thing (the member's turn, not done)
 const faceStep=(await page.locator('.verify-step[data-step="face"] .bgv-badge').textContent()).trim();
 expect(['Your turn','Not started']).toContain(faceStep);
 await expect(page.locator('#verification-face .bgv-badge').first()).toHaveText(faceStep);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 await page.screenshot({path:'../outputs/bgv-compact-preview.png',fullPage:true});
 await page.locator('#verification-details > summary').click();
 await expect(page.getByText('SYNTHETIC DOCUMENT ADDRESS')).toBeVisible();
 await page.setViewportSize({width:320,height:740});
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});
test('legacy Aadhaar identity asks for screening consent without manual PAN entry',async({page})=>{
 await preview(page,{...fixture,bundle:{enabled:true,consented:false,employer_declared:false,pan_state:'not_requested',consent_text:'Synthetic screening consent'},results:[]});
 await expect(page.getByRole('button',{name:'Start relevant checks'})).toBeVisible();
 await expect(page.locator('input[name=panNumber],input[name=address]')).toHaveCount(0);
 await expect(page.locator('input[name=consent]')).not.toBeChecked();
});

test('exact checks and source employment history have distinct outcomes',async({page})=>{
 await preview(page,{...fixture,results:[{operation:'current_employer',environment:'preproduction',state:'history_available',message:'Last recorded employer: Synthetic Ltd (20 May 2021 to 23 May 2022; 1 year, 3 days). This historical record does not establish your current employment status.'},{operation:'individual_result',environment:'preproduction',state:'verified',message:'Verified: completed exact search returned zero cases.'},{operation:'fir_result',environment:'preproduction',state:'needs_review',message:'Exact search returned 2 case candidate(s). Review is required before this check can be verified.'}]});
 // ci-fix (B2 replaced the labels): the three outcomes stay visibly distinct.
 const row=label=>page.locator('.bgv-row').filter({has:page.locator('.bgv-label',{hasText:new RegExp('^'+label+'$')})});
 // was 'History found': the earlier employment record has its own sentence (and is not Done).
 await expect(row('Employment record')).toContainText('We found an earlier employment record.');
 await expect(row('Employment record').locator('.bgv-badge')).toHaveText('Waiting for our team');   // our team reviews an earlier employment record
 // was 'Verified': the exact zero-result search shows Done.
 await expect(row('Criminal court').locator('.bgv-badge')).toHaveText('Done');
 // the result held for review shows Needs attention.
 await expect(row('FIR check').locator('.bgv-badge')).toHaveText('Waiting for our team');   // held for team review: the member has nothing to do
 await expect(page.getByText(/1 year, 3 days/)).not.toBeVisible();                       // verify-screen-reorg: the Background checks fold starts closed
 await page.locator('#verification-checks > summary').click();
 await expect(page.getByText(/1 year, 3 days/)).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 await page.screenshot({path:'../outputs/bgv-exact-history-preview.png',fullPage:true});
});
