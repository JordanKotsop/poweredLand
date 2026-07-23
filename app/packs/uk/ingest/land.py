"""Normalise cadastral GeoDataFrames into ParcelRecords. Pure — no DB.

Id columns are pinned against the fixtures captured in tests/fixtures/uk/;
a portal schema change breaks the fixture tests loudly.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import geopandas as gpd
import pandas as pd
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.validation import make_valid

REGION_SCOTLAND = "scotland"
REGION_ENGLAND_WALES = "england_wales"


@dataclass(frozen=True)
class ParcelRecord:
    inspire_id: str
    region: str
    geometry: BaseGeometry  # MultiPolygon, EPSG:27700
    area_m2: float
    source: str
    as_of: date | None


@dataclass(frozen=True)
class ParcelParseResult:
    records: list[ParcelRecord]
    skipped: int


def _to_multipolygon(geom: BaseGeometry) -> MultiPolygon | None:
    if geom is None or geom.is_empty:
        return None
    if not geom.is_valid:
        geom = make_valid(geom)
    if isinstance(geom, Polygon):
        return MultiPolygon([geom])
    if isinstance(geom, MultiPolygon):
        return geom
    if geom.geom_type == "GeometryCollection":
        polys = [g for g in geom.geoms if isinstance(g, Polygon)]
        return MultiPolygon(polys) if polys else None
    return None


def normalise_parcels(
    gdf: gpd.GeoDataFrame,
    id_column: str,
    region: str,
    source: str,
    as_of: date | None,
) -> ParcelParseResult:
    if gdf.crs is None:
        raise ValueError("parcel dataset has no declared CRS — refuse to guess")
    gdf = gdf.to_crs("EPSG:27700")
    records: list[ParcelRecord] = []
    skipped = 0
    for _, row in gdf.iterrows():
        raw = row.get(id_column)
        raw_id = "" if raw is None or (isinstance(raw, float) and pd.isna(raw)) else str(raw).strip()
        geom = _to_multipolygon(row.geometry)
        if not raw_id or geom is None:
            skipped += 1
            continue
        records.append(
            ParcelRecord(
                inspire_id=raw_id,
                region=region,
                geometry=geom,
                area_m2=float(geom.area),
                source=source,
                as_of=as_of,
            )
        )
    return ParcelParseResult(records=records, skipped=skipped)


# Pinned from the Task 2 fixtures — update from the actual fixture columns;
# the fixture tests fail on a wrong pin.
ROS_ID_COLUMN = "inspireid"
HMLR_ID_COLUMN = "INSPIREID"
