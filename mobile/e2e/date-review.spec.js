import {test, expect} from '@playwright/test';

test.use({viewport:{width:360,height:800}});
test('calendar offers one time across several areas, then only the partner can confirm', async ({page}) => {
  await page.goto('/');
  await page.evaluate(async () => {
    const screen = await import('/src/screens/calendar.js');
    const root = document.createElement('div');
    root.id='pair-calendar';
    document.body.prepend(root);
    const areas=[{id:'mg',name:'MG Road'},{id:'hsr',name:'HSR Layout'}];
    const times=[{day:'Sat',meal_slot:'coffee'}];
    const data={editable:true,lock_in_id:'pair',planning_week:52,cycle:1,valid_slots:times,
      my_slots:times,overlap:times,partner_submitted:true,
      partner_preferences:{slots:times,diet:'Vegetarian',cuisine:['Italian'],budget:['Any']},
      alignment:{mine:{},my_missing:[],partner_missing:[],options:{diet:[],budget:[],cuisine:[]}},
      booking:{ready:true,neighbourhoods:areas,shared_neighbourhoods:['mg','hsr']}};
    window.calls=[];
    const ctx={data,safe:String,journey:{clock:{day:'Thu',hour:14}},run:fn=>fn(),refreshJourney:async()=>{},
      session:{post:async (path,body)=>{
        window.calls.push({path,body});
        if(body.proposal_id) return {id:'agreed'};
        return {...data,time_proposal:{...body,mine:true,id:'proposal'}};
      }},
      patch:next=>{ctx.data=next;root.innerHTML=screen.render(ctx);screen.bind(root,ctx);}
    };
    window.otherSide=()=>ctx.patch({...data,time_proposal:{...ctx.data.time_proposal,mine:false}});
    ctx.patch(data);
  });
  const root=page.locator('#pair-calendar');
  await root.getByText('Your match’s preferences').click();
  await expect(root.getByText(/Italian/)).toBeVisible();
  await root.locator('#proposed-area').selectOption('hsr');
  await root.getByRole('button',{name:'Propose'}).click();
  await expect(root).toContainText('5:00 PM · HSR Layout');
  await expect(root).toContainText('Waiting for your match to confirm');
  await expect(root.locator('.confirm-slot')).toHaveCount(0);
  await page.evaluate(()=>window.otherSide());
  await root.getByRole('button',{name:'Accept and confirm'}).click();
  await expect(root).toContainText('Date plan saved');
  const expected={day:'Sat',meal_slot:'coffee',week:52,cycle:1,neighbourhood:'hsr'};
  expect(await page.evaluate(()=>window.calls.map(x=>x.body))).toEqual([expected,{...expected,proposal_id:'proposal'}]);
});

test('changing a greeting after signing keeps the confirmed time and both signatures', async ({page}) => {
  await page.goto('/');
  await page.evaluate(async () => {
    const screen=await import('/src/screens/plan.js');
    const root=document.createElement('div');
    root.id='plan-test';
    document.body.prepend(root);
    const boundaries={mine:'bow',partner:'namaste',override:null,default:'bow',options:['bow','namaste']};
    const data={id:'paired',status:'confirmed',datetime:'2027-06-11T17:00',my_signed:true,partner_signed:true,boundaries};
    const ctx={data,safe:v=>String(v??''),refreshJourney:async()=>{},run:fn=>fn(),
      session:{put:async (path,body)=>{
        window.sent={path,body};
        return {...data,boundaries:{...boundaries,mine:body.value,override:body.value}};
      }},
      patch:next=>{ctx.data=next;root.innerHTML=screen.render(ctx);screen.bind(root,ctx);}
    };
    ctx.patch(data);
  });
  const root=page.locator('#plan-test');
  await expect(root).toContainText('Namaste');
  await root.getByText('Change my greeting').click();
  await root.locator('[name=boundary]').selectOption({label:'Ask me first'});
  await root.getByText('Save for this date').click();
  await expect(root).toContainText('Greeting updated.');
  await expect(root).toContainText('5:00 PM');
  await expect(root.locator('.stat-row',{hasText:'signed'}).locator('strong')).toHaveText(['Yes','Yes']);
  expect(await page.evaluate(()=>window.sent)).toEqual({path:'/api/v1/date-plans/paired/boundary',body:{value:''}});
});
