// signup-pay: web Chemistry rows follow the answer as it changes (same chosen look as the app).
document.addEventListener('change', function (e) {
  var input = e.target;
  if (!input || input.type !== 'radio' || !/^act__/.test(input.name || '')) return;
  var row = input.closest('.activity-row');
  if (!row) return;
  row.classList.add('is-chosen');
  var m = row.querySelector('.activity-mark');
  // chemistry-ui: the header counter follows too ("3 of 4 chosen", then "N chosen").
  var count = document.getElementById('chem-web-count');
  if (count) { var n = document.querySelectorAll('.activity-row.is-chosen').length, min = Number(count.getAttribute('data-min')) || 4; count.textContent = n >= min ? n + ' chosen' : n + ' of ' + min + ' chosen'; }
  if (m) { m.classList.add('is-on'); m.innerHTML = '<svg class="icon icon-check" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.2 4.2L19 7"/></svg>'; m.setAttribute('aria-label', 'Chosen'); }
});
