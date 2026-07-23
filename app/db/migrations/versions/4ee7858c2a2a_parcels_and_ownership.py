"""parcels and ownership

Revision ID: 4ee7858c2a2a
Revises: 95999115c4b6
Create Date: 2026-07-23 21:28:26.182731

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4ee7858c2a2a'
down_revision: Union[str, Sequence[str], None] = '95999115c4b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE parcels (
            inspire_id TEXT PRIMARY KEY,
            region TEXT NOT NULL,
            geom geometry(MultiPolygon, 27700) NOT NULL,
            area_m2 DOUBLE PRECISION NOT NULL,
            tenure TEXT,
            source TEXT NOT NULL,
            as_of DATE,
            ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX parcels_geom_idx ON parcels USING GIST (geom)")
    op.execute(
        """
        CREATE TABLE ownership_records (
            id TEXT PRIMARY KEY,
            title_number TEXT NOT NULL,
            proprietor_name TEXT NOT NULL,
            proprietorship_category TEXT,
            company_reg_no TEXT,
            country_incorporated TEXT,
            dataset TEXT NOT NULL,
            source TEXT NOT NULL,
            as_of DATE,
            ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX ownership_title_idx ON ownership_records (title_number)")
    op.execute(
        """
        CREATE TABLE parcel_titles (
            inspire_id TEXT NOT NULL,
            title_number TEXT NOT NULL,
            source TEXT NOT NULL,
            as_of DATE,
            PRIMARY KEY (inspire_id, title_number)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE parcel_titles")
    op.execute("DROP TABLE ownership_records")
    op.execute("DROP TABLE parcels")
