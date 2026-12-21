"""Which stats can be changed, and when.

2026-09-09, user's rules:

    "There is no way to edit or update the Stats. Please make this
    available."

    "if someone is working on diet who can change their weight or waist
    or dietary etc. This should be editable until there is no matches
    available or keenness expressed. Cause we don't want stats to change
    between the match and date. So take cognizance of it. While they are
    in relationship or dating stats can change. Which can be captured and
    also notified to their match."

THE PROBLEM
Somebody training or changing their diet has stats that go stale in
weeks, and there was no way to correct them at all. But a stat is also
what a stranger said yes to. Letting it move between the yes and the
evening is a bait-and-switch, however innocently meant.

So editing is not one permission. It is three, decided per field:

  RE-VERIFIES    The BGV-verified fields — age, education, nationality,
  ON EDIT        profession, salary band. round3-fixes-spec.md §3
                 (2026-09-18) reverses the earlier "never editable" rule:
                 a verified field CAN be retyped, but doing so is not a
                 quiet edit — it drops the field's own verification
                 status back to in-review and the new value is "declared"
                 (self-reported, not yet checked) until BGV clears it
                 again. The caller must warn the person before they save,
                 not just after. Frozen the same as a candidate-facing
                 field while a match is live or keenness is in play —
                 these are exactly the fields a stranger is deciding on.

  WHILE NOBODY   The soft stats a candidate can SEE on a match card or
  IS LOOKING     FILTER on in REACH. Editable freely, but frozen while a
                 match is live, because somebody is deciding on them
                 right now.

  ALWAYS         Everything else — soft stats nobody screens you on.
  (while dating) Editable whenever, because no decision rests on them.

And over all of it: once EITHER of you has expressed keenness, everything
freezes until the date is done. That is the window the user called out.

IN A RELATIONSHIP the freeze lifts entirely and the rule inverts: stats
change, and the change is disclosed to the partner — the same shape
VisionChange already uses, where a declared change is always disclosed.
Nothing is hidden and nothing is blocked. A verified field edited inside
a relationship still re-opens verification; disclosure and re-verification
are independent, both happen.

This module decides. It reads no database and no clock; app.py hands it
the situation and, for VERIFIED fields, whether each is currently
verified (verified_fields) — the one fact that lives in the Verification
table rather than in stats_json.
"""

from __future__ import annotations

from typing import Any

import bgv

# ── the three groups ──────────────────────────────────────────────────────

# Verified at sign-up and re-checked by BGV. Editable — see the module
# docstring's "RE-VERIFIES ON EDIT" — but editing a field that is
# CURRENTLY verified re-opens verification rather than silently updating
# a badge.
VERIFIED = ("age", "education", "nationality", "profession", "income_band")

# Soft, but a candidate sees these on the match card or screens on them
# through a REACH lever (matching.LEVERS). Frozen while a match is live.
#
# weight_kg and waist_in are here because they are RANGE_LEVERS — someone
# else's filter runs against them. That is exactly the "working on their
# diet" case, and it means those edits land between match windows rather
# than during one.
# has_children/children_count (round4-fixes-spec.md §5) belong here too:
# someone else's REACH filter runs against has_children.
CANDIDATE_FACING = ("employment_category", "height_cm", "weight_kg", "waist_in", "diet", "religion",
                    "has_children", "children_count")

# Soft and nobody screens on them. Editable whenever.
FREE = ("share_verification_summary", "smoking", "drinking", "fitness_routine", "marital_history",
        "ethnicity", "languages", "cuisine", "budget")

EDITABLE = CANDIDATE_FACING + FREE
ALL_FIELDS = VERIFIED + EDITABLE

# The stats key and the BGV key are not always the same word: a person
# declares a salary, and what gets checked is the BAND. Anything absent
# here is checked under its own name.
BGV_FIELD = {"income_band": "salary_bracket"}


def bgv_field(field: str) -> str:
    """The verification key for a stats field."""
    return BGV_FIELD.get(field, field)


def checked_fields() -> tuple[str, ...]:
    """The VERIFIED fields that verification can currently tick. Profession is only checked through employment
    screening, so while that is switched off (bgv_policy.employment_check_enabled) it is self-declared: no verified
    tick, not in the verified group and not counted toward verification progress. Saved values are unchanged."""
    import bgv_policy
    return VERIFIED if bgv_policy.employment_check_enabled() else tuple(f for f in VERIFIED if f != "profession")


def verified_field_set(verification_rows: list[dict[str, Any]]) -> set[str]:
    """Which VERIFIED-group stats fields are currently verified for this
    user, keyed by the STATS name (income_band), not the BGV name
    (salary_bracket) — what rows()/editable() actually take."""
    by_bgv_key = {r["field"]: r["status"] for r in verification_rows}
    return {field for field in checked_fields() if by_bgv_key.get(bgv_field(field)) == bgv.VERIFIED}


