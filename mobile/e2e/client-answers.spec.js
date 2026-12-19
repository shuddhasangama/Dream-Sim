import {test,expect} from '@playwright/test';
import {signInMember, signUpWithCode} from './fixtures/auth.js';
// Client answers (DhaShu meeting, 27 Nov 2026), as a member sees them in the app.

async function signIn(page){await page.goto('/');await signInMember(page);}

test('Custom keeps the four supported pillars without a free-text pillar',async({page})=>{
 await page.goto('/');await page.getByRole('button',{name:'Sign up',exact:true}).click();await signUpWithCode(page);
 await page.getByRole('button',{name:'Customise your plan',exact:true}).click();
 await expect(page.getByLabel('Name a pillar of your own')).toHaveCount(0);
 await expect(page.getByRole('button',{name:'Add pillar',exact:true})).toHaveCount(0);
 await expect(page.locator('.signup-pillar-tile')).toHaveCount(4);
 await page.locator('input[data-signup-pillar="Travel together"]').check();
 await page.getByRole('button',{name:'Continue to Stats'}).click();
 await expect(page.getByRole('heading',{name:'Step 2 of 4 · Stats'})).toBeVisible();
});

test('answer 4: Chemistry shows how many activities are sorted against the minimum of 4',async({page})=>{
 await signIn(page);
 await page.locator('[data-ring=chemistry]').click();await page.locator('[data-open-editor=chemistry]').click();
 await expect(page.locator('#activity-count')).toContainText(/Sorted \d+ of at least 4 activities/);
});

test('answer 6: height in centimetres only',async({page})=>{
 await signIn(page);
 await page.locator('[data-ring=stats]').click();await page.locator('[data-open-editor=stats]').click();
 const cm=page.locator('input[name=height_cm]').first();
 await page.locator('#dashboard-stats-form-lifestyle > summary').click();
 await expect(page.locator('input[name=height_ft], input[name=height_in]')).toHaveCount(0);
 await cm.fill('170');
 await expect(cm).toHaveValue('170');
 await expect(page.getByText('140–210 cm').first()).toBeVisible();
});

test('answer 8: Settings shows the support email',async({page})=>{
 await signIn(page);await page.locator('#profile-settings').click();
 await expect(page.locator('.support-line a')).toHaveAttribute('href','mailto:hello@dhashu.com');
});

test('owner decision 28 Nov: Custom plan can skip Emotional intimacy',async({page})=>{
 await page.goto('/');await page.getByRole('button',{name:'Sign up',exact:true}).click();await signUpWithCode(page);
 await page.getByRole('button',{name:'Customise your plan',exact:true}).click();
 await expect(page.getByText('On the Custom plan, Emotional intimacy is optional.')).toBeVisible();
 await page.locator('[data-signup-pillar="Kids"]').check();
 await page.locator('[data-signup-choice="Intimacy"][value="Physical"]').check();
 await page.locator('[data-signup-choice="Intimacy"][value="Emotional"]').uncheck();
 await expect(page.locator('[data-signup-plan="custom"]')).toHaveAttribute('aria-pressed','true');
 await page.getByRole('button',{name:'Continue to Stats'}).click();
 await expect(page.getByRole('heading',{name:'Step 2 of 4 · Stats'})).toBeVisible();
});
test('Family keeps Emotional intimacy required',async({page})=>{
 await page.goto('/');await page.getByRole('button',{name:'Sign up',exact:true}).click();await signUpWithCode(page);
 await page.getByRole('button',{name:'Family',exact:true}).click();
 await expect(page.locator('[data-signup-choice="Intimacy"][value="Emotional"]')).toBeChecked();
 await expect(page.locator('[data-signup-choice="Intimacy"][value="Emotional"]')).toBeDisabled();
});
