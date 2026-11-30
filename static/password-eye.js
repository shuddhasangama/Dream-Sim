// ui-ux 18 (web): show / hide password on the sign-in and account pages. The input keeps
// its autocomplete attribute; only its type flips. Loaded with the page's CSP nonce.
(function () {
  function paint(input, btn) {
    var shown = input.type !== 'password';
    btn.setAttribute('aria-label', shown ? 'Hide password' : 'Show password');
    btn.setAttribute('aria-pressed', shown ? 'true' : 'false');
    btn.textContent = shown ? 'Hide' : 'Show';
  }
  document.querySelectorAll('input[type="password"]').forEach(function (input) {
    var wrap = document.createElement('span');
    wrap.className = 'password-wrap';
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'password-eye';
    wrap.appendChild(btn);
    paint(input, btn);
    btn.addEventListener('click', function () {
      input.type = input.type === 'password' ? 'text' : 'password';
      paint(input, btn);
      input.focus();
    });
  });
})();
