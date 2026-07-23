"""grid_nodes headroom_unit

Revision ID: 95999115c4b6
Revises: f69aeb7a5a4e
Create Date: 2026-07-23 21:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '95999115c4b6'
down_revision: Union[str, Sequence[str], None] = 'f69aeb7a5a4e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(
        "ALTER TABLE grid_nodes ADD COLUMN headroom_unit TEXT NOT NULL DEFAULT 'MW'"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("ALTER TABLE grid_nodes DROP COLUMN headroom_unit")
