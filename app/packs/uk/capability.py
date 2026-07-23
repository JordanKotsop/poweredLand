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
                available=False, confidence=Confidence.ABSENT,
                cost="CCOD ~GBP20k/yr; ~GBP3/title", notes="Phase 2: CCOD/OCOD + per-title",
            ),
            "grid": LayerCapability(
                available=True, confidence=Confidence.MEDIUM,
                cadence="monthly", licence="open",
                notes="SSEN/SPEN capacity data; demand headroom patchy — MEDIUM when present",
            ),
            "queue": LayerCapability(
                available=True, confidence=Confidence.MEDIUM,
                cadence="per NESO publication", licence="public",
                notes="NESO register; deterministic site-name match only until Phase 2 resolve",
            ),
            "generation": LayerCapability(
                available=False, confidence=Confidence.ABSENT,
                licence="public", notes="Phase 3: REPD + registers",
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
