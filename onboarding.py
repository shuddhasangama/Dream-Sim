"""Front-door onboarding: sign-up, Vision, Stats, Chemistry (Segment A).

The simulation harness has always been seeded by generate_users.py — there
was no way for a person to create themselves. This module is the missing
half: it turns three screens of form input into exactly the record shape
generate_users.to_user_row() produces, so everything downstream (matching,
cadence, journey, REACH) sees a self-registered user as indistinguishable
from a generated one.

Pure functions only. The caller (app.py) persists — same convention as
chemistry.py and vision.py.

Naming rule (docs/CLAUDE.md): never use the word "contract" in identifiers
or messages — use "playbook" / "plan" / "agreement of understanding".

Deliberate scope for this segment: nothing here validates the email or
phone. Case 1 asks for an unvalidated front door so the walkthrough can
run; real credential handling is Phase 3 of the roadmap, and Account.* is
shaped to receive it without a migration.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

import diet_labels
import locale_defaults
from generate_users import (
    AGE_BANDS,
    COHABIT_FOCUS,
    CUISINES,
    DIETS,
    DRINKING,
    ETHNICITIES,
    FITNESS_ROUTINES,
    EDUCATION,
    INCOME_BANDS,
    INTIMACY_KINDS,
    KIDS_ROUTES,
    LANGUAGES_POOL,
    CHILDREN_COUNT_RANGE,
    CHILDREN_OPTIONS,
    MARITAL_HISTORY,
    OTHER_VISION_KEYS,
    OWN_NATIONALITIES,
    OWN_RELIGIONS,
    PROFESSIONS,
    RESTAURANT_BUDGETS,
    SMOKING,
)

# ── Step 3: Chemistry as the mock-up models it ────────────────────────────
# NOTE this is NOT chemistry.py. That module is the Relationship-entry
# intimacy-expectations layer (docs/relationship-stage-spec.md §C3) and is
# unrelated. The mock-up's "chemistry" step is an activity/skill sort, and
# it lands in User.skills_json — a column the schema has always declared
# and nothing has ever written to.

ACTIVITIES = [
    "Cooking", "Hiking", "Salsa", "Tennis", "Yoga", "Photography",
    "Board games", "Live gigs", "Cycling", "Pottery", "Stand-up", "Scuba diving",
    "Running", "Swimming", "Badminton", "Football", "Cricket", "Basketball",
    "Fitness training", "Reading", "Movies", "Music", "Painting", "Gardening",
    "Travel", "Volunteering", "Gaming", "Walking",
]

BUCKETS = [
    ("good", "★", "Already good at it"),
    ("improve", "↑", "Want to improve"),
    ("maybe", "?", "Never considered, so maybe"),
    ("no", "✕", "Not my cup of tea"),
]
BUCKET_IDS = {b[0] for b in BUCKETS}

# The mock-up gates step 3 on at least four activities sorted, not all
# twelve — sorting everything is a chore and the pool only needs enough
# overlap to say something useful.
MIN_SORTED = 4


# ── Step 2: salary → income band ──────────────────────────────────────────
# Thresholds chosen to land exactly on generate_users.INCOME_BANDS, so a
# self-registered user's income_band is directly comparable with the
# generated population's. Changing these without changing INCOME_BANDS
# would silently split the pool in two.

SALARY_THRESHOLDS = [1_200_000, 2_500_000, 5_000_000]


def bracket_for(annual_inr: Any) -> str | None:
    """Map a declared annual salary in rupees to one of INCOME_BANDS.
    Returns None for blank or unparseable input rather than guessing."""
    if annual_inr is None:
        return None
    text = str(annual_inr).strip().replace(",", "").replace("₹", "")
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return None
    if value <= 0:
        return None
    for index, threshold in enumerate(SALARY_THRESHOLDS):
        if value < threshold:
            return INCOME_BANDS[index]
    return INCOME_BANDS[-1]


def age_band_for(age: int) -> str:
    """The AGE_BANDS label containing `age`, or the nearest band if the age
    falls outside the generated population's 28-48 span. age_band is a
    coarse bucket used for reporting; the precise `age` in stats is what
    matching filters on, so clamping here loses nothing."""
    for low, high in AGE_BANDS:
        if low <= age <= high:
            return f"{low}-{high}"
    if age < AGE_BANDS[0][0]:
        return f"{AGE_BANDS[0][0]}-{AGE_BANDS[0][1]}"
    return f"{AGE_BANDS[-1][0]}-{AGE_BANDS[-1][1]}"


# ── identifiers ───────────────────────────────────────────────────────────
# Generated users are u_0001..u_NNNN. Self-registered users take a
# distinct prefix so the two populations are always separable — you can
# delete every demo signup with one DELETE ... LIKE 'su_%' and leave the
# seeded pool intact (roadmap Phase 1: "separate synthetic users from any
# environment real users can reach").

SELF_SIGNUP_PREFIX = "su_"


def new_user_id() -> str:
    return f"{SELF_SIGNUP_PREFIX}{uuid.uuid4().hex[:12]}"


def is_self_signup(user_id: str) -> bool:
    return str(user_id).startswith(SELF_SIGNUP_PREFIX)


# ── Step 1: sign-up ───────────────────────────────────────────────────────

_EMAIL_SHAPE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalise_identifiers(email: str | None, phone: str | None) -> dict[str, Any]:
    """Tidy the two identifiers and report whether each *looks* right.

    Deliberately advisory: `ok` is true as long as at least one identifier
    was supplied. The shape flags are surfaced to the user as a hint, never
    enforced — Case 1 specifies an unvalidated front door. When Phase 3
    adds OTP and email verification, this is the function that stops
    returning advice and starts returning a verdict.
    """
    email_clean = (email or "").strip().lower()
    phone_digits = re.sub(r"\D", "", phone or "")

    return {
        "email": email_clean or None,
        "phone": phone_digits or None,
        "email_looks_valid": bool(email_clean) and bool(_EMAIL_SHAPE.match(email_clean)),
        "phone_looks_valid": len(phone_digits) in (10, 11, 12),
        "ok": bool(email_clean or phone_digits),
        "error": None if (email_clean or phone_digits) else "Enter an email address or a phone number to continue.",
    }


def duplicate_identifier(email: str | None, phone: str | None,
                         taken_emails: set[str] | None = None,
                         taken_phones: set[str] | None = None) -> str | None:
    """Which identifier is already somebody else's, if either is.

    2026-09-09 (evening), user's rule: "Hopefully there are tests to check
    that phone number and emails cannot be duplicate. Or same email or
    phone number not used with different phone number or emails. Avoiding
    duplicates is essential."

    There were no such tests, because there was no such rule — Account
    carried plain indexes on both columns, not unique ones, so nothing
    stopped two accounts sharing either.

    Each identifier is checked INDEPENDENTLY, which is the second half of
    what was asked. Someone who signs up with (E, P) blocks a later (E, Q)
    and a later (F, P) alike: pairing a taken email with a fresh phone
    does not make it fresh.

    Compares normalised values, so "  Foo@Bar.com " and "foo@bar.com" are
    the same address, and +91 98765 43210 and 919876543210 the same
    number. Pass the values normalise_identifiers() returned.

    Returns "email", "phone", or None.
    """
    if email and email in (taken_emails or set()):
        return "email"
    if phone and phone in (taken_phones or set()):
        return "phone"
    return None


DUPLICATE_MESSAGE = {
    "email": "That email address already has an account. Sign in instead, or use another address.",
    "phone": "That phone number already has an account. Sign in instead, or use another number.",
}


def account_row(user_id: str, email: str | None, phone: str | None, created_at: str) -> dict[str, Any]:
    """The Account row to persist. password_hash stays NULL for now —
    the column exists so Phase 3 can fill it without a schema change.

    2026-09-10: verification_required is 1 here and 0 everywhere else,
    which is the entire grandfathering rule. This function only ever runs
    for somebody signing up NOW, so every account it writes is asked to
    confirm a contact; the seeded pool has no Account row at all, and the
    rows written before today keep the column default. Nothing that
    already works starts failing.
    """
    return {
        "id": f"acct_{user_id}",
        "user_id": user_id,
        "email": email,
        "phone": phone,
        "password_hash": None,
        "verified_email": 0,
        "verified_phone": 0,
        "verification_required": 1,
        "created_at": created_at,
    }


# ── Step 1b: Vision ───────────────────────────────────────────────────────
# Mirrors generate_users._generate_visions() exactly, so a self-registered
# vision list is the same shape the matching and journey code already read:
#   - Intimacy is mandatory, with Emotional, Physical, or both
#   - at least one more of Kids / Cohabitate / Travel together
#   - Cohabitate carries its focus — Chores split, Expenses sharing, or
#     both — chosen here at signup (revised 2026-09-03)
#   - Kids and Travel together carry no detail at signup; Kids' stance is
#     decided later at /road/vision, once the couple reaches Relationship
#   - Kids requires Physical intimacy (2026-08-28 rule, still in force —
#     generate_users and test_generate_users both enforce it)

VISION_STANCE_AT_SIGNUP = None

# round3-fixes-spec.md §7.1: Travel together carries no sub-detail at
# all now — it used to (TRAVEL_STYLES), but the four-pillar table is
# explicit: "No detail required". Kept here, no longer a "simple goal"
# in the old sense (every goal used to carry sub-options); Travel
# together is once again the one that doesn't.
SIMPLE_GOALS: list[str] = ["Travel together"]

# The sub-options each goal carries. ONE table — the form, the validation
# and the payload all read it, so adding a goal's detail is one edit here
# rather than three in step. Travel together is deliberately absent —
# see SIMPLE_GOALS above.
DETAILED_GOALS = {
    "Cohabitate": COHABIT_FOCUS,
    "Kids": KIDS_ROUTES,
}

# The form field each goal's sub-options arrive under.
DETAIL_FIELD = {
    "Cohabitate": "cohabit_focus",
    "Kids": "kids_route",
}

# The question each goal's sub-options answer, on the form.
DETAIL_HINT = {
    "Cohabitate": "What are you actually agreeing about? Pick one or both.",
    "Kids": "How are you open to having them? Pick as many as apply.",
}

# What to say when a goal is picked with none of its sub-options.
DETAIL_PROMPT = {
    "Cohabitate": "Cohabitating means chores, expenses, or both — say which.",
    "Kids": "Say how you are open to having kids — pick one or more.",
}

# round3-fixes-spec.md §7.1's own explanatory copy, verbatim — shown next
# to the pillar picker so the asymmetry (Travel takes nothing, Kids and
# Cohabitate each require a sub-selection) reads as a considered choice,
# not an inconsistency.
VISION_DETAIL_EXPLANATION = (
    "Travel together takes no detail now. Kids and Cohabitate do, because picking "
    "either without saying what you mean says almost nothing — and they are "
    "revisited together, at the Relationship stage, once it is a decision rather "
    "than a preference."
)

# Sub-options that carry a prerequisite of their own.
#
# 2026-09-09 (evening), user's rule: "Kids with Surrogacy or Adoption
# doesn't require Physical Intimacy to be Mandatory." The rule was
# attached to the GOAL, which quietly assumed one route to children and
# made the other two unreachable for anyone who had not also ticked
# Physical. It belongs on the sub-option.
NEEDS_PHYSICAL = {"Naturally"}


# ── the one-tick preset ───────────────────────────────────────────────────
# 2026-09-10, user's rule: "I want Vision also to be selected all as an
# option. Also can you think of a simplistic wording for it like
# 'Traditional' or 'marriage' which will select all by default."
#
# Named MARRIAGE rather than "Traditional". Traditional means a different
# thing in every family this product will meet, and a label people read
# differently is the wrong label for a one-tick shortcut. Marriage is
# what the journey ends at — Dating, Relationship, Engaged, Married — so
# it says what it selects without needing a sentence under it.
#
# Everything, including every sub-option: the person who taps this is
# saying "all of it", and a preset that quietly left Surrogacy unticked
# would be answering a question they did not answer.
PRESET_MARRIAGE = "marriage"
PRESET_LABEL = {PRESET_MARRIAGE: "Marriage"}
PRESET_BLURB = {PRESET_MARRIAGE: "Ticks all four. Change anything you like afterwards."}


def preset_selection(name: str) -> dict[str, list[str]]:
    """What a preset ticks. Returns the same shape the form posts, so the
    route can hand it straight to validate_vision() — the preset takes no
    path of its own through validation, which is what stops it drifting
    from what the form can express."""
    if name != PRESET_MARRIAGE:
        return {}
    # other_keys is every pillar (OTHER_VISION_KEYS), not just the ones
    # with sub-options (DETAILED_GOALS) — Travel together has none since
    # round3-fixes-spec.md §7.1, but "ticks all four" still means all four.
    out = {"intimacy_kinds": list(INTIMACY_KINDS),
           "other_keys": list(OTHER_VISION_KEYS)}
    for goal, options in DETAILED_GOALS.items():
        out[DETAIL_FIELD[goal]] = list(options)
    return out


def _details(**submitted: list[str] | None) -> dict[str, list[str]]:
    """Each goal's sub-options, filtered to values we actually offer."""
    return {
        goal: [o for o in options if o in (submitted.get(DETAIL_FIELD[goal]) or [])]
        for goal, options in DETAILED_GOALS.items()
    }


