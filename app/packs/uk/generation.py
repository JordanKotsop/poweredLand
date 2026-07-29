"""UK generation layer: spatial query over ingested REPD data.

`offtake_availability` is derived here rather than stored, because it is a pure
function of `subsidy_regime` -- storing both would let them drift. The derivation
is LOW confidence: it is an inference on top of an inference, and it never gates
a power route (see app/packs/uk/sources.py::REPD_GENERATION on why).
"""
from __future__ import annotations

from shapely.geometry import Point as ShapelyPoint
from sqlalchemy import Engine, text

from app.core.models import Confidence, GenerationAsset, Sourced
from app.packs.uk.ingest.repd import STATUS_UNMAPPED

# Subsidy regime -> how available the output is for a private PPA.
#   cfd: output is sold at a strike price via the CfD counterparty, so it is
#        committed for the contract term.
#   fit: same practical effect via the FiT scheme.
#   roc: sold on merchant terms plus transferable certificates -- partly available.
_OFFTAKE_BY_REGIME = {
    "cfd": "committed",
    "fit": "committed",
    "roc": "partial",
}

_CURTAILMENT_ABSENT_SOURCE = (
    "curtailment overlay deferred to Phase 3b (no authoritative published "
    "constraint-zone dataset)"
)
_CONNECTION_POINT_ABSENT_SOURCE = "REPD carries no connection-point field"

_QUERY = text(
    """
    SELECT id, site_name, operator,
           ST_X(geom) AS easting, ST_Y(geom) AS northing,
           technology, technology_raw, status, status_raw,
           capacity_mw, capacity_confidence,
           subsidy_regime, subsidy_confidence,
           source, as_of,
           ST_Distance(geom, ST_SetSRID(ST_MakePoint(:x, :y), 27700)) AS dist_m
    FROM generation_assets
    WHERE ST_DWithin(geom, ST_SetSRID(ST_MakePoint(:x, :y), 27700), :radius)
    ORDER BY dist_m
    LIMIT :limit
    """
)


def _status(value: str, raw: str, source: str, as_of) -> Sourced[str]:
    # An unmapped REPD status (STATUS_UNMAPPED sentinel) is ABSENT, not a
    # confident value -- the same "never pass a raw fallback through as HIGH
    # confidence" rule the technology field already follows. The raw value
    # stays available in status_raw for debugging.
    if value == STATUS_UNMAPPED:
        return Sourced.absent(f"{source} (raw: {raw!r})")
    return Sourced(value, source, Confidence.HIGH, as_of=as_of)


def nearby_generation(
    engine: Engine, point: ShapelyPoint, radius_m: float, limit: int
) -> list[GenerationAsset]:
    with engine.connect() as conn:
        rows = conn.execute(
            _QUERY, {"x": point.x, "y": point.y, "radius": radius_m, "limit": limit}
        ).mappings().all()

    assets: list[GenerationAsset] = []
    for row in rows:
        source, as_of = row["source"], row["as_of"]

        capacity: Sourced[float]
        if row["capacity_mw"] is None:
            capacity = Sourced.absent(source)
        else:
            capacity = Sourced(
                value=row["capacity_mw"], source=source,
                confidence=Confidence(row["capacity_confidence"]),
                unit="MW", as_of=as_of,
            )

        # An unmapped or 'Unknown' REPD technology is ABSENT, not a guess; the
        # raw value stays available in technology_raw for debugging.
        technology: Sourced[str]
        if row["technology"] is None:
            technology = Sourced.absent(f"{source} (raw: {row['technology_raw']!r})")
        else:
            technology = Sourced(row["technology"], source, Confidence.HIGH, as_of=as_of)

        regime_value = row["subsidy_regime"]
        subsidy: Sourced[str]
        offtake: Sourced[str]
        if regime_value is None:
            # Blank means "not recorded", never "merchant" -- 91.3% of
            # operational wind/solar rows are blank.
            subsidy = Sourced.absent(source)
            offtake = Sourced.absent(
                f"{source} (no subsidy regime recorded; requires the Ofgem/LCCC "
                "register join deferred to Phase 3b)"
            )
        else:
            subsidy = Sourced(
                regime_value, source, Confidence(row["subsidy_confidence"]), as_of=as_of
            )
            offtake = Sourced(
                value=_OFFTAKE_BY_REGIME[regime_value],
                source=f"derived from subsidy regime {regime_value!r} ({source})",
                confidence=Confidence.LOW,
                as_of=as_of,
            )

        assets.append(
            GenerationAsset(
                id=row["id"],
                geometry=ShapelyPoint(row["easting"], row["northing"]),
                capacity_mw=capacity,
                technology=technology,
                status=_status(row["status"], row["status_raw"], source, as_of),
                offtake_availability=offtake,
                curtailment_signal=Sourced.absent(_CURTAILMENT_ABSENT_SOURCE),
                connection_point=Sourced.absent(_CONNECTION_POINT_ABSENT_SOURCE),
                subsidy_regime=subsidy,
                distance_m=Sourced(
                    row["dist_m"], "computed:postgis", Confidence.HIGH, unit="m"
                ),
            )
        )
    return assets
