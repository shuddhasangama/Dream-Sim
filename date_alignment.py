"""The fields a date needs, asked when there is a date to need them.

2026-09-04, user's rule: "Dates alignment requires budget etc, so this
also needs to be shared at different times. But just want to make the sign
up little seamless."

Budget, diet and cuisine were all mandatory at sign-up, where they are
three more questions between a stranger and their first match, and where
the honest answer is often "it depends". They are genuinely needed — the
agreement's bill clause, the venue's diet, the cuisine — but only once two
people are actually arranging an evening.

So they are asked then. Two things follow from that timing, and both are
improvements rather than compromises:

  * the person answering has a reason to care, because a real date is
    waiting on it; and
  * the answer can be about THIS date rather than a permanent preference,
    which is what "it depends" was trying to say all along.

Answers are written back to the user's stats, so someone who fills them in
once is not asked again — but they can be changed per date, and the newest
answer is the one the agreement reads.

Pure functions. The caller persists.
"""

from __future__ import annotations

from typing import Any

import locale_defaults
from generate_users import CUISINES, DIETS

# The stats a date cannot be arranged without. Deliberately the same keys
# used in stats_json, so filling them in here is indistinguishable from
# having filled them in at sign-up.
FIELDS = ("budget", "diet", "cuisine")

LABELS = {
    "budget": "Food budget per person",
    "diet": "What you eat",
    "cuisine": "Cuisines you enjoy",
}

BLURBS = {
    "budget": "For neighbourhood booking, choose a band you both selected. Food estimates are per person; "
              "deposits, booking fees and DhaShu stage fees are shown separately.",
    "diet": "Decides the venue. It has to carry something you both actually eat.",
    "cuisine": "Narrows the venue to something you would both choose, not merely tolerate.",
}


def options_for(field: str, city: str | None = None) -> list[str]:
    """The choices for one field, ordered for this city where that helps."""
    if field == "budget":
        import booking_markets
        market = booking_markets.for_city(city) if booking_markets.enabled() else None
        if market:
            return list(market['budget_ranges_minor'])
        return locale_defaults.budget_bands_for(city)
    if field == "diet":
        return locale_defaults.diets_for(city)
    if field == "cuisine":
        return list(CUISINES)
    raise ValueError(f"Unknown date-alignment field {field!r}; expected one of {FIELDS}")


def member_options(field: str, city: str | None = None) -> list[str]:
    """Any is a member preference, never a venue identifier or price band."""
    options = options_for(field, city)
    return options + ["Any"] if field in ("budget", "cuisine") else options


def choices(value):
    return set(value) if isinstance(value, (list, tuple, set)) else {value} if value else set()


def accepts_budget(value, band):
    selected = choices(value)
    return selected == {"Any"} or band in selected


def shared_budgets(a, b, city=None):
    return [band for band in options_for("budget", city)
            if accepts_budget(a, band) and accepts_budget(b, band)]


def missing(stats: dict[str, Any]) -> list[str]:
    """Which of the three this user still has not answered."""
    return [field for field in FIELDS if not stats.get(field)]


def is_complete(stats: dict[str, Any]) -> bool:
    return not missing(stats)


def pending_for_pair(a_stats: dict[str, Any], b_stats: dict[str, Any]) -> dict[str, list[str]]:
    """What each side still owes. A date needs both halves — one person
    answering does not settle a bill split."""
    return {"a": missing(a_stats), "b": missing(b_stats)}


def ready_for_pair(a_stats: dict[str, Any], b_stats: dict[str, Any]) -> bool:
    pending = pending_for_pair(a_stats, b_stats)
    return not pending["a"] and not pending["b"]


def validate(form: dict[str, Any], city: str | None = None) -> dict[str, Any]:
    """Check one person's answers. Returns {"ok", "error", "stats"}.

    All three are required HERE, unlike at sign-up — by this point there is
    a date waiting on them, and a half-filled answer produces an agreement
    with a blank in it.
    """
    stats: dict[str, Any] = {}

    # 2026-09-10: budget is multi-select now, so accept a list here too —
    # this screen used to str() it, which turned ["a", "b"] into the text
    # "['a', 'b']", failed the membership check, and refused a perfectly
    # good answer with "Pick a budget band".
    raw = form.get("budget") or []
    picks = raw if isinstance(raw, (list, tuple)) else [raw]
    bands = member_options("budget", city)
    if "Any" in picks and len(picks) > 1:
        return {"ok": False, "error": "Choose Any budget on its own.", "stats": None}
    chosen = [str(b).strip() for b in picks if str(b).strip() in bands]
    if not chosen:
        return {"ok": False, "error": "Pick a budget band — it sets the bill clause.", "stats": None}
    stats["budget"] = sorted(chosen, key=bands.index)

    import diet_labels   # next-fixes item 8: "Non-vegetarian" is stored as "Everything"
    diet = diet_labels.value(str(form.get("diet", "")).strip())
    if diet not in DIETS:
        return {"ok": False, "error": "Pick what you eat, so the venue carries it.", "stats": None}
    stats["diet"] = diet

    raw = form.get("cuisine") or []
    if isinstance(raw, str):
        raw = [raw]
    if "Any" in raw and len(raw) > 1:
        return {"ok": False, "error": "Choose Any cuisine on its own.", "stats": None}
    chosen = sorted(value for value in member_options("cuisine", city) if value in raw)
    if not chosen:
        return {"ok": False, "error": "Pick at least one cuisine you enjoy.", "stats": None}
    stats["cuisine"] = chosen

    return {"ok": True, "error": None, "stats": stats}


def lower_budget(a_budget: Any, b_budget: Any, city: str | None = None) -> str | None:
    """The band that actually applies to a shared bill.

    The lower of the two, always. The alternative — averaging, or taking
    the higher — quietly commits the person with less money to an evening
    they did not choose, and the bill clause is precisely where that bites.

    2026-09-10: budget became multi-select ("language, Cuisine and budget
    can be multi-selectable"), so either side may now be a LIST of bands.
    Each side reduces to its own lowest band first, then the rule above
    applies unchanged.

    This mattered: with a list on one side, `b in bands` was False, that
    side dropped out of the comparison entirely, and the clause took the
    OTHER person's band — the higher one, in the case that was tested.
    Exactly the harm the paragraph above exists to prevent.
    """
    bands = options_for("budget", city)

    if choices(a_budget) == choices(b_budget) == {"Any"}:
        return bands[0] if bands else None

    def lowest(value: Any) -> int | None:
        picks = value if isinstance(value, (list, tuple, set)) else [value]
        ranks = [bands.index(b) for b in picks if b in bands]
        return min(ranks) if ranks else None

    ranks = [rank for rank in (lowest(a_budget), lowest(b_budget)) if rank is not None]
    if not ranks:
        return None
    return bands[min(ranks)]


def shared_cuisines(a: list[str] | None, b: list[str] | None) -> list[str]:
    """What both of them named. Empty is a real answer — it means the venue
    has to be chosen on diet alone, and the agreement should say so rather
    than inventing an overlap."""
    left, right = choices(a), choices(b)
    if left == {"Any"}:
        return sorted(CUISINES if right == {"Any"} else right)
    if right == {"Any"}:
        return sorted(left)
    return sorted(left & right)
