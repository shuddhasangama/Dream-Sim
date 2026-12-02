"""Account.name_index: HMAC blind index of the verified full name (admin-fixes, Users search).

Revision ID: 0017_account_name_index
Revises: 0016_query_indexes

Additive and idempotent. The value is written when DigiLocker confirms a member's identity
(verified_identity.apply); existing members are filled once by tools/backfill_name_index.py.
The name itself stays only in the encrypted DigiLocker record.
Create Date: 2026-12-02
"""
from alembic import op

revision = '0017_account_name_index'
down_revision = '0016_query_indexes'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('ALTER TABLE "Account" ADD COLUMN IF NOT EXISTS name_index TEXT')
    op.execute('CREATE INDEX IF NOT EXISTS idx_account_name_index ON "Account" (name_index)')


def downgrade() -> None:
    # Removes only what upgrade() added (a derived index of a name kept elsewhere; nothing is lost).
    op.execute('DROP INDEX IF EXISTS idx_account_name_index')
    op.execute('ALTER TABLE "Account" DROP COLUMN IF EXISTS name_index')
