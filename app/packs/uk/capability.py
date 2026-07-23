"""UK CapabilityRegistry. Facts about UK data availability live here.

Every layer starts ABSENT; ingest tasks flip layers to available as they land.
"""
from app.core.models import Confidence
from app.core.pack import CapabilityRegistry, LayerCapability


def uk_capability() -> CapabilityRegistry:
    return CapabilityRegistry(
        layers={
            "land": LayerCapability(
                available=False, confidence=Confidence.ABSENT,
                licence="OGL", notes="Phase 2: HMLR INSPIRE / Registers of Scotland",
            ),
            "ownership": LayerCapability(
                available=False, confidence=Confidence.ABSENT,
                cost="CCOD ~GBP20k/yr; ~GBP3/title", notes="Phase 2: CCOD/OCOD + per-title",
            ),
            "grid": LayerCapability(
                available=False, confidence=Confidence.ABSENT,
                licence="open", notes="Phase 1: SSEN/SPEN ECR + capacity data",
            ),
            "queue": LayerCapability(
                available=False, confidence=Confidence.ABSENT,
                licence="public", notes="Phase 1: NESO connection registers",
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
