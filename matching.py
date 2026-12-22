"""Pure matching-service functions for REACH (docs/agent-1-reach.pdf).

REACH's own boundary: "Query the DB, compute counts, or run matching math"
belongs to the matching service, never the LLM. This module IS that
matching service's math — deterministic, no LLM, safe to unit-test.

Functions:
    fits_filters(user_a, user_b)     — does B satisfy every filter A stated?
    mutual_open(user_a, user_b)      — do A and B fit each other's filters?
    determine_match_count(...)       — docs/dating-stage-spec.md §2's honest
                                        weekly match count, incl. BGV lanes
                                        and the 8-week recent-match exclusion.
    reciprocity_counts(user, pool)   — REACH's `reciprocity` object.
    whatif_deltas(user, pool)        — REACH's `whatif[]` array.
    apply_lever_widen(user, lever)   — persist one whatif suggestion's step.
    set_range(user, lever, lo, hi)   — persist a person's own direct slider
                                        edit; unlike apply_lever_widen this
                                        MAY narrow (see set_range's docstring).
    suggest_range(pool, lever, ...)  — deterministic percentile-based
                                        "recommended range" for one lever.
    build_reach_input(user, pool)    — assembles the full §3 input JSON.

preferences.adjustable's numeric levers (age, height_cm, weight_kg,
waist_in, distance_km) are all [min, max] ranges — extended past REACH's
originally-documented single-threshold height_min_cm (docs/agent-1-
reach.pdf §3) at the user's explicit request for symmetric min/max control
on every one of them, including distance (see generate_users.py's
docstring for the reasoning on why a minimum distance is a real thing
someone might want).

Rules enforced throughout (docs/CLAUDE.md, docs/agent-1-reach.pdf §4):
    - whatif_deltas/apply_lever_widen only ever WIDEN a lever, never narrow
      it — set_range is the one exception, and only because it's the
      person editing their own filter directly, not REACH suggesting
      anything (see set_range's docstring for that distinction).
    - fixed.dealbreakers are never touched by whatif_deltas.
    - nationality/religion levers are marked "sensitive": true.
    - No appearance/skin-tone field is read or produced anywhere here —
      height_cm/weight_kg/waist_in are self-declared numeric STATS (like
      income band), not appearance data, and nothing in this module ever
      renders or infers what a person looks like.
    - fits_filters() only ever pairs opposite genders — the demo/testing
      scope is explicitly straight matching for now (no orientation field
      exists in Stats yet). This is a deliberate, temporary product-scope
      decision, not a technical limit; see fits_filters()'s own docstring.

Expects user records shaped like generate_users.py's output (or a User
table row's stats_json/vision_json/preferences_json, reassembled into that
same shape before calling in).
"""

from __future__ import annotations

from typing import Any

from generate_users import NATIONALITY_OPTIONS, RELIGION_OPTIONS, EDUCATION_OPTIONS

# Approximate straight-line distances (km, rounded) between the 7 cities
# generate_users.py draws from. Illustrative for this simulation, not
# survey-grade GIS data.
_CITY_DISTANCES_KM: dict[frozenset[str], int] = {
    frozenset({"Delhi", "Mumbai"}): 1150,
    frozenset({"Delhi", "Bangalore"}): 1740,
    frozenset({"Delhi", "Hyderabad"}): 1260,
    frozenset({"Delhi", "Chennai"}): 1760,
    frozenset({"Delhi", "Pune"}): 1180,
    frozenset({"Delhi", "Kolkata"}): 1300,
    frozenset({"Mumbai", "Bangalore"}): 840,
    frozenset({"Mumbai", "Hyderabad"}): 620,
    frozenset({"Mumbai", "Chennai"}): 1030,
    frozenset({"Mumbai", "Pune"}): 120,
    frozenset({"Mumbai", "Kolkata"}): 1650,
    frozenset({"Bangalore", "Hyderabad"}): 500,
    frozenset({"Bangalore", "Chennai"}): 290,
    frozenset({"Bangalore", "Pune"}): 700,
    frozenset({"Bangalore", "Kolkata"}): 1550,
    frozenset({"Hyderabad", "Chennai"}): 520,
    frozenset({"Hyderabad", "Pune"}): 500,
    frozenset({"Hyderabad", "Kolkata"}): 1200,
    frozenset({"Chennai", "Pune"}): 1000,
    frozenset({"Chennai", "Kolkata"}): 1360,
    frozenset({"Pune", "Kolkata"}): 1560,
}

# Coarse family grouping used only to resolve the "related" religion tier
# below — not a theological or product judgement. A real product would need
# this reviewed rather than inherited from a simulation fixture.
_RELIGION_FAMILY = {
    "Hindu": "dharmic",
    "Sikh": "dharmic",
    "Spiritual": "dharmic",
    "Muslim": "abrahamic",
    "Christian": "abrahamic",
    "None": "unaffiliated",
}

_VEG_COMPATIBLE_DIETS = {"Vegetarian", "Vegan", "Jain"}

# 2026-09-10: the values these read live in generate_users.SMOKING /
# DRINKING. Kept as literals here rather than imported, because matching
# must not depend on the generator — a self-registered user picks from
# the same list in onboarding.
_NON_SMOKER_OK = {"Never", "Quitting"}
_NON_DRINKER_OK = {"Never", "Socially"}