def selected_goals(other_keys: list[str] | None,
                   details: dict[str, list[str]]) -> list[str]:
    """Which goals are chosen, counting a sub-option as choosing its parent.

    2026-09-09 (evening), user's rule: "Ensure that if sub options are
    chose automatically parent option is chosen across all Visions."
    Ticking "Adoption" and not "Kids" is not an incomplete answer, it is
    an obvious one — and refusing it taught people the form was fussy
    rather than that they had missed something.
    """
    chosen = set(other_keys or [])
    return [k for k in OTHER_VISION_KEYS if k in chosen or details.get(k)]


def validate_vision(
    intimacy_kinds: list[str],
    other_keys: list[str],
    cohabit_focus: list[str] | None = None,
    kids_route: list[str] | None = None,
) -> dict[str, Any]:
    """Check a submitted vision against the rules above.

    A goal's sub-options are only kept when that goal ends up selected;
    picking a detail and then unticking the goal discards it rather than
    storing a preference for something the user did not choose. But note
    selected_goals(): ticking only the detail SELECTS the goal, so the
    discard applies to unticking, not to never having ticked. Travel
    together carries no sub-options at all (round3-fixes-spec.md §7.1) —
    ticking it in other_keys is the whole answer.
    """
    kinds = [k for k in INTIMACY_KINDS if k in (intimacy_kinds or [])]
    details = _details(cohabit_focus=cohabit_focus, kids_route=kids_route)
    others = selected_goals(other_keys, details)

    if not kinds:
        return {"ok": False, "error": "Pick at least one kind of intimacy — every vision includes it."}
    if not others:
        return {"ok": False, "error": "Pick at least one more end goal alongside Intimacy."}

    needs_physical = {o for goal in others for o in details.get(goal, [])} & NEEDS_PHYSICAL
    if needs_physical and "Physical" not in kinds:
        return {"ok": False,
                "error": "Having kids naturally needs Physical intimacy selected too. "
                         "Add it, or choose surrogacy or adoption instead."}

    for goal in others:
        if goal in DETAILED_GOALS and not details[goal]:
            return {"ok": False, "error": DETAIL_PROMPT[goal]}

    return {
        "ok": True,
        "error": None,
        "intimacy_kinds": sorted(kinds),
        "other_keys": others,
        "cohabit_focus": sorted(details["Cohabitate"]) if "Cohabitate" in others else [],
        "kids_route": sorted(details["Kids"]) if "Kids" in others else [],
    }


