import {test,expect} from '@playwright/test';
// The sandbox test-payment link is retired (the server answers 410). The card only shows a legacy tester's
// recorded access, or the server's message; it never offers a payment button and never calls the server.
for(const [name,payment,text] of [
 ['legacy test access lets verification begin',{required:true,enabled:true,can_begin:true,state:'test_access'},'Test access enabled · ₹0 charged.'],
 ['retired sandbox shows the server message and no pay button',{required:true,enabled:false,can_begin:false,state:'unavailable',message:'The sandbox test payment is retired. Verification is paid through the app in test or live billing.'},'The sandbox test payment is retired. Verification is paid through the app in test or live billing.'],
])test(name,async({page})=>{
 await page.goto('/');
 await page.evaluate(async(payment)=>{
  const screen=await import('/src/screens/verification.js'),card=await import('/src/verificationPayment.js');
  const root=document.querySelector('#app'),safe=x=>String(x??'');
  const data={enabled:true,payment,digilocker:{enabled:true,consent_text:'I agree to share Aadhaar details and available PAN records.'},results:[]};
  window.paymentCalls=[];
  const session={post:async path=>{window.paymentCalls.push(path);return {};}};
  root.innerHTML=screen.render({data,safe,busy:false});card.bind(root,{session,run:async fn=>fn()},data.payment,async()=>{});
 },payment);
 await expect(page.getByRole('button',{name:/test payment/i})).toHaveCount(0);
 await expect(page.getByText(text,{exact:true})).toHaveCount(1);   // it may sit inside a closed step fold
 expect(await page.evaluate(()=>window.paymentCalls)).toEqual([]);
});
