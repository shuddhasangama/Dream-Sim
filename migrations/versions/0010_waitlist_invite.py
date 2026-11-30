"""Waitlist invite codes (prd-waitlist): WaitlistInvite.

Revision ID: 0010_waitlist_invite
Revises: 0009_account_reviewer
Create Date: 2026-11-30
"""
from alembic import op

revision = '0010_waitlist_invite'
down_revision = '0009_account_reviewer'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('''CREATE TABLE IF NOT EXISTS "WaitlistInvite" (
 id TEXT PRIMARY KEY, code_hash TEXT NOT NULL UNIQUE,
 entry_id TEXT NOT NULL REFERENCES "WaitlistEntry"(id), market_id TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','sent','used','revoked')),
 created_by TEXT NOT NULL, created_at BIGINT NOT NULL, expires_at BIGINT NOT NULL,
 sent_at BIGINT, used_at BIGINT, used_by TEXT
)''')
    op.execute('CREATE INDEX IF NOT EXISTS idx_waitlist_invite_entry ON "WaitlistInvite" (entry_id, status)')


def downgrade() -> None:
    raise NotImplementedError('Forward-only: write a new migration instead.')
