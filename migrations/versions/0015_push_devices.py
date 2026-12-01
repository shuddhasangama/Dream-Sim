"""Push notifications (push batch): PushDevice holds each member's phone for Firebase Cloud
Messaging. The id is an HMAC of the token; the token itself is stored encrypted (Fernet) in
protected_token and is never logged or returned. Additive only: no existing table changes.

Revision ID: 0015_push_devices
Revises: 0014_payments_verify
Create Date: 2026-12-01
"""
from alembic import op

revision = '0015_push_devices'
down_revision = '0014_payments_verify'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('''CREATE TABLE IF NOT EXISTS "PushDevice" (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL REFERENCES "User"(id),
        protected_token TEXT NOT NULL,
        platform TEXT NOT NULL,
        created_at BIGINT NOT NULL,
        last_seen_at BIGINT NOT NULL
    )''')
    op.execute('CREATE INDEX IF NOT EXISTS idx_push_device_user ON "PushDevice" (user_id)')


def downgrade() -> None:
    raise NotImplementedError('Forward-only: write a new migration instead.')
