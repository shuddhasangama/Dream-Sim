"""Admin notes on members and problem-report triage (admin-fixes features C + D).

Revision ID: 0018_admin_notes_problem_triage
Revises: 0017_account_name_index

Additive and idempotent: one new table (AdminNote, append-only with soft delete) and five nullable
columns on ProblemReport (triage, assignee, reply_note, triaged_at, triaged_by). Both schema files
carry the same definitions, so db.init_db creates them for new databases too.
Create Date: 2026-12-02
"""
from alembic import op

revision = '0018_admin_notes_problem_triage'
down_revision = '0017_account_name_index'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('''CREATE TABLE IF NOT EXISTS "AdminNote" (
        id TEXT PRIMARY KEY, user_id TEXT NOT NULL, body TEXT NOT NULL, author_id TEXT NOT NULL,
        author_email TEXT NOT NULL, created_at BIGINT NOT NULL, replaces_id TEXT, superseded_at BIGINT,
        deleted_at BIGINT, deleted_by TEXT)''')
    op.execute('CREATE INDEX IF NOT EXISTS idx_admin_note_user ON "AdminNote" (user_id, created_at)')
    for column, kind in (('triage', 'TEXT'), ('assignee', 'TEXT'), ('reply_note', 'TEXT'), ('triaged_at', 'BIGINT'), ('triaged_by', 'TEXT')):
        op.execute(f'ALTER TABLE "ProblemReport" ADD COLUMN IF NOT EXISTS {column} {kind}')


def downgrade() -> None:
    # Removes only what upgrade() added. Note: notes and triage written since are dropped with them.
    for column in ('triaged_by', 'triaged_at', 'reply_note', 'assignee', 'triage'):
        op.execute(f'ALTER TABLE "ProblemReport" DROP COLUMN IF EXISTS {column}')
    op.execute('DROP INDEX IF EXISTS idx_admin_note_user')
    op.execute('DROP TABLE IF EXISTS "AdminNote"')