# Why each group is what it is, in words a person should read.
# round4-fixes-spec.md §4: one short line that covers the whole verified
# group — never a paragraph, and never repeated per field.
VERIFIED_EDIT_WARNING = "Editing a verified field re-opens its BGV check."
LIVE_MATCH_REASON = (
    "Someone is looking at your profile this week. This one is on your "
    "match card, so it holds until the window closes."
)
KEENNESS_REASON = (
    "One of you has said yes. Nothing changes between that and the date."
)


def situation(*, in_relationship: bool = False, keenness: bool = False,
              live_match: bool = False) -> dict[str, bool]:
    """The three facts this module needs, named."""
    return {"in_relationship": bool(in_relationship),
            "keenness": bool(keenness),
            "live_match": bool(live_match)}


def editable(field: str, state: dict[str, bool], verified_now: bool = False) -> dict[str, Any]:
    """Whether one field can be changed right now, and why not if not.

    `verified_now` is the one thing this module cannot derive itself —
    whether THIS field is currently in the "verified" state for THIS
    user (the caller reads that off the Verification table). It only
    changes what `why`/`warning` come back as for a VERIFIED-group
    field; the freeze rules below (keenness, live match) apply to a
    verified field exactly like any other candidate-facing one — being
    checked by BGV does not make it any less visible to a match.
    """
    if field=='share_verification_summary':
        return {'editable':True,'reason':None,'why':'privacy','warning':None}
    def verified_editable():
        if field in VERIFIED and verified_now:
            return {"editable": True, "reason": None, "why": "verified_editable", "warning": VERIFIED_EDIT_WARNING}
        return {"editable": True, "reason": None, "why": "open", "warning": None}

    # In a relationship there is no pool, no match window and no date to
    # protect against — the freeze lifts entirely, same precedence as the
    # original rule (relationship beats keenness). A verified field still
    # warns on edit even here — re-verification is independent of
    # disclosure.
    if state.get("in_relationship"):
        if field in VERIFIED and verified_now:
            return verified_editable()
        return {"editable": True, "reason": None, "why": "relationship", "warning": None}

    if state.get("keenness"):
        return {"editable": False, "reason": KEENNESS_REASON, "why": "keenness", "warning": None}

    if state.get("live_match") and (field in CANDIDATE_FACING or field in VERIFIED):
        return {"editable": False, "reason": LIVE_MATCH_REASON, "why": "live_match", "warning": None}

    return verified_editable()


def discloses_to_partner(state: dict[str, bool]) -> bool:
    """Whether a change made now has to be shown to the partner.

    Only in a relationship. While dating there is nobody with a standing
    expectation to correct — that is what the freeze is for instead.
    """
    return bool(state.get("in_relationship"))


def rows(stats: dict[str, Any], state: dict[str, bool],
         verified_fields: frozenset[str] | set[str] = frozenset()) -> list[dict[str, Any]]:
    """Every field with its current value and its verdict, in the order
    the screen shows them: what you can change, then what you cannot.

    `verified_fields` is the set of VERIFIED-group field keys that are
    CURRENTLY verified for this user (bgv.VERIFIED per bgv_field(field)) —
    the caller reads it off the Verification table.
    """
    import onboarding
    stats = tidy(stats, onboarding.STAT_OPTIONS)
    out = []
    checked = checked_fields()
    for field in EDITABLE + VERIFIED:
        verdict = editable(field, state, verified_now=field in verified_fields)
        if field=='age' and stats.get('identity_session_id'):
            verdict={**verdict,'editable':False,'reason':'Age is calculated from your confirmed DigiLocker date of birth.'}
        # `group` lets a client show the BGV-verified fields together
        # without keeping its own copy of which fields those are.
        out.append({"key": field, "value": stats.get(field), **verdict,
                    "group": "verified" if ((field in verified_fields or field=="age" and stats.get("identity_session_id")) if stats.get("signup_version")==3 else field in checked) else "declared"})
    return out


def coerce(field: str, raw: Any, ranges: dict[str, tuple[int, int]],
           limits: dict[str, int] | None = None) -> dict[str, Any]:
    """Turn one submitted value into what belongs in stats_json.

    2026-09-09 (evening): the stats editor stored whatever the form sent,
    which is always a string. Two shapes broke.

    A saved weight landed as "70", and REACH's slider does
    `self_value - min` — so the very next screen after saving raised
    TypeError and returned a 500. Worse, that row then took REACH down
    for every OTHER user whose pool contained it, which is why the error
    looked unrelated to whoever caused it.

    And a list field arriving from a single-select stored one string
    where a list belonged. Silent, because `"Thai" in "South Indian,
    Thai"` is True by substring: the filter went on appearing to work
    while meaning something else entirely.

    Numeric fields become ints and are bounds-checked here rather than
    trusting the input's min/max, which is a client-side courtesy. List
    fields stay lists and are capped where a cap applies. Everything else
    is text and passes through.

    Returns {"ok", "value", "error"}. An empty value clears the field,
    which is a legitimate thing to do and not an error.
    """
    if isinstance(raw, list):
        picks = [p.strip() for p in raw if p and str(p).strip()]
        limit = (limits or {}).get(field)
        if field in CHOICE_LIMITS:
            limit = CHOICE_LIMITS[field] if limit is None else min(limit, CHOICE_LIMITS[field])
            if len(picks) > limit:
                return {"ok": False, "value": None,
                        "error": f"{CHOICE_LABELS[field]}: choose one." if limit == 1 else f"{CHOICE_LABELS[field]}: choose up to two."}
        if limit is not None and len(picks) > limit:
            return {"ok": False, "value": None,
                    "error": f"Pick at most {limit} for "
                             f"{field.replace('_', ' ')} — you picked {len(picks)}."}
        return {"ok": True, "value": picks or None, "error": None}

    raw = (raw or "").strip()
    if raw == "":
        return {"ok": True, "value": None, "error": None}

    if field not in ranges:
        if field == "diet":                    # next-fixes item 8: "Non-vegetarian" is stored as "Everything"
            import diet_labels
            raw = diet_labels.value(raw)
        return {"ok": True, "value": raw, "error": None}

    try:
        number = int(float(raw))
    except (TypeError, ValueError):
        return {"ok": False, "value": None, "error": f"{field} has to be a number."}

    low, high = ranges[field]
    if not low <= number <= high:
        return {"ok": False, "value": None,
                "error": f"{field} has to be between {low} and {high}."}
    return {"ok": True, "value": number, "error": None}