def build_visions(
    intimacy_kinds: list[str],
    other_keys: list[str],
    cohabit_focus: list[str] | None = None,
    kids_route: list[str] | None = None,
) -> list[dict[str, Any]]:
    """The vision_json payload. Call only after validate_vision() passes."""
    details = _details(cohabit_focus=cohabit_focus, kids_route=kids_route)
    visions = [{"key": "Intimacy", "stance": sorted(intimacy_kinds)}]
    for key in selected_goals(other_keys, details):
        visions.append({"key": key,
                        "stance": sorted(details[key]) if key in details else VISION_STANCE_AT_SIGNUP})
    return visions


# ── Step 2: Stats ─────────────────────────────────────────────────────────
# Field list and value vocabularies are generate_users._generate_stats()'s,
# so a self-registered user is filterable by matching.py on day one.

# 2026-09-04, user's rule: five mandatory fields, everything else optional
# and visibly separated. The sign-up form was asking seventeen questions of
# a stranger who has not yet seen a single match, and the exhaustive list
# is what people abandon.
#
# The five are the ones the product cannot work without: Age and
# Profession are matched on, Nationality and Salary are verified, and
# Education is the one stat almost everyone filters by. Everything else
# earns its place later — see DATE_ALIGNMENT_KEYS, which are asked once
# there is an actual date to align.

