"""Gridlines GL10038. Never include names, phone, email or individual accounts in summaries."""
import re
from .validation import text

CODE = 'GL10038'
PATH = '/profile-api/mobile/digital-footprint'


def payload(values):
    if not isinstance(values, dict) or set(values) - {'mobile_number', 'email', 'name'}:
        raise ValueError('Expected mobile_number and optional email or name.')
    phone = text(values.get('mobile_number'), 'Mobile number')
    if not re.fullmatch(r'(?:\+91)?[6-9][0-9]{9}', phone):
        raise ValueError('Use a 10-digit Indian mobile number, optionally prefixed by +91.')
    body = {'phone': phone[-10:]}
    for key in ('email', 'name'):
        if key in values and values[key] not in ('', None):
            body[key] = text(values[key], key)
    if 'email' in body and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', body['email']):
        raise ValueError('Invalid email address.')
    return body


def summarize(code, data):
    if code != '1030':
        return {'outcome': 'unrecognized_provider_code'}
    sections = data.get('digital_profile_data')
    if not isinstance(sections, list):
        raise ValueError('Expected digital_profile_data array.')
    if not sections:
        return {'outcome': 'empty_profile', 'section_count': 0}
    kinds = set()
    for section in sections:
        if not isinstance(section, dict) or not isinstance(section.get('data_type'), str):
            raise ValueError('Invalid profile section.')
        kind = section['data_type']
        if kind in ('phone_data', 'email_data', 'intelligence_data', 'status_code', 'status'):
            kinds.add(kind)
    if not any(isinstance(item.get(k), (dict, list)) and item[k]
               for item in sections for k in ('primary_data', 'intelligence_data', 'scores')):
        raise ValueError('No usable profile data.')
    result = {'outcome': 'footprint_received', 'section_count': len(sections),
              'sections': sorted(kinds)}
    # Keep the provider count separate from the observed per-platform outcomes.
    # An error or a missing flag cannot be interpreted as absence.
    for section in sections:
        if section['data_type'] != 'phone_data':
            continue
        primary = section.get('primary_data')
        if not isinstance(primary, dict):
            raise ValueError('Expected phone primary_data.')
        reported = primary.get('social_profile_count')
        if type(reported) is int and reported >= 0:
            result['social_profile_count'] = reported
        accounts = primary.get('account_details')
        if isinstance(accounts, list):
            counts = {'found': 0, 'not_found': 0, 'errors': 0, 'unknown': 0}
            for row in accounts:
                if not isinstance(row, dict):
                    counts['unknown'] += 1
                elif row.get('error'):
                    counts['errors'] += 1
                elif row.get('user_exist') is True:
                    counts['found'] += 1
                elif row.get('user_exist') is False:
                    counts['not_found'] += 1
                else:
                    counts['unknown'] += 1
            result['phone_platform_checks'] = counts
        break
    return result