# Every one of these is a [min, max] range in preferences.adjustable,
# checked directly against the matching stats.KEY on the candidate.
# distance_km is also a range but isn't a stats field (it's derived from
# both users' cities), so it's handled separately in fits_filters().
RANGE_LEVERS = ["age", "height_cm", "weight_kg", "waist_in"]

# Step size each lever's quick "Widen" action expands both min and max by
# (min -= step, max += step). Chosen to feel like a gentle nudge, not a
# jump straight to the recommended range — see suggest_range() for that.
_WIDEN_STEP = {"age": 3, "height_cm": 3, "weight_kg": 4, "waist_in": 2, "distance_km": 12}
_LEVER_FLOOR = {"age": 18, "height_cm": 0, "weight_kg": 0, "waist_in": 0, "distance_km": 0}


def city_distance_km(city_a: str, city_b: str) -> int:
    """Approximate distance between two cities; 0 for the same city."""
    if city_a == city_b:
        return 0
    return _CITY_DISTANCES_KM[frozenset({city_a, city_b})]


def _has_vision(user: dict[str, Any], key: str) -> bool:
    return any(v["key"] == key for v in user["visions"])


# ── "any" / ignore ────────────────────────────────────────────────────────
# 2026-09-10, user's rule: "Can we have ignore/showall option in REACH -
# so that some filters are ignored and the answer can be any. Like
# religion, budget, Nationality, smoking etc."
#
# Stored as preferences["ignored"], a plain list of names. Deliberately
# NOT a sentinel inside adjustable[lever]: that field holds ranges and
# lists, and putting the string "any" in it is exactly the shape that put
# a KeyError in the middle of a pool scan on 2026-09-10. A separate list
# is additive, JSON-safe, and absent on every row written before today —
# which reads as "nothing ignored", so no existing user changes.
#
# Ignoring is not deleting. The range or the dealbreaker stays exactly
# where the person left it and comes back the moment they switch it on
# again, which is what makes it safe to offer as a one-click experiment.
IGNORABLE_LEVERS = ("age", "height_cm", "weight_kg", "waist_in",
                    "distance_km", "nationality", "religion", "education")
RETIRED_DEALBREAKERS = {"wants_kids", "no_kids_wanted"}
IGNORABLE_DEALBREAKERS = ("veg_only",
                          "non_smoker", "non_drinker",
                          # round4-fixes-spec.md §5: children a candidate
                          # ALREADY has (stats.has_children) — not the
                          # Kids pillar used for future-parenting compatibility.
                          "no_existing_children", "has_existing_children")
# City-wide travel requires its own affirmative choice. Bulk widening never changes it.
IGNORABLE = IGNORABLE_LEVERS + IGNORABLE_DEALBREAKERS + ("marital_history",)

# Gender is absent on purpose. It is not a preference in this model, it
# is who the person is looking for, and there is no orientation field to
# read yet — see fits_filters().


def ignored_set(preferences: dict[str, Any] | None) -> set[str]:
    """What this person has switched off. Tolerant of every shape a row
    written before today can be in."""
    raw = (preferences or {}).get("ignored")
    if isinstance(raw, str):
        raw = [raw]
    return {name for name in (raw or []) if name in IGNORABLE}


# Two answers to the same question. Turning one on turns the other off,
# because holding both means no candidate can ever satisfy you.
_OPPOSITES = {"wants_kids": "no_kids_wanted", "no_kids_wanted": "wants_kids",
              "no_existing_children": "has_existing_children",
              "has_existing_children": "no_existing_children"}


def _saved_ignored(prefs, names):
    # Keep the meaning of a legacy area filter until the member saves date areas.
    if 'neighbourhoods' in (prefs.get('ignored') or []):
        return sorted(set(names) | {'neighbourhoods'})
    return sorted(names)


def set_ignored(user: dict[str, Any], name: str, ignore: bool) -> dict[str, Any]:
    """Switch one filter to Any, or back on. Returns a new user dict.

    2026-09-10: this used to only ever remove a name from the ignore
    list, which meant a dealbreaker the person had never set could be
    switched to Any and then never switched back — the control worked in
    one direction. Someone who does not currently filter on smoking is
    ALREADY on Any, and turning that off has to mean "start filtering",
    so switching a dealbreaker on adds the tag.

    The user's rule was "someone can not care and Say Any or choose a
    specific one" — both halves, and the second half needs this.
    """
    if name not in IGNORABLE:
        raise ValueError(f"{name!r} cannot be set to any")

    prefs = user["preferences"]
    current = ignored_set(prefs)
    current = current | {name} if ignore else current - {name}
    tags = list(prefs.get("fixed", {}).get("dealbreakers", []))

    if name in IGNORABLE_DEALBREAKERS and not ignore:
        if name not in tags:
            tags.append(name)
        # Wanting kids and not wanting them are the same question.
        opposite = _OPPOSITES.get(name)
        if opposite and opposite in tags:
            tags.remove(opposite)
            current = current - {opposite}

    return {**user, "preferences": {
        **prefs,
        "fixed": {**prefs["fixed"], "dealbreakers": tags},
        "ignored": _saved_ignored(prefs, current),
    }}


