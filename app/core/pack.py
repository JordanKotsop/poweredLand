"""The CountryPack contract. INVARIANT: no country specifics allowed here.

Facts about a place live in a pack; logic lives in the core. Packs own ALL
normalisation (CRS, units, currency, language); the core only ever sees
canonical entities.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from shapely.geometry import Point

from app.core.models import (
    Confidence,
    ConnectionQueueEntry,
    ConstraintOverlay,
    FibreAsset,
    GenerationAsset,
    GridNode,
    Mode,
    Owner,
    Parcel,
)

LAYERS = ("land", "ownership", "grid", "queue", "generation", "fibre", "constraints")


@dataclass(frozen=True)
class PackMeta:
    code: str  # pack identifier
    name: str
    working_crs: str  # an EPSG code, set by the pack
    currency: str  # ISO 4217 code


@dataclass(frozen=True)
class LayerCapability:
    available: bool
    confidence: Confidence
    cadence: str | None = None
    licence: str | None = None
    cost: str | None = None
    notes: str | None = None


_ABSENT_CAPABILITY = LayerCapability(available=False, confidence=Confidence.ABSENT)


@dataclass
class CapabilityRegistry:
    """Per-layer availability/confidence. The engine reads this before scoring
    so it knows when it's guessing and never treats an absent layer as zero."""

    layers: dict[str, LayerCapability] = field(default_factory=dict)

    def get(self, layer: str) -> LayerCapability:
        return self.layers.get(layer, _ABSENT_CAPABILITY)


@dataclass(frozen=True)
class ModeProfile:
    """Weight/gate set for one search mode (greenfield or brownfield)."""

    weights: dict[str, float]  # e.g. {"power": 0.45, "land": 0.2, ...}
    gates: dict[str, object]  # hard vetoes with per-country thresholds


@dataclass(frozen=True)
class ScoringProfile:
    """ALL tunables live here, never in the engine."""

    modes: dict[Mode, ModeProfile]
    rtb_durations_months: dict[str, tuple[float, float]]  # workstream -> (low, high)
    power_routes: dict[str, dict]  # route name -> viability/economics config
    financing: dict[str, object]  # currency, exit-value comp basis, ...
    # Query radii per layer, in metres. Deliberately required (no default) so a
    # new pack cannot silently inherit another country's search distances.
    search_radii: dict[str, float]
    # Per-layer result caps. Required (no default) for the same reason as
    # search_radii: a new pack must not silently inherit another country's cap.
    search_limits: dict[str, int]


@runtime_checkable
class CountryPack(Protocol):
    meta: PackMeta
    capability: CapabilityRegistry
    scoring: ScoringProfile

    def land(self, point: Point) -> list[Parcel]: ...
    def ownership(self, parcel: Parcel) -> list[Owner]: ...
    def grid(self, point: Point) -> list[GridNode]: ...
    def queue(self, node: GridNode) -> list[ConnectionQueueEntry]: ...
    def generation(self, point: Point, radius_m: float) -> list[GenerationAsset]: ...
    def fibre(self, point: Point) -> list[FibreAsset]: ...
    def constraints(self, point: Point) -> list[ConstraintOverlay]: ...
