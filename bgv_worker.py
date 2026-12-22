"""Run alongside the API using the same database and encryption key."""
import launch_controls
import argparse
import time
import db
from api_contract import ApiError
import bgv_app
import bgv_bundle
import platform_settings
import avatar_service
import face_image_lease
import agreement_face_match  # registers the single-attempt date photo comparison
import face_match_service
import liveness_secure_service
import provider_jobs
import digilocker_signup  # noqa: F401 — registers the digilocker_create job kind
import guru_navigator  # noqa: F401 — registers the guru_reply job kind (DHASHU_ASYNC_GURU)
import account_deletion  # noqa: F401 — registers the account_purge job kind (feat-purge)
import billing_service  # noqa: F401 — registers the billing_reconcile job kind (sec-pay, DHASHU_ASYNC_BILLING)
import push_service  # noqa: F401 — registers the push_send job kind (push batch)

def avatar_step():
    """Own connection: a slow image call must not block legal/identity checks."""
    conn=db.acquire()
    try:
        platform_settings.refresh(conn)
        return avatar_service.work_one(conn)
    finally:db.release(conn)


def _signzy_recheck(conn):
    # speed-verify add-on 5: an authentication pause re-checks itself on its back-off.
    # Outside any transaction; a failure here never stops the worker (code-only log).
    try:
        import signzy_guard
        signzy_guard.recheck_due(conn,bgv_app.config())
    except Exception as error:
        import logging
        logging.error('Signzy re-check failed: %s',type(error).__name__)


def _exit_deadlines(conn):
    # feat-exit: an exit whose 72-hour partner window has passed completes even if nobody opens the app.
    try:
        from datetime import date
        import relationship_service
        relationship_service.sweep_exit_deadlines(conn,'worker',date.today().isoformat())
    except Exception as error:
        import logging
        logging.error('Exit deadline sweep failed: %s',type(error).__name__)


def _guru_reminders(conn):
    # push batch: "Guru renews in 2 days", once per paid month (no-op while push is off).
    try:
        push_service.guru_renewal_reminders(conn)
    except Exception as error:
        import logging
        logging.error('Guru renewal reminders failed: %s',type(error).__name__)


def checks_ready():
    """On in Admin but not configured on this service: log it and keep every other job running."""
    if not launch_controls.bgv_enabled():return False
    if platform_settings.stored(platform_settings.BGV_KEY)==launch_controls.ON:
        try:bgv_app.config()
        except ApiError as error:
            import logging
            logging.error('Checks are on in Admin but not configured here: %s',error.code)
            return False
    return True


def bgv_step(once=False):
    conn=db.acquire()
    try:
        platform_settings.refresh(conn)
        face_image_lease.purge(conn)
        checks=checks_ready()
        if checks or not launch_controls.bgv_enabled():bgv_bundle.schedule(conn)   # paused: only removes expired photos
        processed=liveness_secure_service.work_one(conn)
        processed=face_match_service.work_one(conn) or processed
        if once:processed=avatar_service.work_one(conn) or processed
        if checks:
            processed=provider_jobs.work_one(conn) or processed
            _signzy_recheck(conn)
        else:
            # Leave identity jobs queued. Continue account deletion, push and billing reconciliation.
            kinds=set(provider_jobs.HANDLERS)-{'digilocker_create', agreement_face_match.KIND}
            if kinds:processed=provider_jobs.work_one(conn,kinds=kinds) or processed
        _exit_deadlines(conn)
        # Only production guarantees a shared wall clock. On simulations the
        # web service owns dating time and may be held at a manual checkpoint.
        import prod_guard
        if prod_guard.production():
            try:
                import clock, dating_deadlines
                dating_deadlines.expire(conn, clock.real_time_clock())
            except Exception as error:
                import logging
                logging.error('Agreement deadline sweep failed: %s', type(error).__name__)
        _guru_reminders(conn)
        return (checks and bgv_app.work_one(conn)) or processed
    finally:db.release(conn)


def avatar_loop(stop):
    import logging
    while not stop.is_set():
        try:processed=avatar_step()
        except Exception as error:
            logging.error('Avatar worker iteration failed: %s',type(error).__name__)
            processed=False
        if not processed:stop.wait(5)


def run(once=False):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    if launch_controls.environment_mode()==launch_controls.ON:
        # Refuse to start without a usable configuration, unless the owner has since paused or switched checks off in Admin.
        conn=db.acquire()
        try:platform_settings.refresh(conn)
        finally:db.release(conn)
        if launch_controls.bgv_enabled():bgv_app.config()
    if once:
        print('Processed one request.' if bgv_step(once=True) else 'No queued requests.')
        return
    stop=Event()
    install_shutdown(stop)
    with ThreadPoolExecutor(max_workers=1,thread_name_prefix='avatar') as pool:
        pool.submit(avatar_loop,stop)
        try:
            loop(stop)
        finally:stop.set()


def loop(stop, step=None, idle=5):
    """Main worker loop. Exits between iterations once `stop` is set, so a deploy's
    SIGTERM never interrupts a claimed job midway (c-resilience graceful shutdown)."""
    step=step or bgv_step
    next_check=0.0
    while not stop.is_set():
        if time.monotonic()>=next_check:   # mon-alerts: stuck verification work, every 5 minutes
            next_check=time.monotonic()+300
            check_stuck()
        try:
            processed=step()
        except Exception as error:
            import logging
            logging.error('BGV worker iteration failed: %s',type(error).__name__)
            processed=False
        if not processed:stop.wait(idle)


def _payment_sweep(conn):
    # Unfinished PayU payments and open refunds are looked up with their gateway (reads only).
    try:
        import payu_webhook
        platform_settings.refresh(conn)
        billing_service.sweep(conn)
        payu_webhook.prune(conn)
    except Exception as error:
        import logging
        logging.error('Payment sweep failed: %s',type(error).__name__)


def check_stuck():
    import alerts
    conn=None
    try:
        conn=db.acquire()
        alerts.check_stuck_jobs(conn)
        account_deletion.apply_retention(conn)   # feat-purge: security records past retention
        _payment_sweep(conn)
        if launch_controls.bgv_enabled():
            import identity_guard
            identity_guard.backfill(conn)
    except Exception as error:
        import logging
        logging.error('Stuck-job check failed: %s',type(error).__name__)
    finally:
        db.release(conn)


def install_shutdown(stop):
    """SIGTERM/SIGINT ask the loop to finish its current iteration and exit."""
    import signal
    def handle(signum, frame):
        print('Worker stopping after the current iteration.', flush=True)
        stop.set()
    for name in ('SIGTERM','SIGINT'):
        if hasattr(signal,name):
            signal.signal(getattr(signal,name),handle)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--once',action='store_true')
    run(once=parser.parse_args().once)
