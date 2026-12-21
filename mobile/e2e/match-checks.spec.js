// quick-fixes item 17 (owner, 2 Dec; markup changed, same intent): the match button now reads "Interested" (was "Like").
import {test,expect} from '@playwright/test';
import {signInMember} from './fixtures/auth.js';
async function signIn(page){await page.goto('/');await signInMember(page);await expect(page.getByRole('heading',{name:/^Preview$/})).toBeVisible();}
const tab=(page,name)=>page.locator('.p-tabbar').getByRole('button',{name,exact:true});
test('match card has dates, category, statuses and existing decisions',async({page})=>{
 await signIn(page);await tab(page,'Week').click();await page.locator('.p-event-card').filter({hasText:'Match 1'}).getByRole('button').first().click();
 await expect(page.locator('.match-checks')).toBeVisible();await expect(page.locator('.match-checks')).toContainText('Checked on 2026-11-03');await expect(page.locator('.match-checks')).not.toContainText('Employment');/* employment screening switched off: no employment result */await expect(page.getByText('Employment category: Self-employed',{exact:false})).toBeVisible();
 await expect(page.getByRole('button',{name:'Interested',exact:true})).toBeVisible();await expect(page.getByRole('button',{name:'Pass',exact:true})).toBeVisible();expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);await page.screenshot({path:'../outputs/match-checks-card-preview.png',fullPage:true});
 await page.getByRole('button',{name:'Pass',exact:true}).click();await page.locator('.confirm-sheet').getByRole('button',{name:'Pass',exact:true}).click();/* item 17: Pass asks for confirmation first */await expect(page.getByText(/Your decision: Pass/)).toBeVisible();
});
test('REACH keeps preference controls without redundant explanations',async({page})=>{
 await signIn(page);await tab(page,'Reach').click();
 await expect(page.locator('.reach-stats-only,[data-explainer="how-reach"]')).toHaveCount(0);
 await page.locator('.reach-filter-review > summary').click();
 await expect(page.locator('[data-chip=age]')).toBeVisible();
 await expect(page.locator('details.reach-extra-filters')).toHaveCount(0);
 await expect(page.locator('#reach-work-verification')).toHaveCount(0);
 await expect(page.locator('#health-reach-form')).toHaveCount(0);
});
test('Profession saves once and the removed sharing choice stays absent',async({page})=>{
 await signIn(page);
 await page.locator('[data-ring=stats]').click();await page.locator('[data-open-editor=stats]').click();
 const form=page.locator('#dashboard-stats-form');
    for(const key of ['work'])await form.locator(`#dashboard-stats-form-${key} > summary`).click();
 await expect(form.locator('[name=profession],[name=share_verification_summary]')).toHaveCount(0);
 await form.locator('label.chip-option',{has:page.locator('input[name=employment_category][value="Business owner"]')}).click();
 await form.getByRole('button',{name:'Save changes',exact:true}).click();
 await expect(form.locator('[data-form-status]')).toHaveText('Saved.');
 await page.locator('#p-close-editor').click();await page.locator('[data-open-editor=stats]').click();
 await expect(form.locator('input[name=employment_category][value="Business owner"]')).toBeChecked();
 await expect(form.locator('[name=profession],[name=share_verification_summary]')).toHaveCount(0);
});
