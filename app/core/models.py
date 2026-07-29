"""Canonical data model. INVARIANT: no country specifics allowed here.

Every data-derived value is a ``Sourced[T]`` carrying provenance. A missing
layer degrades to ``Confidence.ABSENT`` — never a silent zero.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Generic, TypeVar

from shapely.geometry.base import BaseGeometry

T = TypeVar("T")


class Confidence(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    ABSENT = "absent"


class Mode(str, Enum):
    GREENFIELD = "greenfield"
    BROWNFIELD = "brownfield"


@dataclass(frozen=True)
class Sourced(Generic[T]):
    """A value that always carries where it came from and how much to trust it."""

    value: T | None
    source: str  # e.g. "<dataset name> <vintage>", set by the pack
    confidence: Confidence
    unit: str | None = None
    as_of: date | None = None

    @classmethod
    def absent(cls, source: str = "unavailable") -> "Sourced[T]":
        return cls(value=None, source=source, confidence=Confidence.ABSENT)

    @property
    def is_absent(self) -> bool:
        return self.value is None or self.confidence is Confidence.ABSENT


@dataclass
class Parcel:
    id: str
    geometry: BaseGeometry
    area_m2: Sourced[float]
    tenure: Sourced[str]
    current_use: Sourced[str]
    title_count: Sourced[int]
    developable_area_m2: Sourced[float]
    mode: Mode


@dataclass
class Owner:
    name: Sourced[str]
    entity_type: Sourced[str]
    resolved_group: Sourced[str]
    contactability: Sourced[str]


@dataclass
class GridNode:
    id: str
    name: str
    operator: str
    geometry: BaseGeometry
    voltage_kv: Sourced[float]
    firm_headroom_mw: Sourced[float]
    distance_m: Sourced[float]


@dataclass
class ConnectionQueueEntry:
    id: str
    project_name: Sourced[str]
    connection_site: Sourced[str]
    capacity_mw: Sourced[float]
    status: Sourced[str]
    offer_date: Sourced[date]
    reform_status: Sourced[str]


@dataclass
class GenerationAsset:
    id: str
    geometry: BaseGeometry
    capacity_mw: Sourced[float]
    technology: Sourced[str]  # "wind" | "solar" | "gas" | "bess" | ...
    status: Sourced[str]  # "operational" | "pipeline" | ...
    offtake_availability: Sourced[str]
    curtailment_signal: Sourced[str]
    connection_point: Sourced[str]
    subsidy_regime: Sourced[str]  # pack-defined vocabulary, e.g. national subsidy scheme or "merchant"
    # Distance from the queried point, computed by the pack. Mirrors
    # GridNode.distance_m. Private-wire economics are dominated by wire length,
    # so the engine gates and prices on this rather than treating every asset in
    # the query radius as equally connectable.
    distance_m: Sourced[float]


@dataclass
class FibreAsset:
    kind: Sourced[str]  # "route" | "pop" | "ixp"
    distance_m: Sourced[float]
    diverse_path_count: Sourced[int]
    carrier_count: Sourced[int]


class ConstraintKind(str, Enum):
    FLOOD = "flood"
    ECOLOGY = "ecology"
    PLANNING = "planning"
    WATER = "water"
    DESIGNATION = "designation"
    ACCESS = "access"
    CONTAMINATION = "contamination"


@dataclass
class ConstraintOverlay:
    kind: ConstraintKind
    severity: Sourced[str]
    geometry: BaseGeometry | None
    source: str
    notes: str | None = None


@dataclass(frozen=True)
class PowerRoute:
    kind: str  # "grid" | "gas" | "bess_firming" | "ppa_private_wire" | "smr" | ...
    firm: bool
    capacity_mw: Sourced[float]
    est_cost: Sourced[float]
    notes: str = ""


@dataclass(frozen=True)
class PowerPackage:
    routes: tuple[PowerRoute, ...]
    secured_firm_mw: Sourced[float]
    est_total_cost: Sourced[float]
