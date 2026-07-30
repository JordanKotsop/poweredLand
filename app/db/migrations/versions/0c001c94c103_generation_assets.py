"""generation_assets

Revision ID: 0c001c94c103
Revises: 4ee7858c2a2a
Create Date: 2026-07-29 14:51:19.991230

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0c001c94c103'
down_revision: Union[str, Sequence[str], None] = '4ee7858c2a2a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE generation_assets (
            id TEXT PRIMARY KEY,
            site_name TEXT NOT NULL,
            operator TEXT,
            geom geometry(Point, 27700) NOT NULL,
            technology TEXT,
            technology_raw TEXT NOT NULL,
            status TEXT NOT NULL,
            status_raw TEXT NOT NULL,
            capacity_mw DOUBLE PRECISION,
            capacity_confidence TEXT NOT NULL,
            subsidy_regime TEXT,
            subsidy_confidence TEXT NOT NULL,
            source TEXT NOT NULL,
            as_of DATE,
            ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX generation_assets_geom_idx ON generation_assets USING GIST (geom)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE generation_assets")
