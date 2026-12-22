// REACH: every filter is one row — a name, an Any switch, and (for a
// range) a slider. Switching Any, dragging a slider or pressing "Any for
// everything" all post to the backend and get the SAME full state back,
// so the counts on screen can never disagree with what is saved.
//
// 2026-09-10: the numbers are patched in place rather than the rows being
// rebuilt. Re-rendering the list would destroy the slider you are holding
// and reset a <details> you had opened.

const areaForm = document.getElementById("reach-date-areas");
if (areaForm) {
  const panel = areaForm.closest("details");
  document.querySelector('[href="#filter-neighbourhoods"]')?.addEventListener("click", () => { panel.open = true; });
  areaForm.addEventListener("submit", async event => {
    event.preventDefault();
    const values = new FormData(areaForm).getAll("area");
    if (!values.length) return showReachError(areaForm, "Choose date areas or Any.");
    try {
      await postReach("/reach/set-choices", {field:"neighbourhoods", selected_values:values});
      location.reload();
    } catch (err) { showReachError(areaForm, err.message); }
  });
}

const maritalForm = document.getElementById("reach-marital-history");
maritalForm?.addEventListener("submit", async event => {
  event.preventDefault();
  const values = event.submitter?.name === "any" ? [] : new FormData(maritalForm).getAll("history");
  try {
    await postReach("/reach/set-choices", {field:"marital_history", selected_values:values});
    maritalForm.closest("details").open = false;
  } catch (err) { showReachError(maritalForm, err.message); }
});

function renderReach(data) {
  const history = data.partner_choices?.find(choice => choice.field === "marital_history");
  if (maritalForm && history) {
    maritalForm.closest("details").querySelector(".filter-readout").textContent =
      history.ignored ? "Any" : history.selected.join(", ");
    for (const input of maritalForm.querySelectorAll("input")) {
      input.checked = !history.ignored && history.selected.includes(input.value);
    }
  }
  const mutualEl = document.getElementById("mutual-open");
  if (!mutualEl) return;
  const fitsEl = document.getElementById("fits-filters");
  const noMatchesEl = document.getElementById("no-matches-note");

  mutualEl.textContent = data.counts.mutual_open;
  if (fitsEl) fitsEl.textContent = data.counts.fits_user_filters;
  if (noMatchesEl) noMatchesEl.hidden = !data.counts.no_realistic_matches;

  (data.filters || []).forEach((f) => {
    const box = document.querySelector('.filter-any[data-filter="' + f.name + '"]');
    if (!box) return;
    const row = box.closest(".filter");
    box.checked = f.ignored;
    row.classList.toggle("is-any", f.ignored);

    const readout = row.querySelector(".filter-readout");
    if (readout && row.classList.contains("is-choice")) {
      readout.textContent = f.ignored ? "Any" : f.on_label;
    }
    const delta = row.querySelector(".filter-delta");
    if (delta) {
      if (f.delta_if_ignored <= 0) delta.textContent = "";
      else if (f.ignored) {
        delta.textContent = "\u2212" + f.delta_if_ignored +
          (row.classList.contains("is-choice") ? " if switched back on" : " if you set a range");
      } else {
        delta.textContent = "+" + f.delta_if_ignored + " on Any";
      }
    }
  });

  const summary = document.getElementById("ignored-summary");
  if (summary) {
    summary.innerHTML = data.ignored_count
      ? data.ignored_count + " set to Any. Nothing was deleted \u2014 switch one back and it returns as you left it."
      : "Set anything to <strong>Any</strong> and it stops narrowing your pool.";
  }
  const showAll = document.getElementById("show-all");
  if (showAll) {
    showAll.dataset.ignore = data.all_ignored ? "false" : "true";
    showAll.textContent = data.all_ignored ? "Put them back" : "Any for everything";
  }
}

// bug-reach (web): a refused change is said right next to the control that made it
// (not silently undone), with the server's own words, and focused for screen readers.
function showReachError(anchor, message) {
  const host = anchor && (anchor.closest(".filter") || anchor.closest(".card") || anchor.parentElement);
  if (!host) return;
  let note = host.querySelector(":scope > .reach-error");
  if (!note) {
    note = document.createElement("p");
    note.className = "warn reach-error";
    note.setAttribute("role", "alert");
    note.tabIndex = -1;
    host.appendChild(note);
  }
  note.textContent = message || "That change could not be saved. Please try again.";
  note.scrollIntoView({ block: "center" });
  note.focus({ preventScroll: true });
}
function clearReachError(anchor) {
  const host = anchor && (anchor.closest(".filter") || anchor.closest(".card") || anchor.parentElement);
  host?.querySelector(":scope > .reach-error")?.remove();
}

async function postReach(url, body) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    let message = "";
    try { const data = await res.json(); message = data.error?.message || data.error || ""; } catch (e) { /* not JSON */ }
    throw new Error(typeof message === "string" && message ? message : "That change could not be saved. Please try again.");
  }
  renderReach(await res.json());
}

