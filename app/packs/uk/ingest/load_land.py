"""Load ParcelRecords into PostGIS. CLI: python -m app.packs.uk.ingest.load_land ros path.gml"""
from __future__ import annotations

import sys
from pathlib import Path

import geopandas as gpd
from sqlalchemy import Engine, text

from app.db.session import get_engine
from app.packs.uk import sources
from app.packs.uk.ingest.land import (
    HMLR_ID_COLUMN,
    REGION_ENGLAND_WALES,
    REGION_SCOTLAND,
    ROS_ID_COLUMN,
    ParcelRecord,
    normalise_parcels,
)

_UPSERT = text(
    """
    INSERT INTO parcels
        (inspire_id, region, geom, area_m2, source, as_of)
    VALUES
        (:inspire_id, :region,
         ST_Multi(ST_SetSRID(ST_GeomFromText(:wkt), 27700)),
         :area_m2, :source, :as_of)
    ON CONFLICT (inspire_id) DO UPDATE SET
        region = EXCLUDED.region,
        geom = EXCLUDED.geom,
        area_m2 = EXCLUDED.area_m2,
        source = EXCLUDED.source,
        as_of = EXCLUDED.as_of,
        ingested_at = now()
    """
)


def load_records(engine: Engine, records: list[ParcelRecord]) -> int:
    with engine.begin() as conn:
        for r in records:
            conn.execute(
                _UPSERT,
                {
                    "inspire_id": r.inspire_id, "region": r.region,
                    "wkt": r.geometry.wkt, "area_m2": r.area_m2,
                    "source": r.source, "as_of": r.as_of,
                },
            )
    return len(records)


_OPERATORS = {
    "ros": (ROS_ID_COLUMN, REGION_SCOTLAND, sources.ROS_LAND),
    "hmlr": (HMLR_ID_COLUMN, REGION_ENGLAND_WALES, sources.HMLR_LAND),
}


def main(argv: list[str]) -> int:
    operator_key, path = argv[0].lower(), Path(argv[1])
    id_column, region, ref = _OPERATORS[operator_key]
    gdf = gpd.read_file(path)
    result = normalise_parcels(gdf, id_column, region, ref.dataset, ref.retrieved)
    n = load_records(get_engine(), result.records)
    print(f"loaded {n} parcels ({result.skipped} skipped) from {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
