// PayU hosted checkout: post the signed form once. If the member comes back with the browser's Back
// button the page shows the button again instead of silently reopening the payment.
(function () {
  var form = document.getElementById('pay-form');
  var button = document.getElementById('pay-open');
  var text = document.getElementById('pay-status-text');
  var status = document.getElementById('pay-status');
  if (!form || !button) return;
  var sent = false;
  var waiting = function (on, words) {
    button.disabled = on;
    if (status) status.classList.toggle('pay-opening', on);
    if (text) text.textContent = words;
  };
  form.addEventListener('submit', function (event) {
    if (sent) { event.preventDefault(); return; }
    sent = true;
    waiting(true, 'Opening PayU secure checkout…');
    // Still here after 15 seconds: the network dropped before PayU answered. Nothing was paid on this page.
    window.setTimeout(function () { sent = false; waiting(false, 'PayU did not open. Check your connection and tap Pay securely.'); }, 15000);
  });
  window.addEventListener('pageshow', function (event) {
    if (event.persisted) { sent = false; waiting(false, 'Tap Pay securely to continue, or go back to DhaShu.'); }
  });
  var entry = window.performance && performance.getEntriesByType ? performance.getEntriesByType('navigation')[0] : null;
  if (entry && entry.type === 'back_forward') { waiting(false, 'Tap Pay securely to continue, or go back to DhaShu.'); return; }
  if (form.requestSubmit) form.requestSubmit(); else button.click();
})();