def change_record(user_id: str, field: str, before: Any, after: Any,
                  declared_at: str) -> dict[str, Any]:
    """The StatChange row for a change made inside a relationship.

    Modelled on VisionChange, including its rule that a change is always
    disclosed — there is no undisclosed variant to choose.
    """
    return {
        "user_id": user_id,
        "field": field,
        "from_value": "" if before is None else str(before),
        "to_value": "" if after is None else str(after),
        "declared_at": declared_at,
        "disclosed_to_partner": 1,
    }


# ── dec3 phone fixes (owner, 3 Dec): choice shapes the app and the server agree on ──
#
# Keep the actual budgets, including bands with commas, through read/edit/save.
# Only religion and ethnicity have a selection cap.
CHOICE_LIMITS = {"religion": 2, "ethnicity": 2}
CHOICE_LABELS = {"budget": "Food budget per person", "cuisine": "Cuisine",
                 "religion": "Religion", "ethnicity": "Ethnicity"}
NEVER_MARRIED = "Never married"


def _as_choice_list(value: Any, listed: list[str]) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        text = value.strip()
        if text in listed or "," not in text:
            return [text] if text else []
        return [part.strip() for part in text.split(",") if part.strip()]
    if not isinstance(value, list):
        return [value] if isinstance(value, str) else []
    return [v.strip() for v in value if isinstance(v, str) and v.strip()]


def tidy_choice(field: str, value: Any, listed: list[str]) -> list[str] | None:
    """One stored multiple-choice value in its agreed shape (None when nothing is left)."""
    picks = list(dict.fromkeys(_as_choice_list(value, listed)))
    valid = [v for v in picks if v in listed]
    if field in ("budget", "cuisine"):
        if "Any" in valid:
            return ["Any"]
        # Keep all listed choices; an unlisted one (e.g. a booking-market range) is
        # kept only when nothing listed was chosen, so no answer silently disappears.
        picks = valid or picks
    else:
        picks = valid
        picks = picks[:CHOICE_LIMITS[field]]
    return picks or None


def tidy(stats: dict[str, Any] | None, options: dict[str, list[str]]) -> dict[str, Any]:
    """The stats with capped choices and the never-married rule applied (a copy)."""
    out = dict(stats or {})
    if out.get("employment_category") == "Freelancer":
        out["employment_category"] = "Self-employed"
    for field in CHOICE_LABELS:
        if field not in out:
            continue
        value = tidy_choice(field, out[field], list(options.get(field) or []))
        if value is None:
            out.pop(field, None)
        else:
            out[field] = value
    if out.get("marital_history") == NEVER_MARRIED:
        out["has_children"] = "No"
        out.pop("children_count", None)
    return out


def check_choice(field: str, value: Any, listed: list[str]) -> str | None:
    """Why a NEW multiple-choice answer is refused (None = fine). Messages start with
    the field's label so the app can show each one under its own field."""
    label = CHOICE_LABELS[field]
    if value is None or value == [] or value == "":
        return None
    if isinstance(value, str):
        value = [value]
    if type(value) is not list or any(type(v) is not str for v in value):
        return f"{label}: choose from the list."
    if len(set(value)) != len(value):
        return f"{label}: each choice once."
    if "Any" in value and len(value) > 1:
        return f"{label}: choose Any on its own."
    limit = CHOICE_LIMITS.get(field)
    if limit is not None and len(value) > limit:
        return f"{label}: choose one." if limit == 1 else f"{label}: choose up to {'two' if limit == 2 else limit}."
    if any(v not in listed for v in value):
        return f"{label}: choose a listed option."
    return None


def same_answer(a: Any, b: Any) -> bool:
    """Order-independent equality for stored answers (lists, strings, numbers)."""
    def norm(v):
        if v is None or v == "" or v == []:
            return ()
        if isinstance(v, list):
            return tuple(sorted(map(str, v)))
        return (str(v),)
    return norm(a) == norm(b)
