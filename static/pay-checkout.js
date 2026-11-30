// payments-verify A2: hosted Razorpay Standard Checkout, opened from the app in the
// in-app browser. Card / UPI / bank details stay inside Razorpay's own frame. On success
// the three Razorpay fields go to our server, which checks the signature and the payment
// before anything is granted; then the member returns to the app (dhashu://pay/return).
(function () {
  var root = document.getElementById('pay');
  var status = document.getElementById('pay-status');
  var button = document.getElementById('pay-open');
  var back = document.getElementById('pay-back');
  if (!root || !status) return;
  var token = root.dataset.token;
  var purchase = root.dataset.purchase || '';
  var options = {};
  try { options = JSON.parse(document.getElementById('pay-options').textContent || '{}'); } catch (e) { options = {}; }
  var returnTo = function (state) { return 'dhashu://pay/return?purchase=' + encodeURIComponent(purchase) + '&state=' + encodeURIComponent(state); };
  var show = function (text, state) {
    status.textContent = text;
    if (state) { back.href = returnTo(state); }
  };
  var post = function (path, body) {
    return fetch(path + encodeURIComponent(token), {method: 'POST', credentials: 'omit', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)})
      .then(function (r) { return r.json().catch(function () { return {}; }); });
  };
  var finish = function (state) {
    back.href = returnTo(state);
    window.setTimeout(function () { window.location.href = returnTo(state); }, 900);
  };
  if (root.dataset.already) { finish('paid'); return; }
  if (!options || !options.key || typeof window.Razorpay !== 'function') {
    show('Secure checkout could not open. Go back to DhaShu and try again.', 'failed');
    if (button) button.hidden = true;
    return;
  }
  var open = function () {
    if (button) button.disabled = true;
    show('Opening secure checkout…');
    var checkout = new window.Razorpay(Object.assign({}, options, {
      retry: {enabled: true},
      handler: function (response) {
        show('Confirming your payment…');
        post('/pay/verify/', {
          razorpay_payment_id: response.razorpay_payment_id,
          razorpay_signature: response.razorpay_signature,
          razorpay_order_id: response.razorpay_order_id,
          razorpay_subscription_id: response.razorpay_subscription_id,
        }).then(function (answer) {
          var state = (answer && answer.data && answer.data.state) || 'pending';
          show(state === 'paid' || state === 'waiting_for_match' ? 'Paid. Taking you back to DhaShu…' : 'Payment received. We are confirming it…', state);
          finish(state);
        }).catch(function () { show('We are confirming your payment. Go back to DhaShu to see it.', 'pending'); finish('pending'); });
      },
      modal: {
        ondismiss: function () {
          if (button) button.disabled = false;
          post('/pay/outcome/', {outcome: 'cancelled'}).catch(function () {});
          show('Payment cancelled. Nothing was charged.', 'cancelled');
        },
      },
    }));
    checkout.on('payment.failed', function (response) {
      var code = response && response.error && /^[A-Z_]{1,64}$/.test(response.error.code || '') ? response.error.code : undefined;
      post('/pay/outcome/', {outcome: 'failed', code: code}).catch(function () {});
      show('The payment did not go through. You can try again.', 'failed');
    });
    checkout.open();
  };
  if (button) button.addEventListener('click', open);
  open();
})();
