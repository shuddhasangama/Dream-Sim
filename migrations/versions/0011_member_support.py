"""Member support (e2e-flow): NotificationPreference and ProblemReport.

Revision ID: 0011_member_support
Revises: 0010_waitlist_invite
Create Date: 2026-11-30
"""
from alembic import op

revision = '0011_member_support'
down_revision = '0010_waitlist_invite'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('''CREATE TABLE IF NOT EXISTS "NotificationPreference" (
 user_id TEXT PRIMARY KEY, prefs_json TEXT NOT NULL, updated_at BIGINT NOT NULL
)''')
    op.execute('''CREATE TABLE IF NOT EXISTS "ProblemReport" (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL,
 category TEXT NOT NULL CHECK (category IN ('bug','display','account','payment','safety','other')),
 message TEXT NOT NULL, app_version TEXT,
 status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','seen','closed')),
 created_at BIGINT NOT NULL
)''')
    op.execute('CREATE INDEX IF NOT EXISTS idx_problem_report_created ON "ProblemReport" (created_at)')
    op.execute('CREATE INDEX IF NOT EXISTS idx_problem_report_user ON "ProblemReport" (user_id, created_at)')


def downgrade() -> None:
    raise NotImplementedError('Forward-only: write a new migration instead.')
