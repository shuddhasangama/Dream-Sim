"""Keep meeting proposals on the existing introduction and pair records."""
from alembic import op

revision = '0027_meeting_areas'
down_revision = '0026_guru_exchange'
branch_labels = None
depends_on = None


def upgrade():
    for table in ('Match', 'DiscoveryProposal', 'LockIn'):
        op.execute(f'ALTER TABLE "{table}" ADD COLUMN IF NOT EXISTS meeting_area TEXT')


def downgrade():
    # An older build can ignore these nullable fields. Preserve agreements.
    pass
