"""Member report and block context, reviewed in the owner inbox."""
from alembic import op
revision = '0021_member_safety'
down_revision = '0020_verification_rules'
branch_labels = None
depends_on = None

def upgrade():
    op.execute('CREATE TABLE IF NOT EXISTS "MemberSafetyAction" (\n id TEXT PRIMARY KEY,\n user_id TEXT NOT NULL,\n target_user_id TEXT NOT NULL,\n context TEXT NOT NULL,\n context_id TEXT NOT NULL,\n action TEXT NOT NULL,\n reason TEXT NOT NULL,\n details TEXT NOT NULL,\n request_id TEXT NOT NULL,\n created_at BIGINT NOT NULL, UNIQUE(user_id, request_id)\n)')
    op.execute('CREATE INDEX IF NOT EXISTS idx_member_safety_user ON "MemberSafetyAction" (user_id, created_at)')

def downgrade():
    # Safety records must be retained; roll back application code without dropping this table.
    # Deliberately drops nothing: the table stays, only the recorded revision moves back, so a downgrade
    # through this revision works and upgrade() (CREATE ... IF NOT EXISTS) can be run again safely.
    pass