NUMERIC_STATS = [
    # key, label, unit, min, max, placeholder
    ("age", "Age", "years", 21, 75, "31"),
]

OPTIONAL_NUMERIC_STATS = [
    ("height_cm", "Height", "cm", 140, 210, "178"),
    ("weight_kg", "Weight", "kg", 40, 150, "74"),
    ("waist_in", "Waist", "in", 20, 55, "32"),
    # round4-fixes-spec.md §5: only meaningful when has_children is "Yes"
    # (validate_stats enforces that); blank otherwise, never 0.
    ("children_count", "Number of children", "children", CHILDREN_COUNT_RANGE[0], CHILDREN_COUNT_RANGE[1], "1"),
]

# Client answer 2 (2026-11-27): the required Stats are age, sex (gender) and city
# only. Name is deprecated (never required). Education, nationality, profession and
# salary are optional like every other field.
CHOICE_STATS: list[tuple[str, str, list[str]]] = []

OPTIONAL_CHOICE_STATS = [
    ("education", "Education", EDUCATION),
    ("nationality", "Nationality", OWN_NATIONALITIES),
    ("profession", "Profession", PROFESSIONS),
    ('employment_category','Employment category (self-declared)',['Salaried','Self-employed','Business owner','Other']),
    ('share_verification_summary','Share check statuses and dates with matches',['Yes','No']),
    ("diet", "Dietary preference", diet_labels.ordered(DIETS)),   # next-fixes item 8: display order
    ("smoking", "Smoking", SMOKING),
    ("drinking", "Drinking", DRINKING),
    ("fitness_routine", "Fitness routine", FITNESS_ROUTINES),
    ("marital_history", "Marital history", MARITAL_HISTORY),
    # round4-fixes-spec.md §5: children a person ALREADY has — distinct from
    # the Kids pillar in Vision (which is about wanting them). Asked on the
    # sign-up form but not one of the five mandatory fields (2026-09-04:
    # "five mandatory fields, no more"), so a skipped answer is omitted,
    # never stored as "No".
    ("has_children", "Do you already have children?", CHILDREN_OPTIONS),
    ("ethnicity", "Ethnicity", ETHNICITIES),
    ("religion", "Religion", OWN_RELIGIONS),
]

