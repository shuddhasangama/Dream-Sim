"""Payments + verification (payments-verify): BillingPurchase gains the app checkout
fields (idempotency key, last outcome, subscription status, refund reason/actor),
LivenessSession gains the face-retry counters, and VerificationReset records the owner's
"Reset this step" actions. feat-exit: Exit gains partner_deadline (72-hour input window)
and the private reason_a / reason_b. security: AuthSession gains device_hash (sessions
bound to the phone that started them).

Revision ID: 0014_payments_verify
Revises: 0013_signzy_recheck
Create Date: 2026-11-30
"""
from alembic import op

revision = '0014_payments_verify'
down_revision = '0013_signzy_recheck'
branch_labels = None
depends_on = None


def upgrade() -> None:
    for column in ('idempotency_key TEXT', 'last_outcome TEXT', 'last_error_code TEXT', 'subscription_status TEXT',
                   'refund_reason TEXT', 'refund_actor TEXT'):
        op.execute('ALTER TABLE "BillingPurchase" ADD COLUMN IF NOT EXISTS ' + column)
    op.execute('CREATE INDEX IF NOT EXISTS idx_billing_idempotency ON "BillingPurchase" (user_id, idempotency_key)')
    op.execute('ALTER TABLE "LivenessSession" ADD COLUMN IF NOT EXISTS retry_count INTEGER NOT NULL DEFAULT 0')
    op.execute('ALTER TABLE "LivenessSession" ADD COLUMN IF NOT EXISTS retry_window_start TEXT')
    op.execute('ALTER TABLE "LivenessSession" ADD COLUMN IF NOT EXISTS protected_history TEXT')
    op.execute('''CREATE TABLE IF NOT EXISTS "VerificationReset" (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL REFERENCES "User"(id),
        step TEXT NOT NULL,
        provider TEXT NOT NULL,
        previous_state TEXT NOT NULL,
        reason TEXT NOT NULL,
        actor TEXT NOT NULL,
        created_at BIGINT NOT NULL
    )''')
    op.execute('CREATE INDEX IF NOT EXISTS idx_verification_reset_user ON "VerificationReset" (user_id)')
    for column in ('partner_deadline TEXT', 'reason_a TEXT', 'reason_b TEXT'):
        op.execute('ALTER TABLE "Exit" ADD COLUMN IF NOT EXISTS ' + column)
    op.execute('ALTER TABLE "AuthSession" ADD COLUMN IF NOT EXISTS device_hash TEXT')


def downgrade() -> None:
    raise NotImplementedError('Forward-only: write a new migration instead.')
