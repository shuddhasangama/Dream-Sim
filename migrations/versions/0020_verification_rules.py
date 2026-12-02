"""Verification rules (owner, 2 Dec, quick-fixes item 15): which background checks are required / optional / off,
and whether a clean result passes by itself or always waits for a person.

Revision ID: 0020_verification_rules
Revises: 0019_guru_access_settings

Additive and idempotent. One new table, VerificationRules: one row per saved version per environment
(test | live), never deleted. With no row the code defaults apply, which are exactly the behaviour before this
change, so nothing changes until the owner saves a version. Both schema files carry the same definition.
Create Date: 2026-12-02
"""
from alembic import op

revision = '0020_verification_rules'
down_revision = '0019_guru_access_settings'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('''CREATE TABLE IF NOT EXISTS "VerificationRules" (
        id TEXT PRIMARY KEY, environment TEXT NOT NULL, version INTEGER NOT NULL, rules_json TEXT NOT NULL,
        diff_json TEXT, impact_json TEXT, created_at BIGINT NOT NULL, created_by TEXT NOT NULL, reason TEXT NOT NULL,
        UNIQUE (environment, version))''')
    op.execute('CREATE INDEX IF NOT EXISTS idx_verification_rules_env ON "VerificationRules" (environment, version)')


def downgrade() -> None:
    # Removes only what upgrade() added; saved rule versions are dropped and the code defaults apply again.
    op.execute('DROP INDEX IF EXISTS idx_verification_rules_env')
    op.execute('DROP TABLE IF EXISTS "VerificationRules"')