# Asked when a date is being arranged, not at sign-up. Budget only means
# anything once there is a bill to split; diet only once there is a venue
# to pick. Both are still collected — just at the moment they are needed,
# which is also the moment someone is motivated to answer.
DATE_ALIGNMENT_KEYS = ("budget", "diet", "cuisine")

# Multi-select stats. Kept separate from CHOICE_STATS because the form
# posts them as a list and validate_stats has to read them differently —
# collapsing the two would mean a truthy check that silently accepts one
# value where the field means "all of these".
MULTI_STATS: list[tuple[str, str, list[str], str]] = []

OPTIONAL_MULTI_STATS = [
    ("languages", "Languages you speak", LANGUAGES_POOL, "pre-filled from your city"),
    ("cuisine", "Cuisine you enjoy", CUISINES, "used to pick a venue you both eat at"),
]

# budget is what someone spends on one meal out, not what they earn — it
# feeds the date playbook's bill-split clause, where a mismatch actually
# bites. ethnicity is self-declared and NEVER a matching filter: declaring
# your own descent and screening other people by theirs are different
# products, and only the first was asked for. "Prefer not to say" is a
# real answer, so the field is required but never forces a disclosure.

CITIES_FOR_SIGNUP = ["Mumbai", "Delhi", "Bangalore", "Hyderabad", "Pune", "Chennai", "Kolkata"]
GENDERS_FOR_SIGNUP = ["female", "male"]

REQUIRED_STAT_KEYS = (
    [k for k, _, _, _, _, _ in NUMERIC_STATS]
    + [k for k, _, _ in CHOICE_STATS]
    + [k for k, _, _, _ in MULTI_STATS]
)

OPTIONAL_STAT_KEYS = (
    [k for k, _, _, _, _, _ in OPTIONAL_NUMERIC_STATS]
    + [k for k, _, _ in OPTIONAL_CHOICE_STATS]
    + [k for k, _, _, _ in OPTIONAL_MULTI_STATS]
    + ["budget"]
)

# Salary is mandatory but never stored raw — only the derived band is.
MANDATORY_FIELD_LABELS = ("Age", "Gender", "City")
# The fields background verification checks (no longer the same list as the required ones).
BGV_CHECKED_LABELS = ("Age", "Education", "Nationality", "Salary", "Profession")


# 2026-09-09: the stats editor needs a label and an option list per field.
# DERIVED from the group tuples above rather than retyped, so a field
# added to one of them cannot go missing from the editor — that class of
# hand-kept second list is what let drift-check.sql go stale.

STAT_LABELS: dict[str, str] = {
    **{key: label for key, label, *_ in NUMERIC_STATS + OPTIONAL_NUMERIC_STATS},
    **{key: label for key, label, _opts in CHOICE_STATS + OPTIONAL_CHOICE_STATS},
    **{key: label for key, label, _opts, _hint in MULTI_STATS + OPTIONAL_MULTI_STATS},
    "income_band": "Salary band",
    "budget": "Restaurant budget",
}

STAT_OPTIONS: dict[str, list[str]] = {
    **{key: list(opts) for key, _label, opts in CHOICE_STATS + OPTIONAL_CHOICE_STATS},
    **{key: list(opts) for key, _label, opts, _hint in MULTI_STATS + OPTIONAL_MULTI_STATS},
    "income_band": list(INCOME_BANDS),
    "budget": [*RESTAURANT_BUDGETS, "Any"],
    "cuisine": [*CUISINES, "Any"],
}

