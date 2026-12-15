"""Owner status checks. Browser IDs are local references, never gateway inputs."""
import os
from datetime import datetime

import auth_sessions
import bgv_app
import billing_catalog
import billing_service
import db
import launch_controls
import provider_jobs
from api_contract import ApiError
from admin_dashboard import security

PROVIDERS = ('signzy', 'razorpay', 'payu')
NOTHING_PENDING = 'No eligible pending transaction'


def paused(provider):
    if provider == 'signzy':
        return not launch_controls.bgv_app_configured()
    return not launch_controls.payments_enabled() or billing_catalog.mode() == 'disabled'


def epoch(value):
    return int(datetime.fromisoformat(value).timestamp()) if value else None


def linked(row):
    """Confirm the sealed lookup belongs to the successful search before allowing a poll."""
    from signzy.client import OPERATIONS
    try:
        data = bgv_app.Protection().open(row['protected_input'])
        operation = row['operation']
        return (data.get('source_request_id') == row['parent_request_id']
                and bgv_app.provider_operation(row, data) == operation
                and bool(OPERATIONS[operation].payload(data['inputs'])))
    except Exception:  # unreadable seal or malformed identifier
        return False


def rows(conn, provider, ref=None):
    # Limit the dashboard, but also allow an owner to retrieve a specific older reference.
    if provider == 'signzy':
        sql = """
            SELECT r.id,r.user_id,r.operation,r.state,r.parent_request_id,r.protected_input,
                   r.poll_count,r.updated_at,s.created_at,
                   (SELECT MAX(a.created_at) FROM "BgvAttempt" a WHERE a.request_id=r.id) AS checked
              FROM "BgvRequest" r JOIN "BgvRequest" s ON s.id=r.parent_request_id
               AND s.user_id=r.user_id AND s.environment=r.environment
             WHERE r.environment=? AND s.state='result_available'
               AND ((s.operation='individual_search' AND r.operation='individual_result')
                 OR (s.operation='fir_search' AND r.operation='fir_result'))
        """
        args = [os.getenv('SIGNZY_ENV', 'preproduction')]
        order = "CASE WHEN r.state IN ('pending','queued','processing') THEN 0 ELSE 1 END"
    else:
        sql = """
            SELECT r.id,r.user_id,r.provider_id,r.refund_id,r.payment_id,r.mode,r.provider,
                   r.product,r.refund_status,r.payment_status,r.status,r.created_at,
                   (SELECT COUNT(*) FROM "BillingRefund" b WHERE b.purchase_id=r.id AND b.status IN ('requested','pending')) AS open_refunds
              FROM "BillingPurchase" r WHERE r.mode=? AND r.provider=?
               AND r.provider_id IS NOT NULL AND r.provider_id<>''
        """
        args = [billing_catalog.mode(), provider]
        order = "CASE WHEN r.refund_status IN ('requested','pending') OR r.status='checkout_ready' THEN 0 ELSE 1 END"
    if ref:
        sql += ' AND r.id=?'
        args.append(ref)
    sql += ' ORDER BY ' + order + ', r.created_at DESC, r.id LIMIT 20'
    records = [dict(r) for r in auth_sessions.sql(conn, sql, tuple(args)).fetchall()]
    if provider != 'signzy' and records:
        marks = ','.join('?' for _ in records)
        jobs = auth_sessions.sql(conn, f"""
            SELECT ref,user_id,MAX(CASE WHEN state IN ('queued','running') THEN 1 ELSE 0 END) AS busy,
                   MAX(CASE WHEN state IN ('succeeded','dead') THEN updated_at END) AS checked
            FROM "ProviderJob" WHERE kind=? AND ref IN ({marks}) GROUP BY ref,user_id
        """, (billing_service.RECONCILE_JOB, *(r['id'] for r in records))).fetchall()
        by_purchase = {(job['ref'], job['user_id']): dict(job) for job in jobs}
        for row in records:
            row['job'] = by_purchase.get((row['id'], row['user_id']), {})
    return records


def describe(conn, provider, row):
    reason = ''
    if provider == 'signzy':
        state = row['state']
        label = bgv_app.RESULT_LABELS[row['operation']]
        started, checked = epoch(row['created_at']), epoch(row['checked'])
        if state != 'pending':
            reason = 'Check in progress' if state in ('queued', 'processing') else 'No pending lookup'
        elif not linked(row):
            reason = 'Result reference unavailable'
        elif row['poll_count'] >= 5:
            reason = 'Check limit reached. Review the member record.'
        elif bgv_app._age(row['updated_at']) < 60:
            reason = 'Waiting for the 60-second interval'
    else:
        label = row['product']
        started = row['created_at']
        state = ('refund ' + row['refund_status'] if row['refund_status'] != 'none'
                 else 'refund pending' if row['open_refunds']
                 else row['status'] + ' / ' + row['payment_status'])
        checked = row['job'].get('checked')
        if not billing_service.refreshable(row):
            reason = NOTHING_PENDING
        elif row['job'].get('busy'):
            reason = 'Check in progress'
        elif checked and provider_jobs.now() - checked < billing_service.RECONCILE_WINDOW:
            reason = 'Waiting for the 30-second interval'
    return dict(transaction_id=row['id'], label=label, status=state, initiated_at=started,
                last_checked_at=checked, enabled=not reason, reason=reason)


def report(conn, provider):
    if paused(provider):
        return dict(transactions=[], message='Checks paused in this environment.')
    items = [describe(conn, provider, row) for row in rows(conn, provider)]
    return dict(transactions=items, message='' if items else 'Waiting for a transaction reference.')


def queue(conn, provider, ref, admin_id):
    with auth_sessions.transaction(conn):
        if paused(provider):
            raise ApiError('checks_paused', 'Checks are paused.', 409)
        records = rows(conn, provider, ref)
        if not records:
            raise ApiError('not_found', 'Transaction unavailable.', 404)
        uid = records[0]['user_id']
        db.lock_user_rows(conn, uid)
        records = rows(conn, provider, ref)
        if not records or records[0]['user_id'] != uid:
            raise ApiError('not_found', 'Transaction unavailable.', 404)
        row = records[0]
        item = describe(conn, provider, row)
        if not item['enabled']:
            raise ApiError('check_unavailable', item['reason'], 409)
        if provider == 'signzy':
            bgv_app.queue_pending_result(conn, row)
        else:
            window = provider_jobs.now() // billing_service.RECONCILE_WINDOW
            provider_jobs.enqueue(conn, billing_service.RECONCILE_JOB, uid, ref,
                                  billing_service.ADMIN_REFRESH + ref + ':' + str(window))
        security.audit(conn, admin_id, 'transaction_refresh_' + provider, 'providers')
    return dict(status='queued', transaction_id=ref)
