"""Bengaluru Text Search coverage sample. Dry run unless explicitly sent in staging."""
import argparse
from contextlib import closing
from datetime import datetime, timedelta
import os
import time

import db
import places_search as places
import prod_guard
from suggest_restaurants import charge, daily_limit

AREAS = ('Indiranagar', 'Koramangala', 'Jayanagar', 'HSR Layout', 'Whitefield')
FOODS = ('vegetarian South Indian', 'Italian', 'Thai', 'North Indian')
QUERIES = [f'{food} restaurants in {area}, Bengaluru, India, INR under 800 per person'
           for food in FOODS for area in AREAS]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--send', action='store_true')
    parser.add_argument('--start', type=int, default=1, help='First sample number (1 to 20)')
    parser.add_argument('--count', type=int, default=1, help='Number of queries (default 1)')
    args = parser.parse_args(argv)
    if not (1 <= args.start <= 20 and 1 <= args.count <= 21 - args.start):
        parser.error('Choose a range within 1 to 20.')
    selected = QUERIES[args.start - 1:args.start - 1 + args.count]
    level = places.tier()
    print('Text Search tier:', level or 'unset', '| Daily request limit:', daily_limit())
    if not args.send:
        print('Offline preview only. No database or API requests.')
        for i, q in enumerate(selected, args.start):
            print(i, q)
        return
    if os.getenv('RAILWAY_ENVIRONMENT_NAME') != 'staging' or prod_guard.production():
        parser.error('Run only in the staging Railway environment.')
    if not level or not os.getenv('GOOGLE_PLACES_API_KEY', '').strip() or not daily_limit():
        parser.error('Set a tier, the server credential and a positive daily limit first.')
    if not os.getenv('DATABASE_URL', '').startswith(('postgres://', 'postgresql://')):
        parser.error('Use the dedicated staging PostgreSQL database.')
    from manual_restaurants import TZ
    now = datetime.now(TZ)
    dinner = (now + timedelta(days=(5 - now.weekday()) % 7 or 7)).replace(hour=19, minute=30)
    total = hours = prices = found = attempts = 0
    with closing(db.get_connection()) as conn:
        def reserve():
            nonlocal attempts
            charge(conn)
            attempts += 1

        for i, query in enumerate(selected, args.start):
            try:
                rows = places.search_text(query, level, reserve, time.monotonic() + 11, size=5)
            except places.Unavailable as error:
                raise SystemExit(f'Stopped at sample {i}: {error}. Attempts in this run: {attempts}.') from None
            cards = places.shortlist(rows, level, dinner, [0])
            found += bool(cards)
            total += len(rows)
            hours += sum(bool((r.get('regularOpeningHours') or {}).get('periods')) for r in rows)
            prices += sum(places.price_match(r.get('priceRange'), [0]) is not None for r in rows)
            print(f'Sample {i}: {len(rows)} returned, {len(cards)} shortlisted')
    print(f'{attempts} attempts. {found}/{len(selected)} queries had options. {total} returned places.')
    if level == 'enterprise':
        print(f'Regular hours present: {hours}/{total}. Usable INR price: {prices}/{total}.')
    else:
        print('Pro does not request hours, price ranges or review counts.')


if __name__ == '__main__':
    main()