# Fields typed rather than picked, with their bounds — the editor renders
# a number input for these and a select for everything in STAT_OPTIONS.
STAT_RANGES: dict[str, tuple[int, int]] = {
    key: (lo, hi) for key, _label, _unit, lo, hi, _ph
    in NUMERIC_STATS + OPTIONAL_NUMERIC_STATS
}
# Stats that are a LIST of choices, not one. Derived from the multi
# groups plus the two promoted on 2026-09-09 (evening) at the user's
# request — "language, Cuisine and budget can be multi-selectable".
MULTI_VALUE_STATS: tuple[str, ...] = tuple(
    key for key, _label, _opts, _hint in MULTI_STATS + OPTIONAL_MULTI_STATS
) + ("budget", "ethnicity", "religion")

# How many choices each capped field allows. Absent means no cap.
#
# "Ethnicity - maximum of 2 selectable" (2026-09-09 evening). Two is the
# number that covers mixed descent without turning a self-description
# into a checklist — and ethnicity is still never a matching filter, only
# something a person says about themselves.
MULTI_VALUE_LIMIT: dict[str, int] = {"ethnicity": 2, "religion": 2}


def normalise_stats(stats: dict[str, Any]) -> dict[str, Any]:
    """Coerce a stats dict into the shapes the rest of the app assumes.

    WHY THIS EXISTS, 2026-09-09 (evening)
    The first stats editor stored whatever the form sent, which is always
    a string. Two shapes broke:

      * A numeric stat as text — "58" rather than 58. Harmless to store
        and harmless to display, which is why it got past a smoke test;
        fatal inside matching.whatif_deltas() and suggest_range(), which
        compare it against ints. One corrupted row took REACH down for
        every OTHER user whose pool contained them, which is why the
        error looked unrelated to the person who caused it.

      * A list stat as a single string — "English" rather than
        ["English"]. Silent: `"Thai" in "South Indian, Thai"` is True by
        substring, so a filter appears to work while meaning something
        else entirely.

    Applied on READ, in from_user_row(), so rows already written to the
    deployed database are repaired as they are loaded and no migration
    is needed. Writes are also correct now; this is what makes the
    existing damage stop mattering.

    Unrepairable values are DROPPED rather than guessed at — a weight of
    "heavy" becomes absent, which reads as "not answered" everywhere,
    instead of becoming a number nobody chose.
    """
    if not stats:
        return {}

    out = dict(stats)
    if out.get("employment_category") == "Freelancer":
        out["employment_category"] = "Self-employed"
    for key in STAT_RANGES:
        if key not in out or isinstance(out[key], int):
            continue
        try:
            out[key] = int(float(str(out[key]).strip()))
        except (TypeError, ValueError):
            out.pop(key, None)

    for key in MULTI_VALUE_STATS:
        if key not in out or out[key] is None:
            continue
        value = out[key]
        if isinstance(value, str):
            # A bare string is one choice. A comma-joined one is several,
            # which is how an older single-select rendered a list back.
            # dec3 phone fixes: unless the whole string IS a listed option —
            # "₹₹ · 800 – 2,000" is one budget band, not "₹₹ · 800 – 2" and "000".
            if value.strip() in STAT_OPTIONS.get(key, ()):
                out[key] = [value.strip()]
            else:
                out[key] = [part.strip() for part in value.split(",") if part.strip()]
        elif not isinstance(value, list):
            out[key] = [value]
        limit = MULTI_VALUE_LIMIT.get(key)
        if limit is not None:
            out[key] = out[key][:limit]

    for key, limit in MULTI_VALUE_LIMIT.items():
        if key in out and isinstance(out[key], list):
            out[key] = out[key][:limit]
    return out


STAT_UNITS: dict[str, str] = {
    key: unit for key, _label, unit, _lo, _hi, _ph
    in NUMERIC_STATS + OPTIONAL_NUMERIC_STATS
}


