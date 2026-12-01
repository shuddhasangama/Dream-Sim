"""Index the member, pair, and scoped-payment lookups.

Revision ID: 0016_query_indexes
Revises: 0015_push_devices

Written by Adithya (board task perf-index) as 0008; renumbered in the adithya-merge to follow
the released head 0015, so there is one head. Additive and idempotent (IF NOT EXISTS); the same
indexes are one-line CREATE INDEX statements in both schema files, so db.init_db creates them
after reconciling columns (tables -> columns -> indexes).
Create Date: 2026-12-01
"""
from alembic import op

revision = '0016_query_indexes'
down_revision = '0015_push_devices'
branch_labels = None
depends_on = None

INDEXES = (
    ('idx_couple_partner_a', 'Couple', 'partner_a_id'),
    ('idx_couple_partner_b', 'Couple', 'partner_b_id'),
    ('idx_match_candidate_week', 'Match', 'candidate_id, week'),
    ('idx_lockin_user_a', 'LockIn', 'user_a'),
    ('idx_lockin_user_b', 'LockIn', 'user_b'),
    ('idx_lockin_status', 'LockIn', 'status'),
    ('idx_dateplan_lockin', 'DatePlan', 'lockin_id'),
    ('idx_billing_entitlement_scope', 'BillingEntitlement', 'user_id, product, mode, scope_id'),
    ('idx_bgvrequest_user', 'BgvRequest', 'user_id'),
)


def upgrade() -> None:
    for name, table, columns in INDEXES:
        op.execute(f'CREATE INDEX IF NOT EXISTS {name} ON "{table}" ({columns})')


def downgrade() -> None:
    for name, _, _ in reversed(INDEXES):
        op.execute(f'DROP INDEX IF EXISTS {name}')
