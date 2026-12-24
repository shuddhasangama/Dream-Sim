// payments-verify B4 + bgv-results 6c: send the member straight back into the app after DigiLocker
// or the Signzy live face check. Android: the intent:// link (Chrome allows it, and falls back to
// this page with ?app=missing when the app is not installed). Others: dhashu://. One automatic
// try; Chrome may block it without a tap, so the large "Return to DhaShu" button stays.
(function () {
  var root = document.getElementById('return');
  if (!root) return;
  if (root.dataset.missing === 'true') {
    // Try the scheme once if the Android package redirect failed. No fallback loop.
    if (root.dataset.link === 'dhashu://agreement/face') window.location.href = root.dataset.link;
    return;
  }
  var scheme = root.dataset.link || '';
  var intent = root.dataset.intent || '';
  if (!/^dhashu:\/\//.test(scheme) || (intent && !/^intent:\/\//.test(intent))) return;
  var android = /Android/i.test(navigator.userAgent || '');
  var target = android && intent ? intent : scheme;
  var button = document.getElementById('return-open');
  if (button) button.setAttribute('href', target);
  if (scheme === 'dhashu://agreement/face') window.location.href = target;
  else window.setTimeout(function () { window.location.href = target; }, 300);
})();