def validate_stats(form: dict[str, Any]) -> dict[str, Any]:
    """Validate and coerce the Stats step. Returns {"ok", "error", "stats"}.

    `form` is a plain dict; "languages" may be a list or a single string.
    In app.py, build it as:
        {**request.form.to_dict(), "languages": request.form.getlist("languages")}

    `stats` on success is the exact dict _generate_stats() returns, plus
    the derived income_band — ready to be folded into stats_json.
    """
    stats: dict[str, Any] = {}

    for key, label, _unit, low, high, _ph in NUMERIC_STATS:
        raw = str(form.get(key, "")).strip()
        if not raw:
            return {"ok": False, "error": f"{label} is needed to match you on it.", "stats": None}
        try:
            value = int(round(float(raw)))
        except ValueError:
            return {"ok": False, "error": f"{label} should be a number.", "stats": None}
        if not low <= value <= high:
            return {"ok": False, "error": f"{label} should be between {low} and {high} {_unit}.", "stats": None}
        stats[key] = value

    for key, label, options in CHOICE_STATS:
        value = str(form.get(key, "")).strip()
        if value not in options:
            return {"ok": False, "error": f"Choose a {label.lower()}.", "stats": None}
        stats[key] = value

    for key, label, options, _hint in MULTI_STATS:
        raw = form.get(key) or []
        if isinstance(raw, str):
            raw = [raw]
        chosen = [value for value in options if value in raw]
        if not chosen:
            return {"ok": False, "error": f"{label} — pick at least one.", "stats": None}
        stats[key] = sorted(chosen)

    # ── the optional half ───────────────────────────────────────────────
    # A field left blank is OMITTED, never stored as "" or 0. The absence
    # is load-bearing: REACH offers a lever only for a stat that is
    # actually there, so an empty string would quietly hand someone a
    # filter they never filled in.

    for key, label, unit, low, high, _ph in OPTIONAL_NUMERIC_STATS:
        if key == "height_cm":                     # client answer 6: cm or feet/inches, stored in cm
            import height_units
            value, problem = height_units.from_form(form, low, high)
            if problem:
                return {"ok": False, "error": problem, "stats": None}
            if value is not None:
                stats[key] = value
            continue
        raw = str(form.get(key, "")).strip()
        if not raw:
            continue
        try:
            value = int(round(float(raw)))
        except ValueError:
            return {"ok": False, "error": f"{label} should be a number, or left blank.", "stats": None}
        if not low <= value <= high:
            return {"ok": False, "error": f"{label} should be between {low} and {high} {unit}.", "stats": None}
        stats[key] = value

    for key, label, options in OPTIONAL_CHOICE_STATS:
        # 2026-09-09 (evening): ethnicity moved to multi-select, capped —
        # handled below rather than here.
        if key in MULTI_VALUE_STATS:
            continue
        value = str(form.get(key, "")).strip()
        if not value:
            continue
        if value not in options:
            return {"ok": False, "error": f"{label} is not one of the options.", "stats": None}
        stats[key] = value

    # round4-fixes-spec.md §5: a count is only a real answer when the person
    # said they have children. Refused rather than silently dropped, so a
    # form that says "No" and "2" doesn't quietly lose one of them.
    if "children_count" in stats and stats.get("has_children") != "Yes":
        return {"ok": False, "error": "Number of children only applies if you already have children.", "stats": None}

    for key, label, options, _hint in OPTIONAL_MULTI_STATS:
        raw = form.get(key) or []
        if isinstance(raw, str):
            raw = [raw]
        chosen = [value for value in options if value in raw]
        if chosen:
            stats[key] = sorted(chosen)

    # 2026-09-09 (evening), user's rule: "language, Cuisine and budget can
    # be multi-selectable. Ethnicity - maximum of 2 selectable."
    #
    # Budget is a list because two people pick a venue together and a
    # single band makes that a narrower search than it needs to be.
    # Ethnicity is a list because mixed descent is not a dropdown — and
    # it is capped, because a self-description is not a checklist either.
    for key, label, options in (
        ("budget", "Restaurant budget",
         locale_defaults.budget_bands_for(str(form.get("city", "")).strip())),
        ("ethnicity", "Ethnicity", dict(
            (k, opts) for k, _l, opts in OPTIONAL_CHOICE_STATS)["ethnicity"]),
        ("religion", "Religion", STAT_OPTIONS["religion"]),
    ):
        raw = form.get(key) or []
        if isinstance(raw, str):
            raw = [raw] if raw.strip() else []
        chosen = [value for value in options if value in raw]
        unknown = [value for value in raw if value not in options]
        if unknown:
            return {"ok": False,
                    "error": f"{label} — {unknown[0]!r} is not one of the options.",
                    "stats": None}
        limit = MULTI_VALUE_LIMIT.get(key)
        if limit is not None and len(chosen) > limit:
            return {"ok": False,
                    "error": f"{label} — pick at most {limit}.", "stats": None}
        if chosen:
            stats[key] = sorted(chosen)

    # Salary is optional (client answer 2): blank is omitted; a typed value must be valid.
    if str(form.get("salary") or "").strip():
        band = bracket_for(form.get("salary"))
        if band is None:
            return {"ok": False, "error": "Enter your annual salary in rupees, or leave it blank. Only the bracket is ever shown.", "stats": None}
        stats["income_band"] = band

    city = str(form.get("city", "")).strip()
    if city not in CITIES_FOR_SIGNUP:
        return {"ok": False, "error": "Choose your city.", "stats": None}

    gender = str(form.get("gender", "")).strip()
    if gender not in GENDERS_FOR_SIGNUP:
        return {"ok": False, "error": "Choose a gender — matching uses it to pick the candidate pool.", "stats": None}

    return {"ok": True, "error": None, "stats": stats, "city": city, "gender": gender}


