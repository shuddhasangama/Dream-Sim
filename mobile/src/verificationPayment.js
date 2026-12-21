// The verification payment card outside the app's checkout flow (screens/verification.js uses payCard for
// test and live billing, flow 'checkout'). The older sandbox test link is retired on the server: this only
// shows a legacy tester's recorded access, or the server's message. Nothing here opens a payment.
export function render(data,safe){
 if(!data?.required)return '';
 if(data.can_begin&&data.state==='test_access')return '<section class="card verification-payment"><h2>Begin verification</h2><p role="status">Test access enabled · ₹0 charged.</p></section>';
 if(data.can_begin)return '<section class="card verification-payment"><h2>Verification payment</h2><p role="status">Confirmed.</p></section>';
 return `<section class="card verification-payment"><h2>Begin verification</h2><p>${safe(data.message||'Verification payment is not available right now. Check for updates.')}</p></section>`;
}
// Kept so the screen's bind step stays the same; there is nothing to start here any more.
export function bind(){}