document.addEventListener("change", (event) => {
  const box = event.target.closest(".filter-any");
  if (!box) return;
  const row = box.closest(".filter");
  row.classList.toggle("is-any", box.checked);
  postReach("/reach/ignore", { filter: box.dataset.filter, ignore: box.checked })
    .then(() => clearReachError(box))
    .catch((err) => {
      // Put the switch back rather than showing a state the server did
      // not accept, and say why next to it.
      box.checked = !box.checked;
      row.classList.toggle("is-any", box.checked);
      showReachError(box, err.message);
    });
});

document.addEventListener("click", (event) => {
  const btn = event.target.closest("#show-all");
  if (!btn || btn.disabled) return;
  const wanted = btn.dataset.ignore === "true";
  const original = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Working\u2026";
  postReach("/reach/show-all", { ignore: wanted, include_neighbourhoods: true })
    .then(() => clearReachError(btn))
    .catch((err) => { btn.textContent = original; showReachError(btn, err.message); })
    .finally(() => { btn.disabled = false; });
});

// REACH range sliders: two overlaid <input type=range> per bar (one for
// the low handle, one for the high). Dragging updates the visual bar
// immediately; releasing (the "change" event, not "input") posts the new
// range to the backend so we're not firing a request per pixel of drag.

function updateSliderVisual(card) {
  const min = parseFloat(card.dataset.min);
  const max = parseFloat(card.dataset.max);
  const minInput = card.querySelector(".range-min");
  const maxInput = card.querySelector(".range-max");
  const lo = parseFloat(minInput.value);
  const hi = parseFloat(maxInput.value);
  const loPct = ((lo - min) / (max - min)) * 100;
  const hiPct = ((hi - min) / (max - min)) * 100;
  const selected = card.querySelector(".slider-selected");
  selected.style.left = loPct + "%";
  selected.style.width = Math.max(0, hiPct - loPct) + "%";
  card.querySelector(".sv-min").textContent = lo;
  card.querySelector(".sv-max").textContent = hi;
}

async function setRange(lever, lo, hi) {
  const card = document.querySelector('.filter[data-lever="' + lever + '"]');
  try {
    await postReach("/reach/set-range", { lever, min: lo, max: hi });
    clearReachError(card);
  } catch (err) {
    // The slider stays where the member left it; the reason is said next to it.
    showReachError(card, err.message);
  }
}

function initReachSliders() {
  document.querySelectorAll(".filter[data-lever]").forEach((card) => {
    const minInput = card.querySelector(".range-min");
    const maxInput = card.querySelector(".range-max");

    const clampAndDraw = (activeInput) => {
      if (parseFloat(minInput.value) > parseFloat(maxInput.value)) {
        if (activeInput === minInput) maxInput.value = minInput.value;
        else minInput.value = maxInput.value;
      }
      updateSliderVisual(card);
    };
    // whichever handle was last grabbed gets top stacking, so it stays
    // draggable even once the two thumbs meet at the same position
    minInput.addEventListener("pointerdown", () => {
      minInput.style.zIndex = 3;
      maxInput.style.zIndex = 2;
    });
    maxInput.addEventListener("pointerdown", () => {
      maxInput.style.zIndex = 3;
      minInput.style.zIndex = 2;
    });

    minInput.addEventListener("input", () => clampAndDraw(minInput));
    maxInput.addEventListener("input", () => clampAndDraw(maxInput));
    // A row switched to Any is not filtering, so its handles are inert
    // until it is switched back. Left visible rather than removed, so the
    // person can see what the range will be.
    const commit = () => {
      if (card.classList.contains("is-any")) return;
      setRange(card.dataset.lever, parseFloat(minInput.value), parseFloat(maxInput.value));
    };
    minInput.addEventListener("change", commit);
    maxInput.addEventListener("change", commit);

    updateSliderVisual(card);
  });
}

document.addEventListener("DOMContentLoaded", initReachSliders);

// signup-pay (owner, 1 Dec): a REACH zero-reason fix opens THAT filter, highlighted. The filter may
// sit inside the closed "More filters" fold, so the fold is opened first.
(function () {
  function showFilter() {
    var id = decodeURIComponent((location.hash || '').slice(1));
    if (!/^filter-[a-z_]+$/.test(id) && id !== 'filters') return;
    var el = document.getElementById(id);
    if (!el) return;
    var fold = el.closest('details');
    if (fold) fold.open = true;
    document.querySelectorAll('.filter.is-highlighted').forEach(function (f) { f.classList.remove('is-highlighted'); });
    if (id !== 'filters') el.classList.add('is-highlighted');
    if (!el.hasAttribute('tabindex')) el.setAttribute('tabindex', '-1');
    el.scrollIntoView({block: 'center'});
    el.focus({preventScroll: true});
  }
  window.addEventListener('hashchange', showFilter);
  document.addEventListener('DOMContentLoaded', showFilter);
  if (document.readyState !== 'loading') showFilter();
})();

