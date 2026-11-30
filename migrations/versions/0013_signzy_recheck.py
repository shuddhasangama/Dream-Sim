"""Signzy guard automatic re-check (speed-verify add-on 5): SignzyGuard gains
recheck_count and last_recheck_at.

Revision ID: 0013_signzy_recheck
Revises: 0012_guru_extras
Create Date: 2026-11-30
"""
from alembic import op

revision = '0013_signzy_recheck'
down_revision = '0012_guru_extras'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('ALTER TABLE "SignzyGuard" ADD COLUMN IF NOT EXISTS recheck_count INTEGER NOT NULL DEFAULT 0')
    op.execute('ALTER TABLE "SignzyGuard" ADD COLUMN IF NOT EXISTS last_recheck_at INTEGER')


def downgrade() -> None:
    raise NotImplementedError('Forward-only: write a new migration instead.')
