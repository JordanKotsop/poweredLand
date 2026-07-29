"""UK CapabilityRegistry. Facts about UK data availability live here.

Every layer starts ABSENT; ingest tasks flip layers to available as they land.
"""
from app.core.models import Confidence
from app.core.pack import CapabilityRegistry, LayerCapability


def uk_capability() -> CapabilityRegistry:
    return CapabilityRegistry(
        layers={
            "land": LayerCapability(
                available=True, confidence=Confidence.HIGH,
                licence="OGL", cadence="monthly",
                notes="HMLR INSPIRE Index Polygons (England & Wales) + Registers of "
                "Scotland Cadastral Parcels (Scotland)",
            ),
            "ownership": LayerCapability(
                available=True, confidence=Confidence.LOW,
                cost="CCOD/OCOD registration-gated; per-title lookups ~GBP3",
                notes="records ingested by title; parcel→title mapping sparse until "
                "licensed data — expect [] for unmapped parcels",
            ),
            "grid": LayerCapability(
                available=True, confidence=Confidence.MEDIUM,
                cadence="monthly", licence="open",
                notes="SSEN/SPEN capacity data; demand headroom patchy — MEDIUM when present",
            ),
            "queue": LayerCapability(
                available=True, confidence=Confidence.MEDIUM,
                cadence="per NESO publication", licence="public",
                notes="NESO register; deterministic site-name match only until the "
                "queue-matching rework (token-set matching + SPEN GSP/BSP node identity), "
                "scheduled pre-Phase 4",
            ),
            "generation": LayerCapability(
                available=True, confidence=Confidence.MEDIUM,
                cadence="quarterly", licence="OGL v3.0",
                notes="DESNZ REPD (all UK renewable/CHP projects >150kW). Location "
                "(coordinates) is >99% populated on operational wind/solar (27 rows "
                "UK-wide skipped for missing location); capacity, technology and "
                "status fill rates are not separately measured. Subsidy regime is "
                "present for only ~9% of "
                "operational wind/solar rows, so subsidy_regime and the "
                "offtake_availability derived from it are ABSENT for most assets and "
                "must never gate a power route; subsidy truth needs the Ofgem/LCCC "
                "register join deferred to Phase 3b. curtailment_signal and "
                "connection_point have no REPD source at all.",
            ),
            "fibre": LayerCapability(
                available=False, confidence=Confidence.ABSENT,
                licence="OGL",
                notes="Coverage proxy only (Ofcom); no open route geometry — LOW even when available",
            ),
            "constraints": LayerCapability(
                available=False, confidence=Confidence.ABSENT,
                notes="Phase 4: EA/NRW/SEPA flood, water, planning designations",
            ),
        }
    )
