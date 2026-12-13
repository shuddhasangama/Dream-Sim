"""Self-booked restaurant choices and shared Places request budget."""
from alembic import op

revision = '0023_restaurant_suggestions'
down_revision = '0022_manual_restaurants'
branch_labels = None
depends_on = None

DDL = """
CREATE TABLE IF NOT EXISTS "RestaurantSuggestion" (
 id TEXT PRIMARY KEY,
 revision INTEGER NOT NULL,
 searched_at BIGINT NOT NULL,
 payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS "PlacesDailyUsage" (
 id TEXT PRIMARY KEY,
 attempts INTEGER NOT NULL CHECK (attempts >= 0)
);
"""


def upgrade():
    for statement in DDL.split(';'):
        if statement.strip():
            op.execute(statement)


def downgrade():
    # Preserve pair choices and usage counters across a feature rollback.
    pass
