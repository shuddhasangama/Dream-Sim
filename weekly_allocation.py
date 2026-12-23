"""Plan reciprocal introductions for the entire eligible pool, one reveal at a time."""
from collections import defaultdict
import hashlib
import unicodedata

import clock as timeline
import launch_cities
import matching
import meeting_area
import neighbourhood_catalog
import vision_plans


def _answers(value):
    values = value if isinstance(value, list) else [value]
    return {s.strip().casefold() for s in values if isinstance(s, str)
            and s.strip().casefold() not in ('', 'any', 'prefer not to say')}


def signals(member, skills):
    """Only declared interests. Never use identity, income, faith or payment data."""
    vision = matching._stances(member)
    pillars = set(vision).intersection(vision_plans.OPTIONS)
    intimacy = vision.get('Intimacy', set()).intersection(vision_plans.OPTIONS['Intimacy'])
    indifferent = set(skills.get('partner_any') or ())
    activities = {
        ' '.join(unicodedata.normalize('NFKC', name).casefold().split()): bucket
        for name, bucket in (skills.get('activities') or {}).items()
        if bucket in ('good', 'improve', 'maybe') and name not in indifferent
    }
    stats = tuple(_answers(member['stats'].get(field))
                  for field in ('languages', 'diet', 'cuisine', 'smoking', 'drinking'))
    return pillars, intimacy, activities, stats


def compatibility(a, b):
    """Up to 40 Vision, 40 Chemistry and 20 lifestyle points. Missing answers add zero."""
    pillars, intimacy, activities, stats = a
    other_pillars, other_intimacy, other_activities, other_stats = b
    vision = 8 * len(pillars & other_pillars) + 4 * len(intimacy & other_intimacy)
    chemistry = sum(5 if 'maybe' in (activities[k], other_activities[k]) else 10
                    for k in activities.keys() & other_activities.keys())
    lifestyle = 4 * sum(bool(x & y) for x, y in zip(stats, other_stats))
    return vision + min(40, chemistry) + lifestyle


def _order(uid, week):
    # Only breaks exact ties. Independent of query order and the member opening Week.
    return hashlib.sha256(f'{week}:{uid}'.encode()).digest()


def best_pairs(edges, introduced, history, week):
    """Maximum coverage, then total compatibility, then lower recent exposure.

    The signup model has two gender pools. Missing edges are zero-weight filler
    and are discarded. An augmenting path preserves everyone already covered,
    so we can maximize pair count among solutions with equal first coverage.
    """
    if not edges:
        return []
    import numpy as np
    from scipy.optimize import linear_sum_assignment

    def indices(values):
        return {uid: i for i, uid in enumerate(sorted(set(values), key=lambda u: _order(u, week)))}

    left = indices(a for a, b in edges)
    right = indices(b for a, b in edges)
    size = min(len(left), len(right))
    most = max((history.get(u, 0) for u in (*left, *right)), default=0)
    # Each unit outweighs the maximum total of all lower priorities.
    quality_unit = 2 * most * size + 1
    pair_unit = (max(edges.values()) * size + 1) * quality_unit
    first_unit = (size + 1) * pair_unit
    weights = np.zeros((len(left), len(right)), dtype=np.int64)
    for (a, b), score in edges.items():
        first = int(a not in introduced) + int(b not in introduced)
        equity = 2 * most - history.get(a, 0) - history.get(b, 0)
        weights[left[a], right[b]] = first * first_unit + pair_unit + score * quality_unit + equity
    rows, cols = linear_sum_assignment(weights, maximize=True)
    a_ids, b_ids = list(left), list(right)
    return [(a_ids[i], b_ids[j]) for i, j in zip(rows, cols) if weights[i, j]]


def allocate(people, skills, excluded, history, cards, now):
    """Only fill still-open slots. A late arrival cannot displace an existing card."""
    if now.day_index >= 2 or timeline.phase(now) == 'before_week_start':
        return []
    occupied = defaultdict(set)
    introduced = set()
    for row in cards:
        members = (row['user_id'], row['candidate_id'])
        occupied[row['slot']].update(members)
        introduced.update(members)
    # Rechecking a week may add new members, never reshuffle an existing batch.
    if not people.keys() - introduced:
        return []
    groups = defaultdict(lambda: {'female': [], 'male': []})
    profiles = {}
    features = {}
    areas = {}
    for uid, member in people.items():
        city = launch_cities.code(member['city'])
        if not city or member['gender'] not in ('female', 'male'):
            continue
        selected = meeting_area.saved(member)
        bookable = neighbourhood_catalog.date_ids(city)
        areas[uid] = bookable if selected is None else bookable.intersection(selected)
        if areas[uid]:
            groups[city][member['gender']].append(uid)
            # A legacy Bengaluru record and a Bangalore record share a market.
            # The distance filter expects canonical city names.
            profiles[uid] = {**member, 'city': launch_cities.display(city)}
            features[uid] = signals(member, skills[uid])

    pairs = []
    for group in groups.values():
        edges = {}
        new_men = [b for b in group['male'] if b not in introduced]
        for a in group['female']:
            for b in (new_men if a in introduced else group['male']):
                if b in excluded[a] or areas[a].isdisjoint(areas[b]):
                    continue
                if matching.eligible_candidates(profiles[a], [profiles[b]], set(), set()):
                    edges[a, b] = compatibility(features[a], features[b])
        for slot, closing in timeline.MATCH_CLOSE_BY_SLOT.items():
            if now >= timeline.checkpoint(now.week, closing):
                continue
            free = {pair: score for pair, score in edges.items() if occupied[slot].isdisjoint(pair)}
            for a, b in best_pairs(free, introduced, history, now.week):
                pairs.append((slot, a, b))
                introduced.update((a, b))
                del edges[a, b]
    return pairs