def set_ignored_all(user: dict[str, Any], ignore: bool, *, include_neighbourhoods=True) -> dict[str, Any]:
    """Show everyone, or put every filter back. The bulk action behind
    "Show all" — and the reason ignoring never deletes anything."""
    import meeting_area
    prefs = dict(user["preferences"])
    if ignore and include_neighbourhoods and meeting_area.scoped(user):
        prefs.setdefault("previous_date_areas", prefs.get("date_areas"))
        prefs["date_areas"] = ["Any"]
    elif not ignore and "previous_date_areas" in prefs:
        prior = prefs.pop("previous_date_areas")
        if prior:
            prefs["date_areas"] = prior
        else:
            prefs.pop("date_areas", None)
    return {**user, "preferences": {
        **prefs,
        "ignored": _saved_ignored(user["preferences"], IGNORABLE if ignore else []),
        "health_filter_ignored": bool(ignore),
        "work_verification_ignored": bool(ignore),
    }}


def active_filter_names(user: dict[str, Any]) -> list[str]:
    """Filters this person is actually being narrowed by right now."""
    prefs = user["preferences"]
    off = ignored_set(prefs)
    names = [lever for lever in IGNORABLE_LEVERS
             if lever in prefs["adjustable"] and lever not in off]
    import partner_preferences
    if prefs.get('partner_choices', {}).get('marital_history') and 'marital_history' not in off:
        names.append('marital_history')
    if partner_preferences.selected_areas(user):
        names.append('neighbourhoods')
    names += [tag for tag in prefs.get("fixed", {}).get("dealbreakers", []) if tag not in off and tag not in RETIRED_DEALBREAKERS]
    return names


def _dealbreaker_satisfied(tag: str, candidate: dict[str, Any]) -> bool:
    """Check one of user_a's fixed.dealbreakers tags against candidate B.

    2026-09-10: "non_smoker" and "non_drinker" used to be treated as
    vacuously satisfied, because there was no field to check. There is
    now — smoking and drinking are real Stats — so a person who set that
    dealbreaker stops being quietly ignored. A blank answer does NOT
    satisfy it, for the same reason a blank diet does not satisfy
    veg_only: a hard exclusion is not waived because the other person
    left the field empty.

    "Quitting" counts as satisfying non_smoker. Someone who has set that
    dealbreaker is excluding a smoking habit, and refusing the person
    doing something about theirs is not what they asked for.

    wants_kids/no_kids_wanted check the Kids vision's PRESENCE, not a
    stance — generate_users.py no longer decides a Kids stance at Dating
    signup (that's deferred to the /road/vision step, once a couple is
    actually together), so at match time "wants kids" is exactly what a
    candidate having "Kids" among their selected visions means; its
    absence is what "no_kids_wanted" checks for.
    """
    if tag == "non_smoker":
        return candidate["stats"].get("smoking") in _NON_SMOKER_OK
    if tag == "non_drinker":
        return candidate["stats"].get("drinking") in _NON_DRINKER_OK
    if tag == "veg_only":
        # An undeclared diet cannot satisfy a veg-only dealbreaker. Same
        # rule as the range levers: a hard exclusion is not waived just
        # because the other person left the field blank.
        return candidate["stats"].get("diet") in _VEG_COMPATIBLE_DIETS
    if tag == "wants_kids":
        return _has_vision(candidate, "Kids")
    if tag == "no_kids_wanted":
        return not _has_vision(candidate, "Kids")
    # round4-fixes-spec.md §5: existing children, from the declared stat. An
    # undeclared answer satisfies neither — same rule as a blank diet for
    # veg_only: a hard exclusion is not waived because the field is empty.
    if tag == "no_existing_children":
        return candidate["stats"].get("has_children") == "No"
    if tag == "has_existing_children":
        return candidate["stats"].get("has_children") == "Yes"
    return True


def _nationality_fits(accepted: list[str], candidate_nationality: str | None) -> bool:
    if any(n.lower() == "any" for n in accepted):
        return True
    return candidate_nationality is not None and candidate_nationality in accepted


def _education_fits(accepted: list[str], candidate_education: str | None) -> bool:
    """round3-fixes-spec.md §4.3. Exact-match against the accepted tier,
    same shape as _nationality_fits — no "any" sentinel to check for,
    because EDUCATION_OPTIONS' widest tier already lists every value
    generate_users.EDUCATION can hold."""
    return candidate_education is not None and candidate_education in accepted


def _religion_fits(tiers,own_religion,candidate_religion):
    if any(t.lower()=='any' for t in tiers):return True
    own=own_religion if isinstance(own_religion,list) else [own_religion]
    other=candidate_religion if isinstance(candidate_religion,list) else [candidate_religion]
    for a in own:
        for b in other:
            if not isinstance(a,str) or not isinstance(b,str):continue
            if 'same' in tiers and a==b:return True
            family=_RELIGION_FAMILY.get(a)
            if 'related' in tiers and family is not None and family==_RELIGION_FAMILY.get(b):return True
    return False


def _stances(user: dict[str, Any]) -> dict[str, set[str]]:
    return {v["key"]: set(v.get("stance") or []) for v in user["visions"]}


