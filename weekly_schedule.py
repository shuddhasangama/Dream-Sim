"""Gunicorn web-worker hook. Use the member API's clock, market settings and catalogue."""
import logging
import os
import threading
import time

log = logging.getLogger(__name__)


def tick():
    import async_rehearsal
    import clock
    import discovery
    import manual_clock
    if discovery.enabled() or async_rehearsal.enabled():
        return
    # Local file clocks and accelerated, per-member demos advance via Week only.
    if clock.simulated() and not manual_clock.enabled():
        return
    from app import app, get_clock, get_db
    import week_service
    with app.app_context():
        now = get_clock()
        if clock.phase(now) in ('match_1_open', 'match_2_open', 'match_3_open'):
            week_service.scheduled_round(get_db(), now)


def _run(worker):
    while worker.alive:
        try:
            tick()
        except Exception as exc:
            log.error('Weekly matching tick failed (%s), retrying next minute', type(exc).__name__)
        if worker.alive:
            time.sleep(60)


def post_worker_init(worker):
    # Start after fork. The database serializes workers and remembers completed rounds.
    if os.environ.get('DATABASE_URL'):
        threading.Thread(target=_run, args=(worker,), daemon=True, name='weekly-matches').start()
        worker.log.info('Weekly matching scheduler started')
