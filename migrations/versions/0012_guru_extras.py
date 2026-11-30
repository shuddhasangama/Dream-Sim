"""Guru extras (guru-batch): GuruChecklist and GuruFeedback.

Revision ID: 0012_guru_extras
Revises: 0011_member_support
Create Date: 2026-11-30
"""
from alembic import op

revision = '0012_guru_extras'
down_revision = '0011_member_support'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('''CREATE TABLE IF NOT EXISTS "GuruChecklist" (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL, scope_id TEXT NOT NULL, ticks_json TEXT NOT NULL, updated_at BIGINT NOT NULL
)''')
    op.execute('CREATE INDEX IF NOT EXISTS idx_guru_checklist_user ON "GuruChecklist" (user_id)')
    op.execute('''CREATE TABLE IF NOT EXISTS "GuruFeedback" (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL, topic TEXT NOT NULL,
 mode TEXT NOT NULL CHECK (mode IN ('ai','guided')), message_at TEXT NOT NULL,
 rating TEXT NOT NULL CHECK (rating IN ('up','down')), reason TEXT, created_at BIGINT NOT NULL
)''')
    op.execute('CREATE INDEX IF NOT EXISTS idx_guru_feedback_user ON "GuruFeedback" (user_id)')


def downgrade() -> None:
    raise NotImplementedError('Forward-only: write a new migration instead.')
