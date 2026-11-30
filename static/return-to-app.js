// payments-verify B4: send the member straight back into the app after DigiLocker.
(function () {
  var root = document.getElementById('return');
  var link = root && root.dataset.link;
  if (link && /^dhashu:\/\//.test(link)) { window.setTimeout(function () { window.location.href = link; }, 300); }
})();
