"""Parse the DESNZ Renewable Energy Planning Database into GenerationAssetRecords.
Pure -- no I/O, no DB.

Column names are pinned byte-exact against the real Q1 2026 header (see
app/packs/uk/sources.py::REPD_GENERATION). If DESNZ reshuffles the schema, the
loader's REQUIRED_COLUMNS check fails loudly rather than silently mis-mapping.

Two normalisation rules carry the weight here:

* `Unknown` (a real REPD technology value) and any unmapped technology become
  None -> Confidence.ABSENT. Never guessed, never passed through as a raw string
  that downstream vocabulary checks would silently fail to match.
* A blank subsidy column becomes None -> Confidence.ABSENT, NEVER "merchant".
  91.3% of operational wind/solar rows have no subsidy field at all (93.2% in
  Scotland), so blank means "not recorded", not "no subsidy". Inferring merchant
  would fabricate a strong-offtake signal for ~93% of Scottish candidates.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Iterable

from app.core.models import Confidence

COL_ID = "Ref ID"
COL_SITE = "Site Name"
COL_OPERATOR = "Operator (or Applicant)"
COL_TECHNOLOGY = "Technology Type"
COL_STATUS = "Development Status (short)"
COL_CAPACITY = "Installed Capacity (MWelec)"
COL_EASTING = "X-coordinate"
COL_NORTHING = "Y-coordinate"
COL_CFD_ROUND = "CfD Allocation Round"
COL_CFD_CAPACITY = "CfD Capacity (MW)"
COL_RO_BANDING = "RO Banding (ROC/MWh)"
COL_FIT_TARIFF = "FiT Tariff (p/kWh)"
COL_UPDATED = "Record Last Updated (dd/mm/yyyy)"

REQUIRED_COLUMNS: tuple[str, ...] = (
    COL_ID, COL_SITE, COL_OPERATOR, COL_TECHNOLOGY, COL_STATUS, COL_CAPACITY,
    COL_EASTING, COL_NORTHING, COL_CFD_ROUND, COL_CFD_CAPACITY, COL_RO_BANDING,
    COL_FIT_TARIFF, COL_UPDATED,
)

# All 25 'Technology Type' values in the Q1 2026 extract. Onshore and offshore
# wind stay distinct: both are intermittent (core's firmness concern), but only
# onshore can host a private wire to an onshore load (the profile's concern).
# 'Unknown' is deliberately absent from this map -- see module docstring.
TECHNOLOGY_MAP: dict[str, str] = {
    "Wind Onshore": "onshore_wind",
    "Wind Offshore": "offshore_wind",
    "Solar Photovoltaics": "solar",
    "Battery": "bess",
    "Small Hydro": "hydro",
    "Large Hydro": "hydro",
    "Pumped Storage Hydroelectricity": "pumped_storage",
    "Biomass (dedicated)": "biomass_waste",
    "Biomass (co-firing)": "biomass_waste",
    "EfW Incineration": "biomass_waste",
    "Anaerobic Digestion": "biomass_waste",
    "Landfill Gas": "biomass_waste",
    "Sewage Sludge Digestion": "biomass_waste",
    "Advanced Conversion Technologies": "biomass_waste",
    "Tidal Stream": "marine",
    "Tidal Lagoon": "marine",
    "Shoreline Wave": "marine",
    "Geothermal": "geothermal",
    "Hot Dry Rocks (HDR)": "geothermal",
    "Hydrogen": "hydrogen",
    "Fuel Cell (Hydrogen)": "hydrogen",
    "Flywheels": "storage_other",
    "Compressed Air Energy Storage": "storage_other",
    "Liquid Air Energy Storage": "storage_other",
}

# All 15 'Development Status (short)' values. 'No Application Required' gets its
# own value rather than collapsing into 'operational' -- it means no planning
# application was needed, which says nothing about whether the plant is running.
STATUS_MAP: dict[str, str] = {
    "Operational": "operational",
    "Under Construction": "under_construction",
    "Awaiting Construction": "consented",
    "Application Granted": "consented",
    "Application Submitted": "in_planning",
    "Appeal Lodged": "in_planning",
    "Revised": "in_planning",
    "Application Refused": "dead",
    "Appeal Refused": "dead",
    "Application Withdrawn": "dead",
    "Appeal Withdrawn": "dead",
    "Abandoned": "dead",
    "Planning Permission Expired": "dead",
    "Decommissioned": "decommissioned",
    "No Application Required": "no_application_required",
}

_STATUS_UNMAPPED = "unknown_status"


@dataclass(frozen=True)
class GenerationAssetRecord:
    id: str
    site_name: str
    operator: str | None
    easting: float
    northing: float
    technology: str | None
    technology_raw: str
    status: str
    status_raw: str
    capacity_mw: float | None
    capacity_confidence: Confidence
    subsidy_regime: str | None
    subsidy_confidence: Confidence
    source: str
    as_of: date | None


@dataclass(frozen=True)
class ParseResult:
    records: list[GenerationAssetRecord]
    skipped: int


def _text(raw: object) -> str:
    return "" if raw is None else str(raw).strip()


def _num(raw: object) -> float | None:
    """Parse a numeric cell, tolerating thousands separators and stray units.
    Returns None for blanks so callers can map them to ABSENT rather than 0."""
    cleaned = re.sub(r"[^0-9.\-]", "", _text(raw))
    if cleaned in ("", "-", "."):
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _as_of(raw: object, fallback: date | None) -> date | None:
    """'Record Last Updated' is dd/mm/yyyy and 100% populated in the Q1 2026
    extract, so per-row freshness is real rather than a dataset-wide vintage
    (spec §11 requires surfacing staleness). Fallback covers future drift."""
    value = _text(raw)
    if not value:
        return fallback
    try:
        return datetime.strptime(value, "%d/%m/%Y").date()
    except ValueError:
        return fallback


def _subsidy(row: dict) -> tuple[str | None, Confidence]:
    """Derive the subsidy regime from populated columns only.

    Precedence cfd > roc > fit: a CfD is a binding offtake contract, so it
    outranks a legacy RO/FiT accreditation when a project records both.
    A blank in every column yields (None, ABSENT) -- never "merchant".
    """
    if _text(row.get(COL_CFD_CAPACITY)) or _text(row.get(COL_CFD_ROUND)):
        return "cfd", Confidence.MEDIUM
    if _text(row.get(COL_RO_BANDING)):
        return "roc", Confidence.MEDIUM
    if _text(row.get(COL_FIT_TARIFF)):
        return "fit", Confidence.MEDIUM
    return None, Confidence.ABSENT


def parse_repd_rows(
    rows: Iterable[dict],
    source: str,
    as_of_fallback: date | None,
) -> ParseResult:
    records: list[GenerationAssetRecord] = []
    skipped = 0
    for row in rows:
        raw_id = _text(row.get(COL_ID))
        easting = _num(row.get(COL_EASTING))
        northing = _num(row.get(COL_NORTHING))
        # 27 rows UK-wide carry no coordinates. A generation asset with no
        # location cannot be distance-gated, so it is dropped rather than
        # defaulted to (0, 0) -- which would sit off West Africa and pass a
        # naive radius test for nothing.
        if not raw_id or easting is None or northing is None:
            skipped += 1
            continue

        technology_raw = _text(row.get(COL_TECHNOLOGY))
        status_raw = _text(row.get(COL_STATUS))
        capacity = _num(row.get(COL_CAPACITY))
        subsidy_regime, subsidy_confidence = _subsidy(row)
        operator = _text(row.get(COL_OPERATOR))

        records.append(
            GenerationAssetRecord(
                id=f"repd:{raw_id}",
                site_name=_text(row.get(COL_SITE)) or raw_id,
                operator=operator or None,
                easting=easting,
                northing=northing,
                technology=TECHNOLOGY_MAP.get(technology_raw),
                technology_raw=technology_raw,
                status=STATUS_MAP.get(status_raw, _STATUS_UNMAPPED),
                status_raw=status_raw,
                capacity_mw=capacity,
                capacity_confidence=(
                    Confidence.MEDIUM if capacity is not None else Confidence.ABSENT
                ),
                subsidy_regime=subsidy_regime,
                subsidy_confidence=subsidy_confidence,
                source=source,
                as_of=_as_of(row.get(COL_UPDATED), as_of_fallback),
            )
        )
    return ParseResult(records=records, skipped=skipped)
