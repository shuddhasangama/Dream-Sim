"""Gridlines GL10046. Scores and match labels are evidence, never identity decisions."""
import math
import re
from .validation import text

CODE = 'GL10046'
PATH = '/profile-api/utility/string-compare'
OUTCOMES = {'1034': 'matched', '1035': 'not_matched', '1036': 'partial_match',
            '1037': 'scores_only'}


def payload(values):
    if not isinstance(values, dict) or set(values) - {'string_1', 'string_2', 'thresholds'}:
        raise ValueError('Expected two strings and optional thresholds.')
    body = {k: text(values.get(k), 'Name') for k in ('string_1', 'string_2')}
    if 'thresholds' in values:
        limits = values['thresholds']
        if not isinstance(limits, dict) or set(limits) != {'match', 'partial_match'}:
            raise ValueError('Specify both match and partial_match thresholds.')
        hi, lo = score(limits['match']), score(limits['partial_match'])
        if lo >= hi:
            raise ValueError('Partial match threshold must be below match threshold.')
        body['thresholds'] = {'match': format(hi, 'g'), 'partial_match': format(lo, 'g')}
    return body


def score(value):
    if type(value) not in (int, float, str) or not re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]+)?', str(value)):
        raise ValueError('Expected a score from 0 to 100.')
    number = float(value)
    if not math.isfinite(number) or not 0 <= number <= 100:
        raise ValueError('Score outside 0 to 100.')
    return number


def summarize(code, data):
    if code not in OUTCOMES:
        return {'outcome': 'unrecognized_provider_code'}
    comparison = data.get('string_compare_data')
    if not isinstance(comparison, dict):
        raise ValueError('Missing comparison.')
    scores = {k: score(v) for k, v in comparison.items()
              if k == 'max_score' or re.fullmatch(r'match_score_[0-9]+', k)}
    if not scores:
        raise ValueError('No scores supplied.')
    # 1037 can include an explicit verdict. Only interpret known provider labels.
    reported = {'STRINGS MATCHED': 'matched', 'STRINGS NOT MATCHED': 'not_matched',
                'STRINGS PARTIALLY MATCHED': 'partial_match'}.get(str(comparison.get('match_status')))
    outcome = OUTCOMES[code]
    if reported:
        if code != '1037' and outcome != reported:
            raise ValueError('Inconsistent match labels.')
        outcome = reported
    if 'is_match' in comparison:
        flag = comparison['is_match']
        if type(flag) is not bool or (outcome in ('matched', 'not_matched') and flag != (outcome == 'matched')):
            raise ValueError('Inconsistent match flags.')
    return {'outcome': 'comparison_received', 'match_status': outcome, 'scores': scores}
