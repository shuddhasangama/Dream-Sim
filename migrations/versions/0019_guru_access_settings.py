"""Guru admin (owner, 2 Dec): free Guru access managed in admin, the Paid / Free switch, and counts-only usage.

Revision ID: 0019_guru_access_settings
Revises: 0018_admin_notes_problem_triage

Additive and idempotent. Four new tables:
- GuruAccessGrant: the owner's free-access gifts (member, who, reason, start/end, revocation).
  Never a purchase, receipt or revenue.
- AppSetting / AppSettingHistory: small owner settings stored in the database (guru_access_mode =
  paid | free_for_all; the last cached Razorpay status check), with who/when/reason history.
- GuruUsageDay: per member and IST day, counts only (messages, AI and guided replies, Talk together
  sessions). Never message text.
Both schema files carry the same definitions, so db.init_db creates them for new databases too.
Create Date: 2026-12-02
"""
from alembic import op

revision = '0019_guru_access_settings'
down_revision = '0018_admin_notes_problem_triage'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute('''CREATE TABLE IF NOT EXISTS "GuruAccessGrant" (
        id TEXT PRIMARY KEY, user_id TEXT NOT NULL, granted_by TEXT NOT NULL, reason TEXT NOT NULL,
        starts_at BIGINT NOT NULL, ends_at BIGINT, revoked_at BIGINT, revoked_by TEXT, ended_notified_at BIGINT)''')
    op.execute('CREATE INDEX IF NOT EXISTS idx_guru_grant_user ON "GuruAccessGrant" (user_id, starts_at)')
    op.execute('''CREATE TABLE IF NOT EXISTS "AppSetting" (
        key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at BIGINT NOT NULL, updated_by TEXT NOT NULL)''')
    op.execute('''CREATE TABLE IF NOT EXISTS "AppSettingHistory" (
        id TEXT PRIMARY KEY, key TEXT NOT NULL, value TEXT NOT NULL, previous TEXT, reason TEXT NOT NULL,
        changed_by TEXT NOT NULL, changed_at BIGINT NOT NULL)''')
    op.execute('CREATE INDEX IF NOT EXISTS idx_app_setting_history ON "AppSettingHistory" (key, changed_at)')
    op.execute('''CREATE TABLE IF NOT EXISTS "GuruUsageDay" (
        user_id TEXT NOT NULL, day TEXT NOT NULL, messages INTEGER NOT NULL DEFAULT 0,
        ai_replies INTEGER NOT NULL DEFAULT 0, guided_replies INTEGER NOT NULL DEFAULT 0,
        together INTEGER NOT NULL DEFAULT 0, last_at BIGINT NOT NULL, PRIMARY KEY (user_id, day))''')
    op.execute('CREATE INDEX IF NOT EXISTS idx_guru_usage_day ON "GuruUsageDay" (day)')


def downgrade() -> None:
    # Removes only what upgrade() added. Grants, settings history and usage counts written since are dropped.
    op.execute('DROP INDEX IF EXISTS idx_guru_usage_day')
    op.execute('DROP TABLE IF EXISTS "GuruUsageDay"')
    op.execute('DROP INDEX IF EXISTS idx_app_setting_history')
    op.execute('DROP TABLE IF EXISTS "AppSettingHistory"')
    op.execute('DROP TABLE IF EXISTS "AppSetting"')
    op.execute('DROP INDEX IF EXISTS idx_guru_grant_user')
    op.execute('DROP TABLE IF EXISTS "GuruAccessGrant"')
