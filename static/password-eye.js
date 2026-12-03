// ui-ux 18 (web): show / hide password on the sign-in and account pages. The input keeps
// its autocomplete attribute; only its type flips. Loaded with the page's CSP nonce.
// dec3 phone fixes P (owner, 3 Dec): our own eye icon inside the field (no text), vertically centred,
// a 44 px tap area; the button's name says what a tap does ('Show password' / 'Hide password').
(function () {
  var NS = 'http://www.w3.org/2000/svg';
  var EYE = 'M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12z';
  function icon(shown) {
    var svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('focusable', 'false');
    svg.setAttribute('class', 'password-eye-icon');
    var parts = [['path', {d: EYE}], ['circle', {cx: '12', cy: '12', r: '3'}]];
    if (shown) parts.push(['path', {d: 'M4 4l16 16'}]);
    parts.forEach(function (p) {
      var el = document.createElementNS(NS, p[0]);
      Object.keys(p[1]).forEach(function (k) { el.setAttribute(k, p[1][k]); });
      el.setAttribute('fill', 'none');
      el.setAttribute('stroke', 'currentColor');
      el.setAttribute('stroke-width', '1.8');
      el.setAttribute('stroke-linecap', 'round');
      el.setAttribute('stroke-linejoin', 'round');
      svg.appendChild(el);
    });
    return svg;
  }
  function paint(input, btn) {
    var shown = input.type !== 'password';
    btn.setAttribute('aria-label', shown ? 'Hide password' : 'Show password');
    btn.setAttribute('aria-pressed', shown ? 'true' : 'false');
    while (btn.firstChild) btn.removeChild(btn.firstChild);
    btn.appendChild(icon(shown));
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