def kids_intent(user):
    return user.get('stats', {}).get('kids_intent') or (
        'want' if any(v['key'] == 'Kids' for v in user['visions']) else 'undecided')


def vision_summary(user):
    import vision_plans
    if not user.get('visions'):
        return None
    plan = user['stats'].get('vision_template') or vision_plans.plan_for(_stances(user))
    return {'plan': vision_plans.LABELS.get(plan, 'Custom together'), 'kids_intent': kids_intent(user),
            'pillars': [v['key'] for v in user['visions']]}


def visions_compatible(user_a: dict[str, Any], user_b: dict[str, Any]) -> bool:
    """Whether two people's visions can meet.

    2026-09-10, user's two rules, which turn out to be one rule:

      "matches can be selected if their bare minimum matches. Like say
       someone selects intimacy emotional and another one selects both.
       Then it should be a match, as there is a point for later
       correction."

      "if someone selects kids Naturally and another one selects
       Surrogacy or Adoption or both then it is excluded."

    Both are: **for a pillar they have both chosen, their stances must
    overlap.** Emotional against Emotional+Physical overlaps, so it is a
    match and the difference is something to talk about later. Naturally
    against Surrogacy+Adoption does not overlap at all, so there is
    nothing to build on and it is not a match.

    One rule, stated once, applied to every pillar — rather than a
    special case per pillar, which is how Kids ended up with a rule
    Intimacy did not have.

    A pillar only ONE of them chose is not a disagreement about stance.
    Silence is not dissent. Future parenting is governed here; REACH's
    children filters refer only to children already present in Stats.

    A pillar chosen with no stance recorded (VISION_STANCE_AT_SIGNUP)
    likewise cannot disagree with anything, so it passes.
    """
    if {kids_intent(user_a), kids_intent(user_b)} == {'want','no'}:
        return False
    a, b = _stances(user_a), _stances(user_b)
    for key in a.keys() & b.keys():
        if not a[key] or not b[key]:
            continue
        if not (a[key] & b[key]):
            return False
    return True


def fits_filters(user_a: dict[str, Any], user_b: dict[str, Any]) -> bool:
    """True if candidate user_b satisfies every filter user_a has stated —
    both preferences.fixed.dealbreakers and preferences.adjustable.

    Demo-scope note: this simulation currently only models straight
    matching — a candidate of the same gender never fits, full stop, no
    adjustable lever overrides it. There's no orientation/seeking field in
    Stats yet; every user is implicitly "seeking the opposite gender."
    Opening this up to other orientations later means adding that real
    field and reading it here, not deleting this check."""
    # Client answer 5 (2026-11-27): REACH filters are Stats-only. Health openness and
    # work-verification (checks) preferences no longer filter anyone; saved answers are
    # kept, not deleted. What remains: gender, the Vision rule, and Stats filters.
    if not user_a.get("gender") or not user_b.get("gender") or user_a["gender"] == user_b["gender"]:
        return False

    # The visions come before the filters. Filters are preferences a
    # person can set to any; a vision that cannot meet the other person's
    # is the product saying no, and is not ignorable.
    if not visions_compatible(user_a, user_b):
        return False

    prefs = user_a.get("preferences") or {}
    off = ignored_set(prefs)

    import partner_preferences
    explicit = prefs.get("partner_choices", {})
    if not partner_preferences.area_fit(user_a, user_b) or not partner_preferences.fits(prefs, user_b["stats"]):
        return False
    overridden = {partner_preferences.key(f) for f in explicit}
    for tag in prefs.get("fixed", {}).get("dealbreakers", []):
        if tag in overridden:
            continue
        if tag in off or tag in RETIRED_DEALBREAKERS:
            continue
        if not _dealbreaker_satisfied(tag, user_b):
            return False

    adj = prefs.get("adjustable", {})
    b_stats = user_b["stats"]

    # 2026-09-04, user's rule: only filters the user actually keyed in
    # apply. Two separate absences, with deliberately different answers:
    #
    #   * user_a has no lever for this field — they never gave the stat, so
    #     they are not filtering on it and every candidate passes.
    #   * user_b has no such stat — user_a IS filtering on it and there is
    #     nothing to check against, so user_b does not pass. That is what
    #     makes filling your stats in worth doing: undeclared fields keep
    #     you out of granular searches rather than sailing through them.
    for field in RANGE_LEVERS:
        if field not in adj or field in off:
            continue
        lo, hi = adj[field]
        value = b_stats.get(field)
        if value is None:
            return False
        if not (lo <= value <= hi):
            return False

    if "distance_km" in adj and "distance_km" not in off:
        dist_lo, dist_hi = adj["distance_km"]
        distance = city_distance_km(user_a["city"], user_b["city"])
        if not (dist_lo <= distance <= dist_hi):
            return False

    if "nationality" not in explicit and "nationality" in adj and "nationality" not in off:
        if not _nationality_fits(adj["nationality"], b_stats.get("nationality")):
            return False

    if "education" not in explicit and "education" in adj and "education" not in off:
        if not _education_fits(adj["education"], b_stats.get("education")):
            return False

    # A religion filter needs BOTH sides declared: "same" and "related" are
    # both relative to user_a's own, so with either missing there is no
    # question to answer and the filter simply does not apply.
    own_religion = user_a["stats"].get("religion")
    if "religion" not in explicit and "religion" in adj and own_religion and "religion" not in off:
        if not _religion_fits(adj["religion"], own_religion, b_stats.get("religion")):
            return False

    return True


