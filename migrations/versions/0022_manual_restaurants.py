"""Manual restaurant inventory and first-member allocation."""
from alembic import op
revision = '0022_manual_restaurants'
down_revision = '0021_member_safety'
branch_labels = None
depends_on = None

DDL = '''
CREATE TABLE IF NOT EXISTS "ManualBookingRule" (
 id TEXT PRIMARY KEY,
 revision INTEGER NOT NULL,
 payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS "ManualRestaurantSlot" (
 id TEXT PRIMARY KEY,
 revision INTEGER NOT NULL,
 capacity INTEGER NOT NULL,
 allocated INTEGER NOT NULL DEFAULT 0,
 payload_json TEXT NOT NULL,
 CHECK(capacity >= 1 AND allocated >= 0 AND allocated <= capacity)
);
CREATE TABLE IF NOT EXISTS "ManualRestaurantAllocation" (
 id TEXT PRIMARY KEY,
 slot_id TEXT NOT NULL,
 selected_by TEXT NOT NULL,
 state TEXT NOT NULL,
 revision INTEGER NOT NULL,
 payload_json TEXT NOT NULL,
 reference TEXT NOT NULL DEFAULT '',
 created_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS "ManualBookingHistory" (
 id TEXT PRIMARY KEY,
 scope_id TEXT NOT NULL,
 revision INTEGER NOT NULL,
 payload_json TEXT NOT NULL,
 created_by TEXT NOT NULL,
 created_at BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_manual_allocation_slot ON "ManualRestaurantAllocation" (slot_id);
'''

def upgrade():
    for statement in DDL.split(';'):
        if statement.strip():
            op.execute(statement)

def downgrade():
    # Retain booking records. Roll back application code without dropping inventory.
    # Deliberately drops nothing: the tables stay, only the recorded revision moves back, so a downgrade
    # through this revision works and upgrade() (CREATE ... IF NOT EXISTS) can be run again safely.
    pass
