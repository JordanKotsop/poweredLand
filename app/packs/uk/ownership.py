"""UK ownership layer: parcel -> title -> proprietor join.

INSPIRE Index Polygons carry no proprietor data; CCOD/OCOD ownership_records
carry no parcel/inspire id. The two are joined only via the parcel_titles
mapping table (Task 5) -- see app/packs/uk/ingest/load_parcel_titles.py for
why that mapping is manually curated until a licensed feed exists. An
unmapped parcel therefore has no path to any ownership_records row and
degrades to [] rather than raising (ABSENT-style degradation)."""
from __future__ import annotations

from sqlalchemy import Engine, text

from app.core.models import Confidence, Owner, Parcel, Sourced

_QUERY = text(
    """
    SELECT o.proprietor_name, o.proprietorship_category, o.source, o.as_of
    FROM parcel_titles pt
    JOIN ownership_records o ON o.title_number = pt.title_number
    WHERE pt.inspire_id = :inspire_id
    """
)


def _sourced(value, row):
    if value is None:
        return Sourced.absent(row["source"])
    return Sourced(value=value, source=row["source"], confidence=Confidence.MEDIUM,
                   as_of=row["as_of"])


def owners_for(engine: Engine, parcel: Parcel) -> list[Owner]:
    with engine.connect() as conn:
        rows = conn.execute(_QUERY, {"inspire_id": parcel.id}).mappings().all()
    return [
        Owner(
            name=_sourced(row["proprietor_name"], row),
            entity_type=_sourced(row["proprietorship_category"], row),
            resolved_group=Sourced.absent("resolution on demand — query.resolve"),
            contactability=Sourced.absent(row["source"]),
        )
        for row in rows
    ]
