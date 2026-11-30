// bug-children / bug-reach (web pages): "Number of children" only after "Yes" (hidden AND
// disabled otherwise, so it is never submitted and the server clears a stale count), and
// after a refused save the first error is scrolled to and focused. Progressive
// enhancement: the server rules (onboarding.validate_stats, evolution_service.save_stats)
// stay the authority.
document.querySelectorAll('form').forEach(function (form) {
  var answer = form.querySelector('[name="has_children"]');
  var cell = form.querySelector('[data-children-count]');
  if (answer && cell) {
    answer.addEventListener('change', function () {
      var yes = answer.value === 'Yes';
      var input = cell.querySelector('input,select');
      cell.hidden = !yes;
      if (input) { input.disabled = !yes; if (!yes) input.value = ''; }
    });
  }
});
var firstError = document.querySelector('[data-form-status][role="alert"]');
if (firstError) {
  firstError.scrollIntoView({block: 'center'});
  var save = firstError.closest('form') && firstError.closest('form').querySelector('.btn-save,[type="submit"]');
  if (save) save.focus({preventScroll: true});
}