# ── Step 3: Chemistry (activity sort) ─────────────────────────────────────


def validate_activities(sorted_map: dict[str, str]) -> dict[str, Any]:
    """Check the activity sort. Returns {"ok", "error", "activities"}."""
    clean = {
        activity: bucket
        for activity, bucket in (sorted_map or {}).items()
        if activity in ACTIVITIES and bucket in BUCKET_IDS
    }
    if len(clean) < MIN_SORTED:
        return {
            "ok": False,
            "error": f"Sort at least {MIN_SORTED} activities ({len(clean)}/{MIN_SORTED} so far).",
            "activities": None,
        }
    return {"ok": True, "error": None, "activities": clean}


def build_skills(activities: dict[str, str]) -> dict[str, Any]:
    """The skills_json payload: the raw sort plus a bucket index, so a
    match view can answer "what do we both want to improve at" without
    re-grouping on every render."""
    by_bucket: dict[str, list[str]] = {bucket_id: [] for bucket_id, _, _ in BUCKETS}
    for activity, bucket in sorted(activities.items()):
        by_bucket[bucket].append(activity)
    return {"activities": dict(sorted(activities.items())), "by_bucket": by_bucket}


# ── Preferences ───────────────────────────────────────────────────────────


def default_preferences(stats: dict[str, Any]) -> dict[str, Any]:
    """Starting REACH filters for a self-registered user.

    Every value is deliberately one step in from the widest option, so the
    REACH lever machinery has somewhere to widen to. nationality, religion
    and education MUST be exact members of generate_users.NATIONALITY_OPTIONS,
    RELIGION_OPTIONS and EDUCATION_OPTIONS respectively —
    matching._next_wider_option() looks the current value up in those
    lists, and an off-list value would make the widen lever a no-op.

    No dealbreakers are assumed on the user's behalf. A dealbreaker is a
    hard exclusion of other people; the product should never invent one
    silently, so this starts empty and the user adds their own.
    """
    age = int(stats.get("age", 32))
    adjustable: dict[str, Any] = {
        "age": [max(21, age - 6), age + 6],
        # Distance has no backing stat — it is derived from two cities, and
        # city is always given — so it is always available.
        "distance_km": [0, 30],
        "nationality": ["IN", "NRI"],
        # round3-fixes-spec.md §4.3: education is mandatory at sign-up
        # (onboarding.CHOICE_STATS), same as nationality — always
        # available, never gated on a later stat fill-in.
        "education": ["Bachelor's", "Master's", "Doctorate"],
    }

    # 2026-09-04, user's rule: REACH filters on what you actually keyed in.
    # A lever with no stat behind it is not created, so it cannot be widened,
    # cannot silently exclude anyone, and shows up in REACH as something you
    # unlock by filling the field in. Giving people a height filter when they
    # never told us their height is how a filter ends up meaning nothing.
    for key, default in (("height_cm", [150, 195]),
                         ("weight_kg", [45, 95]),
                         ("waist_in", [24, 40])):
        if stats.get(key) is not None:
            adjustable[key] = default

    if stats.get("religion"):
        adjustable["religion"] = ["same", "related"]

    return {"fixed": {"dealbreakers": []}, "adjustable": adjustable}


# ── Assembly ──────────────────────────────────────────────────────────────


def build_user_row(
    user_id: str,
    city: str,
    gender: str,
    stats: dict[str, Any],
    visions: list[dict[str, Any]],
    activities: dict[str, str],
    journey_state: str = "onboarding",
    bgv_status: str = "declared",
) -> dict[str, Any]:
    """One User table row, in generate_users.to_user_row()'s exact shape.

    journey_state starts at 'onboarding' — the schema's own first state.
    Segment B (BGV) is what moves it to 'dating'; nobody reaches the
    weekly match rotation straight off the sign-up form.
    """
    import json

    stats_all = {
        "city": city,
        "gender": gender,
        "age_band": age_band_for(int(stats["age"])),
        **stats,
    }
    return {
        "id": user_id,
        "journey_state": journey_state,
        "bgv_status": bgv_status,
        "stats_json": json.dumps(stats_all, ensure_ascii=False),
        "vision_json": json.dumps(visions, ensure_ascii=False),
        "skills_json": json.dumps(build_skills(activities), ensure_ascii=False),
        "preferences_json": json.dumps(default_preferences(stats), ensure_ascii=False),
    }


def blank_draft() -> dict[str, Any]:
    """The empty onboarding draft held in the session between steps.

    Nothing is written to the database until the final step, so an
    abandoned sign-up leaves no half-built User row behind.
    """
    return {"email": None, "phone": None, "vision": None, "stats": None, "activities": {}}
