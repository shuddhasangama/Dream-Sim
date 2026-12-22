"""Keep proposals pair-scoped and optional greeting overrides date-scoped."""
from alembic import op

revision = '0028_date_choices'
down_revision = '0027_meeting_areas'
branch_labels = None
depends_on = None


def upgrade():
    # 0027-era schema initialization already includes introduction history.
    # Bring databases built solely via migrations to the same baseline.
    op.execute("""
        CREATE TABLE IF NOT EXISTS "WeeklyIntroduction" (
            id TEXT PRIMARY KEY,
            user_a TEXT NOT NULL REFERENCES "User"(id) ON DELETE CASCADE,
            user_b TEXT NOT NULL REFERENCES "User"(id) ON DELETE CASCADE,
            week INTEGER NOT NULL,
            UNIQUE (user_a, user_b, week),
            CHECK (user_a <> user_b)
        )
    """)
    op.execute('CREATE INDEX IF NOT EXISTS idx_intro_b_week ON "WeeklyIntroduction" (user_b, week)')
    op.execute('CREATE INDEX IF NOT EXISTS idx_intro_a_week ON "WeeklyIntroduction" (user_a, week)')
    op.execute('ALTER TABLE "LockIn" ADD COLUMN IF NOT EXISTS time_proposal_json TEXT')
    for column in ('boundary_a', 'boundary_b', 'manual_votes_json'):
        op.execute(f'ALTER TABLE "DatePlan" ADD COLUMN IF NOT EXISTS {column} TEXT')


def downgrade():
    # Older releases ignore these nullable columns. Preserve members' choices.
    pass
