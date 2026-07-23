"""grid nodes and connection queue

Revision ID: f69aeb7a5a4e
Revises: 
Create Date: 2026-07-23 19:50:39.979411

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f69aeb7a5a4e'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    op.execute(
        """
        CREATE TABLE grid_nodes (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            operator TEXT NOT NULL,
            geom geometry(Point, 27700) NOT NULL,
            voltage_kv DOUBLE PRECISION,
            firm_headroom_mw DOUBLE PRECISION,
            headroom_confidence TEXT NOT NULL,
            source TEXT NOT NULL,
            as_of DATE,
            ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX grid_nodes_geom_idx ON grid_nodes USING GIST (geom)")
    op.execute(
        """
        CREATE TABLE connection_queue (
            id TEXT PRIMARY KEY,
            project_name TEXT,
            connection_site TEXT,
            connection_site_norm TEXT,
            capacity_mw DOUBLE PRECISION,
            status TEXT,
            offer_date DATE,
            reform_status TEXT,
            source TEXT NOT NULL,
            as_of DATE,
            ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX connection_queue_site_idx ON connection_queue (connection_site_norm)")


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP TABLE connection_queue")
    op.execute("DROP TABLE grid_nodes")
