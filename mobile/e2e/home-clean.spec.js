import {test,expect} from '@playwright/test';
test('Home bounds avatar, keeps disclosures in Stats and locks the avatar after one selection',async({page})=>{
 await page.setViewportSize({width:390,height:844});await page.goto('/');
 await page.evaluate(async()=>{
  const home=await import('/src/screens/home.js'),stats=await import('/src/statsFields.js');
  const root=document.querySelector('#app');
  const photo='data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1536"><rect width="1024" height="1536" fill="#d9b87c"/></svg>');
  const ctx={journey:{user:{user_id:'synthetic',display_name:'Example Person'},own_avatar:{photo}},safe:x=>String(x??''),busy:false,folds:{vision:{data:{goals:[]}},chemistry:{data:{}}},statsSummary:{rows:[]},statsFields:stats,
   session:{get:async path=>path.endsWith('/personal')?{categories:{mobility:'Mobility'},ethnicity_options:['Indian'],ethnicity:[],health:{}}:{rows:[{key:'ethnicity',editable:true,value:[]}],options:{ethnicity:['Indian']}}},
   navigateTo:key=>window.destination=key,setDashboardStats:value=>{ctx.dashboardStats=value;},run:async fn=>{await fn();paint();}};
  const paint=()=>{root.innerHTML=home.render(ctx);home.bind(root,ctx);};paint();window.avatarPhoto=photo;
 });
 const avatar=page.getByRole('button',{name:'View your avatar'});await expect(avatar).toBeVisible();
 const bounds=await avatar.boundingBox();expect(bounds.width).toBeCloseTo(52,3);expect(bounds.height).toBeCloseTo(52,3);
 const image=await avatar.locator('img').boundingBox();expect(image.width).toBeCloseTo(52,3);expect(image.height).toBeCloseTo(52,3);
 await expect(page.getByText('Private identity check',{exact:true})).toHaveCount(0);await expect(page.locator('#portrait-file')).toHaveCount(0);
 await expect(page.getByText('Ethnicity / cultural background',{exact:true})).toHaveCount(0);
 await page.screenshot({path:'../outputs/home-clean.png',fullPage:true});
 await avatar.click();expect(await page.evaluate(()=>window.destination)).toBe('avatar');
 await page.locator('[data-ring=stats]').click();await page.getByRole('button',{name:/Review Stats/}).click();
 await page.locator('#dashboard-stats-form-background > summary').click();
 await expect(page.locator('input[name=ethnicity]')).toHaveCount(1);
 await page.locator('#dashboard-stats-form-lifestyle > summary').click();
 await expect(page.locator('summary',{hasText:'Health & accessibility'})).toBeVisible();
 await expect(page.locator('#portrait-file')).toHaveCount(0);
 await page.evaluate(async()=>{
  const flow=await import('/src/screens/avatar.js');
  const root=document.querySelector('#app');
  const options=[window.avatarPhoto,window.avatarPhoto.replace('d9b87c','c88f60')];
  let data={enabled:true,state:'ready',selected:null,options,avatar:null};
  window.accepted=[];
  const session={post:async(path,body)=>{
   window.accepted.push({path,body});
   return {enabled:true,state:'accepted',selected:body.index,options:[],avatar:{photo:options[body.index]}};
  }};
  const paint=()=>{
   root.innerHTML=flow.render({data,safe:x=>String(x??'')});
   flow.bind(root,{data,session,run:async fn=>fn(),patch:next=>{data=next;paint();}});
  };
  paint();
 });
 await expect(page.locator('[data-avatar-accept]')).toHaveCount(2);
 const second=await page.getByAltText('Avatar option 2').getAttribute('src');
 await page.locator('[data-avatar-accept="1"]').click();
 await expect(page.getByAltText('Your selected avatar')).toHaveAttribute('src',second);
 expect(await page.evaluate(()=>window.accepted)).toEqual([{path:'/api/v1/profile/avatar/accept',body:{index:1}}]);
 await expect(page.locator('[data-avatar-accept]')).toHaveCount(0);
 await expect(page.locator('#avatar-generate')).toHaveCount(0);
 await expect(page.locator('#avatar-camera')).toHaveCount(0);
});