def mutual_open(user_a: dict[str, Any], user_b: dict[str, Any]) -> bool:
    """True if each of user_a and user_b fits the other's stated filters."""
    return fits_filters(user_a, user_b) and fits_filters(user_b, user_a)


def eligible_candidates(
    user: dict[str, Any],
    pool: list[dict[str, Any]],
    locked_in_ids: set[str],
    recent_match_ids: set[str],
) -> list[dict[str, Any]]:
    """Every candidate in `pool` that could honestly be matched to `user`
    right now (docs/dating-stage-spec.md §2's determine_match_count
    pseudocode, minus the final min(3, ...) cap — cadence.py's match
    generator needs the actual candidates, not just a count). Empty
    immediately if `user`'s own bgv_status isn't 'verified' (Lane B gets
    no matches at all — see determine_match_count's docstring).

    `locked_in_ids`/`recent_match_ids` are plain sets the CALLER computes
    from persisted LockIn/Match rows — keeps this function DB-free and
    unit-testable like everything else in this module."""
    import launch_controls
    if not launch_controls.cleared(user["bgv_status"]):
        return []          # weekly matches open at verification (a date needs both cleared; see launch_controls)
    import reach_access    # client answer 5: one visibility rule
    return [
        c
        for c in _pool_excluding_self(user, pool)
        if mutual_open(user, c)
        and launch_controls.cleared(c["bgv_status"])
        and reach_access.visible(user, c) and reach_access.visible(c, user)
        and c["user_id"] not in locked_in_ids
        and c["user_id"] not in recent_match_ids
    ]


def determine_match_count(
    user: dict[str, Any],
    pool: list[dict[str, Any]],
    locked_in_ids: set[str],
    recent_match_ids: set[str],
) -> int:
    """docs/dating-stage-spec.md §2's exact rule: up to 3 matches a week,
    sized to `user`'s honest available pool — never fabricated to fill a
    slot. Zero is a valid, honest outcome (§12's "honest counts" guardrail:
    "never pad match slots"). See eligible_candidates() for the filter
    itself (mutual_open, both sides bgv_status=='verified', not locked in,
    not a recent-8-week match) — this just caps its length at 3."""
    return min(3, len(eligible_candidates(user, pool, locked_in_ids, recent_match_ids)))


