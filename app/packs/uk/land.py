"""UK land layer: spatial query over ingested cadastral parcel data."""
from __future__ import annotations

import shapely.wkb
from shapely.geometry import Point as ShapelyPoint
from sqlalchemy import Engine, text

from app.core.models import Confidence, Mode, Parcel, Sourced
from app.packs.uk.ingest.land import REGION_ENGLAND_WALES, REGION_SCOTLAND

_QUERY = text(
    """
    SELECT inspire_id, region, ST_AsBinary(geom) AS wkb, area_m2, tenure,
           source, as_of,
           (SELECT count(*) FROM parcel_titles pt WHERE pt.inspire_id = parcels.inspire_id)
               AS mapped_titles
    FROM parcels
    WHERE ST_Intersects(geom, ST_SetSRID(ST_MakePoint(:x, :y), 27700))
    ORDER BY inspire_id
    """
)


def parcels_at(engine: Engine, point: ShapelyPoint) -> list[Parcel]:
    with engine.connect() as conn:
        rows = conn.execute(_QUERY, {"x": point.x, "y": point.y}).mappings().all()
    parcels: list[Parcel] = []
    for row in rows:
        source = row["source"]

        area_m2 = Sourced(
            row["area_m2"], "computed:shapely@27700 from " + source, Confidence.HIGH,
            unit="m2", as_of=row["as_of"],
        )

        tenure: Sourced[str]
        if row["tenure"] is not None:
            tenure = Sourced(row["tenure"], source, Confidence.MEDIUM, as_of=row["as_of"])
        elif row["region"] == REGION_ENGLAND_WALES:
            tenure = Sourced(
                "freehold",
                "HMLR INSPIRE dataset semantics (index polygons are freehold registered titles)",
                Confidence.MEDIUM,
            )
        elif row["region"] == REGION_SCOTLAND:
            tenure = Sourced.absent(source)
        else:
            tenure = Sourced.absent(source)

        mapped_titles = row["mapped_titles"]
        title_count: Sourced[int]
        if mapped_titles > 0:
            title_count = Sourced(mapped_titles, "parcel_titles mapping", Confidence.MEDIUM)
        else:
            title_count = Sourced(
                1,
                "dataset semantics: one cadastral polygon = one registered plot",
                Confidence.LOW,
            )

        parcels.append(
            Parcel(
                id=row["inspire_id"],
                geometry=shapely.wkb.loads(bytes(row["wkb"])),
                area_m2=area_m2,
                tenure=tenure,
                current_use=Sourced.absent(source),
                title_count=title_count,
                developable_area_m2=Sourced.absent(source),
                # Mode classification is constraint-driven (Phase 4); greenfield
                # is the conservative default for scoring gates until then.
                mode=Mode.GREENFIELD,
            )
        )
    return parcels
