// payments-verify A2: the status side of the hosted payment page (templates/pay_checkout.html). PayU's own
// page opens from pay_payu.html; this page is shown when there is nothing to open: the step is already
// paid (back to the app), or the checkout could not start (say so, never a provider error).
(function () {
  var root = document.getElementById('pay');
  var status = document.getElementById('pay-status');
  var button = document.getElementById('pay-open');
  var back = document.getElementById('pay-back');
  if (!root || !status) return;
  var purchase = root.dataset.purchase || '';
  var returnTo = function (state) { return 'dhashu://pay/return?purchase=' + encodeURIComponent(purchase) + '&state=' + encodeURIComponent(state); };
  var finish = function (state) {
    back.href = returnTo(state);
    window.setTimeout(function () { window.location.href = returnTo(state); }, 900);
  };
  if (root.dataset.already) { finish('paid'); return; }
  status.textContent = 'Secure checkout could not open. Go back to DhaShu and try again.';
  back.href = returnTo('failed');
  if (button) button.hidden = true;
})();
