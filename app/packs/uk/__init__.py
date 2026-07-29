"""UK country pack. First concrete implementation; Scotland first live region."""
from __future__ import annotations

from shapely.geometry import Point

from app.core.models import (
    ConnectionQueueEntry,
    ConstraintOverlay,
    FibreAsset,
    GenerationAsset,
    GridNode,
    Owner,
    Parcel,
)
from app.core.pack import PackMeta
from app.db.session import get_engine
from app.packs.uk.capability import uk_capability
from app.packs.uk.generation import nearby_generation
from app.packs.uk.grid import nearby_nodes
from app.packs.uk.land import parcels_at
from app.packs.uk.ownership import owners_for
from app.packs.uk.queue import entries_for_node
from app.packs.uk.scoring import uk_scoring_profile


class UKPack:
    meta = PackMeta(code="UK", name="United Kingdom", working_crs="EPSG:27700", currency="GBP")

    def __init__(self) -> None:
        self.capability = uk_capability()
        self.scoring = uk_scoring_profile()

    def land(self, point: Point) -> list[Parcel]:
        return parcels_at(get_engine(), point)

    def ownership(self, parcel: Parcel) -> list[Owner]:
        return owners_for(get_engine(), parcel)

    def grid(
        self, point: Point, radius_m: float | None = None, limit: int = 5
    ) -> list[GridNode]:
        # Radius resolved from the pack's own profile rather than a literal.
        # The CountryPack protocol declares grid(point) with no radius, so the
        # core never passes one -- a pack implementing the bare signature stays
        # conformant.
        if radius_m is None:
            radius_m = self.scoring.search_radii["grid"]
        return nearby_nodes(get_engine(), point, radius_m=radius_m, limit=limit)

    def queue(self, node: GridNode) -> list[ConnectionQueueEntry]:
        return entries_for_node(get_engine(), node)

    def generation(
        self, point: Point, radius_m: float, limit: int | None = None
    ) -> list[GenerationAsset]:
        if limit is None:
            limit = self.scoring.search_limits["generation"]
        return nearby_generation(get_engine(), point, radius_m=radius_m, limit=limit)

    def fibre(self, point: Point) -> list[FibreAsset]:
        return []

    def constraints(self, point: Point) -> list[ConstraintOverlay]:
        return []


def get_pack() -> UKPack:
    return UKPack()
