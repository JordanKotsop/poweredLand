"""UK grid layer: spatial query over ingested DNO capacity data."""
from __future__ import annotations

from shapely.geometry import Point as ShapelyPoint
from sqlalchemy import Engine, text

from app.core.models import Confidence, GridNode, Sourced

_QUERY = text(
    """
    SELECT id, name, operator,
           ST_X(geom) AS easting, ST_Y(geom) AS northing,
           voltage_kv, firm_headroom_mw, headroom_confidence, headroom_unit,
           source, as_of,
           ST_Distance(geom, ST_SetSRID(ST_MakePoint(:x, :y), 27700)) AS dist_m
    FROM grid_nodes
    WHERE ST_DWithin(geom, ST_SetSRID(ST_MakePoint(:x, :y), 27700), :radius)
    ORDER BY dist_m
    LIMIT :limit
    """
)


def nearby_nodes(
    engine: Engine, point: ShapelyPoint, radius_m: float, limit: int
) -> list[GridNode]:
    with engine.connect() as conn:
        rows = conn.execute(
            _QUERY, {"x": point.x, "y": point.y, "radius": radius_m, "limit": limit}
        ).mappings().all()
    nodes: list[GridNode] = []
    for row in rows:
        headroom: Sourced[float]
        if row["firm_headroom_mw"] is None:
            headroom = Sourced.absent(row["source"])
        else:
            headroom = Sourced(
                value=row["firm_headroom_mw"], source=row["source"],
                confidence=Confidence(row["headroom_confidence"]),
                unit=row["headroom_unit"], as_of=row["as_of"],
            )
        voltage = (
            Sourced.absent(row["source"])
            if row["voltage_kv"] is None
            else Sourced(row["voltage_kv"], row["source"], Confidence.HIGH,
                         unit="kV", as_of=row["as_of"])
        )
        nodes.append(
            GridNode(
                id=row["id"], name=row["name"], operator=row["operator"],
                geometry=ShapelyPoint(row["easting"], row["northing"]),
                voltage_kv=voltage,
                firm_headroom_mw=headroom,
                distance_m=Sourced(row["dist_m"], "computed:postgis", Confidence.HIGH, unit="m"),
            )
        )
    return nodes
