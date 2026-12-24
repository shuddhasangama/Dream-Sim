// The payment is already settled on the server: this only takes the member back to the app. The button
// does the same for browsers that do not follow an app link without a tap.
(function () {
  var root = document.getElementById('pay-return');
  if (!root || !root.dataset.back) return;
  if (root.dataset.back.indexOf('dhashu://pay/return?') === 0) window.location.href = root.dataset.back;
})();
