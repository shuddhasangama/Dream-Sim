"""Pair-scoped, encrypted choices for Guru."""
from alembic import op

revision = '0026_guru_exchange'
down_revision = '0025_avatar_lock_release'
branch_labels = None
depends_on = None


def upgrade():
    op.execute('''CREATE TABLE IF NOT EXISTS "GuruExchange" (
    id TEXT PRIMARY KEY,
    pair_id TEXT NOT NULL REFERENCES "LockIn"(id) ON DELETE CASCADE,
    channel TEXT NOT NULL,
    sealed TEXT NOT NULL,
    UNIQUE (pair_id, channel)
);''')


def downgrade():
    # Preserve choices and withdrawals if an application rollback is needed.
    pass
