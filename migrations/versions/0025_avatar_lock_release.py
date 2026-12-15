"""Support can release a member's 30-day avatar wait (Admin -> member page). Additive only.

One row releases one run: consent_at is the AvatarJob.consent_at whose 30 days are lifted.
"""
from alembic import op

revision = '0025_avatar_lock_release'
down_revision = '0024_payments_admin_bgv_switch'
branch_labels = None
depends_on = None


def upgrade():
    op.execute('''CREATE TABLE IF NOT EXISTS "AvatarLockRelease" (
        id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES "User"(id), consent_at TEXT NOT NULL,
        reason TEXT NOT NULL, admin_id TEXT NOT NULL, created_at BIGINT NOT NULL, UNIQUE (user_id, consent_at))''')


def downgrade():
    # Who released what, and why, must survive a feature rollback.
    pass
