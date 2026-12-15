"""PayU + admin payment control, the BGV 'skipped' status, sign-up duplicates and avatar rules.

Additive only: new tables, new columns, and User.bgv_status additionally accepts 'skipped'.
"""
from alembic import op

revision = '0024_payments_admin_bgv_switch'
down_revision = '0023_restaurant_suggestions'
branch_labels = None
depends_on = None

STATUSES = "('declared', 'pending', 'verified', 'partially_verified', 'unverifiable', 'skipped')"

# Every CHECK on User that lists the bgv_status values without 'skipped' is replaced (whatever its name).
WIDEN = """
DO $do$
DECLARE item record;
BEGIN
  FOR item IN SELECT conname FROM pg_constraint
      WHERE conrelid = to_regclass('"User"') AND contype = 'c'
        AND pg_get_constraintdef(oid) LIKE '%bgv_status%' AND pg_get_constraintdef(oid) LIKE '%''unverifiable''%'
        AND pg_get_constraintdef(oid) NOT LIKE '%''skipped''%'
  LOOP
    EXECUTE format('ALTER TABLE "User" DROP CONSTRAINT %I', item.conname);
    EXECUTE format('ALTER TABLE "User" ADD CONSTRAINT %I CHECK (bgv_status IN STATUSES)', item.conname);
  END LOOP;
END
$do$
""".replace('STATUSES', STATUSES.replace("'", "''"))      # the list sits inside a quoted string there

DDL = (
    '''CREATE TABLE IF NOT EXISTS "GatewayCredential" (
        id TEXT PRIMARY KEY, gateway TEXT NOT NULL, environment TEXT NOT NULL, field TEXT NOT NULL,
        protected_value TEXT NOT NULL, updated_by TEXT NOT NULL, updated_at BIGINT NOT NULL)''',
    '''CREATE TABLE IF NOT EXISTS "BillingRefund" (
        id TEXT PRIMARY KEY, purchase_id TEXT NOT NULL REFERENCES "BillingPurchase"(id), provider TEXT NOT NULL,
        token TEXT NOT NULL UNIQUE, amount INTEGER NOT NULL CHECK (amount > 0), status TEXT NOT NULL,
        provider_refund_id TEXT, reason TEXT, actor TEXT, created_at BIGINT NOT NULL, updated_at BIGINT NOT NULL)''',
    'CREATE INDEX IF NOT EXISTS idx_billing_refund_purchase ON "BillingRefund" (purchase_id, created_at)',
    '''CREATE TABLE IF NOT EXISTS "PaymentWebhookLog" (
        id TEXT PRIMARY KEY, provider TEXT NOT NULL, kind TEXT NOT NULL, outcome TEXT NOT NULL,
        http_status INTEGER NOT NULL, purchase_id TEXT, received_at BIGINT NOT NULL)''',
    'CREATE INDEX IF NOT EXISTS idx_payment_webhook_log ON "PaymentWebhookLog" (received_at)',
    '''CREATE TABLE IF NOT EXISTS "PaymentLink" (
        id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES "User"(id), product TEXT NOT NULL, reference_id TEXT,
        purchase_id TEXT, created_by TEXT NOT NULL, created_at BIGINT NOT NULL, expires_at BIGINT NOT NULL, revoked_at BIGINT)''',
    'CREATE INDEX IF NOT EXISTS idx_payment_link_user ON "PaymentLink" (user_id, created_at)',
    '''CREATE TABLE IF NOT EXISTS "IdentityFingerprint" (
        id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES "User"(id), kind TEXT NOT NULL, created_at BIGINT NOT NULL)''',
    'CREATE INDEX IF NOT EXISTS idx_identity_fingerprint_user ON "IdentityFingerprint" (user_id)',
    'ALTER TABLE "AuthChallenge" ADD COLUMN IF NOT EXISTS signup INTEGER NOT NULL DEFAULT 0',
    'ALTER TABLE "AvatarJob" ADD COLUMN IF NOT EXISTS regenerations INTEGER NOT NULL DEFAULT 0',
    'ALTER TABLE "AvatarJob" ADD COLUMN IF NOT EXISTS last_run_at TEXT',
    'ALTER TABLE "AvatarJob" ADD COLUMN IF NOT EXISTS protected_previous TEXT',
)


def upgrade():
    for statement in (*DDL, WIDEN):
        op.execute(statement)


def downgrade():
    # Refund records, gateway keys and 'skipped' members must survive a feature rollback.
    pass