def _pool_excluding_self(user: dict[str, Any], pool: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [p for p in pool if p["user_id"] != user["user_id"]]


def reciprocity_counts(user: dict[str, Any], pool: list[dict[str, Any]]) -> dict[str, Any]:
    """REACH's `reciprocity` object: how many candidates fit the user's own
    filters, and how many of those are mutually open."""
    candidates = _pool_excluding_self(user, pool)
    fits = sum(1 for c in candidates if fits_filters(user, c))
    mutual = sum(1 for c in candidates if mutual_open(user, c))
    return {
        "fits_user_filters": fits,
        "mutual_open": mutual,
        "no_realistic_matches": mutual == 0,
    }


def _next_wider_option(options: list[list[str]], current: list[str]) -> list[str]:
    """Find `current` in the tiered `options` sequence and return the next
    wider tier, or `current` unchanged if it's already the widest (or
    unrecognized) — never narrows, never invents a tier."""
    for i, option in enumerate(options):
        if option == current:
            return options[i + 1] if i + 1 < len(options) else current
    return current


def _widened_user(user: dict[str, Any], lever: str) -> tuple[dict[str, Any], Any, Any]:
    """Return (widened_copy, from_value, to_value) for one lever. Only the
    named adjustable field changes; fixed.dealbreakers is never touched."""
    adj = user["preferences"]["adjustable"]
    widened = {
        **user,
        "preferences": {
            "fixed": user["preferences"]["fixed"],
            "adjustable": dict(adj),
        },
    }
    new_adj = widened["preferences"]["adjustable"]

    if lever in LEVERS and lever not in adj:
        raise ValueError(
            f"Lever {lever!r} has no filter to widen — this user never gave "
            f"their {LEVER_STAT.get(lever, lever)}. Check available_levers() first."
        )

    if lever in _WIDEN_STEP:  # age, height_cm, weight_kg, waist_in, distance_km — all [min,max]
        lo, hi = adj[lever]
        step = _WIDEN_STEP[lever]
        floor = _LEVER_FLOOR[lever]
        from_value, to_value = [lo, hi], [max(floor, lo - step), hi + step]
    elif lever == "nationality":
        from_value = adj["nationality"]
        to_value = _next_wider_option(NATIONALITY_OPTIONS, adj["nationality"])
    elif lever == "religion":
        from_value = adj["religion"]
        to_value = _next_wider_option(RELIGION_OPTIONS, adj["religion"])
    elif lever == "education":
        from_value = adj["education"]
        to_value = _next_wider_option(EDUCATION_OPTIONS, adj["education"])
    else:
        raise ValueError(f"Unknown lever: {lever!r}")

    new_adj[lever] = to_value
    return widened, from_value, to_value


_SENSITIVE_LEVERS = {"nationality", "religion"}
LEVERS = ["age", "height_cm", "weight_kg", "waist_in", "distance_km", "nationality", "religion", "education"]

# 2026-09-04, user's rule: REACH filters on what the user actually keyed
# in. A lever exists only where the backing stat does, so the whole lever
# machinery has to ask before it reaches.
LEVER_STAT = {
    # Client answer 5: REACH filters follow the member's own Stats, age included.
    "age": "age",
    "height_cm": "height_cm",
    "weight_kg": "weight_kg",
    "waist_in": "waist_in",
    "religion": "religion",
    # bug-age (Dec): nationality and education follow the member's own Stats too. Before, a
    # self-registered member whose saved filters lacked them was told to "add" a value they
    # had already given.
    "nationality": "nationality",
    "education": "education",
}

# bug-age: a lever that is not a range around the member's own value opens at its WIDEST tier
# when its stat exists, so opening it never silently excludes anyone ("a filter cannot quietly
# exclude people"). The member narrows it themselves. (New sign-ups still start from
# onboarding.default_preferences.)
OPEN_ON_STAT = {
    "nationality": NATIONALITY_OPTIONS[-1],
    "education": EDUCATION_OPTIONS[-1],
}


# How wide a newly unlocked range starts, either side of the person's own
# value. Wide enough to be useful on day one, narrow enough that it is
# obviously theirs to adjust — REACH's whole point is that you move it.
_UNLOCK_SPREAD = {"age": 6, "height_cm": 12, "weight_kg": 15, "waist_in": 5}


def unlock_levers_for(preferences: dict[str, Any],
                      stats: dict[str, Any]) -> dict[str, Any]:
    """Open any lever whose backing stat now exists.

    2026-09-09 (evening), user's rule: "Filters/Stats you have just
    keyedin/unlocked is not getting updated. even after Stats - height,
    weight, waist have been updated."

    They were not, and locked_levers() was telling the truth about it: a
    lever exists only where the backing preference range does, and saving
    a STAT never touched preferences. So "fill this in to unlock the
    filter" was an instruction the app did not itself honour.

    Only ever ADDS. A range someone has already set is theirs and is left
    exactly as it is — this opens doors, it does not redecorate.
    Returns a new dict; does not mutate the input.
    """
    adjustable = dict((preferences or {}).get("adjustable") or {})
    out = {**(preferences or {}), "adjustable": adjustable}

    # Older signups saved the member's faith names where a comparison tier
    # belongs. Normalise on read. Explicit partner choices and ignored filters
    # are separate and always take precedence.
    legacy = adjustable.get("religion")
    if isinstance(legacy, list) and legacy and all(
            isinstance(v, str) and v in _RELIGION_FAMILY for v in legacy):
        adjustable["religion"] = ["same"]

    for lever, stat_key in LEVER_STAT.items():
        if lever in adjustable:
            continue
        value = (stats or {}).get(stat_key)
        if value in (None, "", []):
            continue

        if lever in _UNLOCK_SPREAD and isinstance(value, (int, float)):
            spread = _UNLOCK_SPREAD[lever]
            adjustable[lever] = [int(value) - spread, int(value) + spread]
        elif lever in OPEN_ON_STAT:
            adjustable[lever] = list(OPEN_ON_STAT[lever])
        elif lever == "religion":
            # Not a range. Opens on the person's own answer, which is the
            # narrowest honest starting point — and a sensitive lever, so
            # it is never widened for them automatically.
            adjustable[lever] = ["same"]
    return out


def available_levers(user: dict[str, Any]) -> list[str]:
    """The levers this user can actually move."""
    adj = user["preferences"]["adjustable"]
    return [lever for lever in LEVERS if lever in adj]


def locked_levers(user: dict[str, Any]) -> list[dict[str, str]]:
    """The levers they cannot move yet, and the stat that would unlock
    each. This is the honest half of the rule: rather than hiding a filter
    someone has not earned, REACH names it and says what to fill in."""
    adj = user["preferences"]["adjustable"]
    return [
        {"lever": lever, "needs": LEVER_STAT.get(lever, lever)}
        for lever in LEVERS
        if lever not in adj
    ]


def apply_lever_widen(user: dict[str, Any], lever: str) -> dict[str, Any]:
    """Public entry point for actually applying one lever's widen step —
    the same computation whatif_deltas() uses internally to preview a
    delta, exposed so a caller (e.g. the Flask app, when a user acts on a
    what-if suggestion) can persist it. Never narrows, never touches
    fixed.dealbreakers; returns a new user dict, doesn't mutate the input."""
    widened, _from_value, _to_value = _widened_user(user, lever)
    return widened


def set_range(user: dict[str, Any], lever: str, lo: float, hi: float) -> dict[str, Any]:
    """Directly set one range lever (age/height_cm/weight_kg/waist_in/
    distance_km) to [lo, hi] — for a slider the person drags themselves,
    distinct from apply_lever_widen()'s gentle nudge. This is the user
    re-editing their OWN stated preference, not an AI-suggested widen, so
    unlike whatif_deltas() it's allowed to narrow — REACH's "never narrows"
    rule governs what the *simulator* proactively suggests, not what a
    person can do to their own filter by hand."""
    if lever not in _WIDEN_STEP or lever in _SENSITIVE_LEVERS:
        raise ValueError(f"set_range doesn't apply to lever {lever!r}")
    lo, hi = min(lo, hi), max(lo, hi)
    adj = user["preferences"]["adjustable"]
    return {
        **user,
        "preferences": {
            "fixed": user["preferences"]["fixed"],
            "adjustable": {**adj, lever: [lo, hi]},
        },
    }


# 2026-09-10, user's report: "AI recommended part is not right. Even for
# 65 year old it recommends age of 31-40. Can you check this? Make it a
# generic + or - 10."
#
# It was right about what it computed and wrong about what it was for.
# suggest_range() returns the pool's interquartile range, so it said
# "31-40" to a 65-year-old and to a 24-year-old alike — a fact about the
# population, printed under a slider that belongs to one person. A
# recommendation that ignores who is reading it is not a recommendation.
#
# Anchored on the person's own value instead. One spread, ten, for every
# lever, because a rule you can state in a sentence is one the person can
# argue with — and arguing with it is what the slider is for.
RECOMMEND_SPREAD = 10

# Waist is the one place ±10 inches would span the whole scale, so it
# keeps a tighter spread. Everything else is the generic ten.
RECOMMEND_SPREAD_BY_LEVER = {"waist_in": 5}


def recommend_range(own_value: Any, lever: str) -> tuple[int, int] | None:
    """The recommended range for one person: their own value, plus and
    minus ten. None when they have not given the stat — there is nothing
    honest to anchor on, and REACH already tells them what to fill in.

    Clamped at each lever's floor so age never recommends 8.
    """
    if lever not in RANGE_LEVERS:
        return None
    if not isinstance(own_value, (int, float)) or isinstance(own_value, bool):
        return None
    spread = RECOMMEND_SPREAD_BY_LEVER.get(lever, RECOMMEND_SPREAD)
    floor = _LEVER_FLOOR.get(lever, 0)
    return max(floor, int(own_value) - spread), int(own_value) + spread


def suggest_range(pool: list[dict[str, Any]], lever: str, gender: str | None = None, lo_percentile: float = 25, hi_percentile: float = 75) -> tuple[float, float] | None:
    """A deterministic, explainable "recommended range" for one range lever
    — the interquartile range (25th-75th percentile by default) of that
    stat across `pool`, optionally filtered to one gender. Not an LLM call:
    docs/CLAUDE.md is explicit that matching/reciprocity/cadence stay
    deterministic and only agent NARRATION (a later phase, not built yet)
    touches the API — this is that same principle applied to
    "recommendation". Returns None if the filtered pool is empty.

    Only meaningful for the body/age levers (RANGE_LEVERS); distance_km
    doesn't have a population "typical value" the same way, so it isn't
    supported here.

    2026-09-10: this is NO LONGER what the REACH slider prints as
    "recommended" — see recommend_range(), which anchors on the person
    rather than the population. Kept because a population range is still
    the right answer to a population question (what does the pool look
    like), and it is what admin and reporting want."""
    if lever not in RANGE_LEVERS:
        raise ValueError(f"suggest_range only supports {RANGE_LEVERS}, not {lever!r}")

    # 2026-09-10: this used to read u["stats"][lever] directly, which
    # assumed every person in the pool had answered every body stat.
    #
    # They have not since 2026-09-04, when height, weight and waist became
    # OPTIONAL ("REACH filters on what the user actually keyed in"). The
    # first person to skip one — which is what a self-registered user
    # does — put a KeyError in the middle of a generator that runs over
    # the WHOLE pool, so REACH returned a 500 to every OTHER user who had
    # that lever. Latent for as long as the pool was purely generated,
    # because generate_users fills in everything.
    #
    # A recommended range is computed from the people who answered. That
    # is the honest definition as well as the safe one.
    values = sorted(
        value for value in (
            u.get("stats", {}).get(lever)
            for u in pool if gender is None or u.get("gender") == gender
        )
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    )
    if not values:
        return None

    def percentile(p: float) -> float:
        if len(values) == 1:
            return values[0]
        rank = (p / 100) * (len(values) - 1)
        lo_idx, frac = int(rank), rank - int(rank)
        hi_idx = min(lo_idx + 1, len(values) - 1)
        return values[lo_idx] + (values[hi_idx] - values[lo_idx]) * frac

    return round(percentile(lo_percentile)), round(percentile(hi_percentile))


def whatif_deltas(user: dict[str, Any], pool: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """REACH's `whatif[]` array: for each adjustable lever, widen it alone
    and report how many MORE candidates become mutually open. Matches
    docs/agent-1-reach.pdf §3/§4 exactly — only ever widens, never touches
    fixed.dealbreakers, flags nationality/religion as sensitive."""
    candidates = _pool_excluding_self(user, pool)
    baseline = sum(1 for c in candidates if mutual_open(user, c))

    results = []
    off = ignored_set(user["preferences"])
    for lever in available_levers(user):
        if lever in off:
            # Widening a filter that is already set to any changes
            # nothing. Offering it would be a control that does not work.
            continue
        widened, from_value, to_value = _widened_user(user, lever)
        new_mutual = sum(1 for c in candidates if mutual_open(widened, c))
        entry = {
            "lever": lever,
            "from": from_value,
            "to": to_value,
            "delta_mutual_open": new_mutual - baseline,
        }
        if lever in _SENSITIVE_LEVERS:
            entry["sensitive"] = True
        results.append(entry)
    return results


_FILTER_LABELS = {
    "neighbourhoods": "Neighbourhoods", "marital_history": "Marital history",
    "age": "Age", "height_cm": "Height", "weight_kg": "Weight",
    "waist_in": "Waist", "distance_km": "Distance", "nationality": "Nationality",
    "religion": "Religion", "veg_only": "Diet", "education": "Education",
    # Two rows, two names. Both said "Kids" at first, which put two
    # identical labels next to each other saying opposite things.
    "wants_kids": "Wants kids", "no_kids_wanted": "Does not want kids",
    "non_smoker": "Smoking", "non_drinker": "Drinking",
    "no_existing_children": "Has no children", "has_existing_children": "Has children",
}

# What the filter says when it is ON. Paired with "Any" as the off state,
# this is the whole control: two words, and the person picks one.
#
# 2026-09-10, user's rule: "Same should be for smoking and drinking.
# Where in someone can not care and Say Any or choose a specific one."
_FILTER_ON_LABELS = {
    "veg_only": "Vegetarian",
    "wants_kids": "Only people who do",
    "no_kids_wanted": "Only people who don't",
    "non_smoker": "Non-smoker",
    "non_drinker": "Rarely or never",
    "no_existing_children": "Don’t have kids",
    "has_existing_children": "Have kids",
    "nationality": "As set",
    "religion": "As set",
    "education": "As set",
}

# The filters shown without asking. Everything else sits behind "More
# filters" — 2026-09-10, user's rule: "Maybe keep basic stats here. And
# provide option to add additional where needed."
BASIC_FILTERS = {"age", "distance_km", "no_existing_children", "has_existing_children", "veg_only", "education"}


def filter_states(user: dict[str, Any], pool: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every filter this person has, whether it is switched on, and what
    switching it off would actually do to their reach.

    This is the honest version of an "ignore" control. A toggle that only
    said "any" would leave someone guessing which of seven filters is the
    one costing them everybody; the count next to it says so outright.

    `delta_if_ignored` is measured the same way whatif_deltas() measures a
    widen — mutually open, both directions — so the number cannot flatter
    itself. Setting a filter to any only helps where the other person's
    filters already admit you.
    """
    candidates = _pool_excluding_self(user, pool)
    baseline = sum(1 for c in candidates if mutual_open(user, c))
    prefs = user["preferences"]
    off = ignored_set(prefs)

    names = [lever for lever in IGNORABLE_LEVERS if lever in prefs["adjustable"]]
    # 2026-09-10: every dealbreaker is listed whether or not this person
    # holds it. One they have not set is simply already on Any, and a row
    # that only appears once you hold the filter can never be the row you
    # use to start holding it.
    held = set(prefs.get("fixed", {}).get("dealbreakers", []))
    names += list(IGNORABLE_DEALBREAKERS)

    out = []
    for name in names:
        ignored = (name in off) or (name in IGNORABLE_DEALBREAKERS and name not in held)
        flipped = set_ignored(user, name, not ignored)
        after = sum(1 for c in candidates if mutual_open(flipped, c))
        out.append({
            "name": name,
            "label": _FILTER_LABELS.get(name, name),
            "on_label": _FILTER_ON_LABELS.get(name, "As set"),
            "kind": "lever" if name in IGNORABLE_LEVERS else "dealbreaker",
            "basic": name in BASIC_FILTERS,
            # A slider draws its own control; a choice is just Any or on.
            "control": "range" if name in RANGE_LEVERS or name == "distance_km" else "choice",
            "ignored": ignored,
            "value": prefs["adjustable"].get(name),
            # Positive means "switching this to any brings in this many
            # more people". For one already ignored it is the cost of
            # putting it back, and reads as a negative number.
            "delta_if_ignored": (after - baseline) if not ignored else (baseline - after),
            "sensitive": name in _SENSITIVE_LEVERS,
            # round3-fixes-spec.md §4.2: "wants_kids" and "no_kids_wanted"
            # are two answers to the same question (_OPPOSITES above) —
            # naming the pairing here lets a client merge them into one
            # three-way control (wants / doesn't want / any) instead of
            # inventing which filter names pair up.
            "opposite": _OPPOSITES.get(name),
        })
    return out


def build_reach_input(user: dict[str, Any], pool: list[dict[str, Any]], phase: str = "searching") -> dict[str, Any]:
    """Assemble the full REACH input payload (docs/agent-1-reach.pdf §3)."""
    return {
        "user_id": user["user_id"],
        "phase": phase,
        "preferences": user["preferences"],
        "reciprocity": reciprocity_counts(user, pool),
        "whatif": whatif_deltas(user, pool),
        "locked": locked_levers(user),
        "filters": filter_states(user, pool),
        "ignored": sorted(ignored_set(user["preferences"])),
    }
