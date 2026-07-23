"""Parse SSEN/SPEN capacity CSVs into GridNodeRecords. Pure — no I/O, no DB.

Column maps are pinned against the fixture headers captured in
tests/fixtures/uk/. If a portal reshuffles its schema, the fixture tests break
loudly instead of the ingest silently mis-mapping.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Iterable

from pyproj import Transformer

from app.core.models import Confidence

_TO_BNG = Transformer.from_crs("EPSG:4326", "EPSG:27700", always_xy=True)


@dataclass(frozen=True)
class ColumnMap:
    id: str
    name: str
    voltage_kv: str | None
    headroom_mw: str | None
    lat: str | None = None
    lon: str | None = None
    easting: str | None = None
    northing: str | None = None
    # Unit the headroom_mw column is actually denominated in. Most DNOs
    # publish MW; SSEN's demand headroom column is MVA (see SSEN_COLUMNS
    # below) -- carry the real unit through rather than mislabeling it.
    headroom_unit: str = "MW"


@dataclass(frozen=True)
class GridNodeRecord:
    id: str
    name: str
    operator: str
    easting: float
    northing: float
    voltage_kv: float | None
    firm_headroom_mw: float | None
    headroom_confidence: Confidence
    headroom_unit: str
    source: str
    as_of: date | None


@dataclass(frozen=True)
class ParseResult:
    records: list[GridNodeRecord]
    skipped: int


def _num(raw: str | None) -> float | None:
    if raw is None:
        return None
    # Some voltage columns hold a dual-voltage string, e.g. "33 / 11" or
    # "400 / 132" -- take the first token per source notes (app/packs/uk/sources.py).
    first_token = str(raw).split("/", 1)[0]
    cleaned = re.sub(r"[^0-9.\-]", "", first_token)
    if cleaned in ("", "-", "."):
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _coords(row: dict, cmap: ColumnMap) -> tuple[float, float] | None:
    if cmap.easting and cmap.northing:
        e, n = _num(row.get(cmap.easting)), _num(row.get(cmap.northing))
        if e is not None and n is not None:
            return e, n
    if cmap.lat and cmap.lon:
        lat, lon = _num(row.get(cmap.lat)), _num(row.get(cmap.lon))
        if lat is not None and lon is not None:
            x, y = _TO_BNG.transform(lon, lat)
            return x, y
    return None


def _slug(raw: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")


def parse_grid_rows(
    rows: Iterable[dict],
    cmap: ColumnMap,
    operator: str,
    source: str,
    as_of: date | None,
) -> ParseResult:
    records: list[GridNodeRecord] = []
    skipped = 0
    for row in rows:
        coords = _coords(row, cmap)
        raw_id = (row.get(cmap.id) or "").strip()
        name = (row.get(cmap.name) or "").strip()
        if coords is None or not (raw_id or name):
            skipped += 1
            continue
        headroom = _num(row.get(cmap.headroom_mw)) if cmap.headroom_mw else None
        records.append(
            GridNodeRecord(
                id=f"{operator.lower()}:{_slug(raw_id or name)}",
                name=name or raw_id,
                operator=operator,
                easting=coords[0],
                northing=coords[1],
                voltage_kv=_num(row.get(cmap.voltage_kv)) if cmap.voltage_kv else None,
                firm_headroom_mw=headroom,
                # Demand headroom is patchy across DNOs (spec §8.1): MEDIUM when
                # present, ABSENT when blank — never zero.
                headroom_confidence=Confidence.MEDIUM if headroom is not None else Confidence.ABSENT,
                headroom_unit=cmap.headroom_unit,
                source=source,
                as_of=as_of,
            )
        )
    return ParseResult(records=records, skipped=skipped)


# Pinned against tests/fixtures/uk/ssen_grid_sample.csv header row (Task 6).
# 'AssetID' is the stable per-substation code (e.g. "S - ABNE - 02") and is
# unique across the fixture; 'Substation' is the human-readable name.
# 'Estimated Demand Headroom (MVA)' is the demand-side headroom column (there
# is a separate 'Estimated Generation Headroom (MW)' column we deliberately do
# not use -- a data centre is load, not generation). The headroom column is
# MVA, not MW -- headroom_unit="MVA" carries that through the record instead
# of mislabeling it. MVA is treated as an MW upper bound; no power-factor
# conversion is applied here (owner-calibration item).
SSEN_COLUMNS = ColumnMap(
    id="AssetID",
    name="Substation",
    voltage_kv="Voltage (kV)",
    headroom_mw="Estimated Demand Headroom (MVA)",
    lat="Location Latitude",
    lon="Location Longitude",
    headroom_unit="MVA",
)

# Pinned against tests/fixtures/uk/spen_grid_sample.csv header row (Task 6).
# 'Export MPAN / MSID' is "data not applicable" for every fixture row, so it
# cannot serve as the id; 'Customer Site ' is unique per row in the fixture
# and is used as the id instead, with 'Customer Name ' (the connecting
# customer/company, not unique) as the display name. Coordinates are native
# OSGB36 eastings/northings -- no lat/lon transform needed. Header names below
# match the fixture exactly, including trailing spaces and the embedded
# newlines inside the two-line eastings/northings/voltage headers.
# SPEN's register has no headroom/available-capacity column at all, so
# headroom_mw is None -- every SPEN record gets firm_headroom_mw=None +
# Confidence.ABSENT (graceful degradation, never a fabricated zero).
SPEN_COLUMNS = ColumnMap(
    id="Customer Site ",
    name="Customer Name ",
    voltage_kv="Point of Connection (POC)\nVoltage (kV)",
    headroom_mw=None,
    easting="Location (Xcoordinate):\nEastings (where data is held)",
    northing="Location (ycoordinate):\nNorthings (where data is held)",
)
