"""Power strategy: enumerate routes, apply the firmness gate, pick the cheapest
viable firm package. INVARIANT: pure, no country facts — all economics and
viability come from the ScoringProfile.

The firmness gate: intermittent generation (wind/solar) NEVER counts toward
secured_firm_mw on its own; it must be paired with a firming route.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.core.models import (
    Confidence,
    GenerationAsset,
    GridNode,
    PowerPackage,
    PowerRoute,
    Sourced,
)
from app.core.pack import ScoringProfile

# Which technologies cannot deliver firm power alone. This is physics and is
# therefore universal -- it decides whether a route needs a firming partner.
# Which technologies may host a private wire is a separate, commercial and
# country-specific question, answered by
# profile.power_routes["ppa_private_wire"]["eligible_technologies"].
INTERMITTENT_TECHNOLOGIES = frozenset({"onshore_wind", "offshore_wind", "solar", "wind"})

_CONF_ORDER = {
    Confidence.ABSENT: 0,
    Confidence.LOW: 1,
    Confidence.MEDIUM: 2,
    Confidence.HIGH: 3,
}


def combine_confidence(*confs: Confidence) -> Confidence:
    return min(confs, key=lambda c: _CONF_ORDER[c])


@dataclass(frozen=True)
class _Candidate:
    routes: tuple[PowerRoute, ...]
    firm_capacity_mw: float
    capacity_confidence: Confidence
    capacity_source: str
    total_cost: float


def _route_cfg(profile: ScoringProfile, kind: str) -> dict | None:
    cfg = profile.power_routes.get(kind)
    return cfg if cfg and cfg.get("viable") else None


def _grid_candidates(
    nodes: list[GridNode], profile: ScoringProfile, target_mw: float
) -> list[_Candidate]:
    cfg = _route_cfg(profile, "grid")
    if cfg is None:
        return []
    out: list[_Candidate] = []
    for n in nodes:
        hr = n.firm_headroom_mw
        if hr.is_absent or hr.value < target_mw:
            continue
        cost = target_mw * cfg["cost_per_mw"]
        route = PowerRoute(
            kind="grid",
            firm=True,
            capacity_mw=hr,
            est_cost=Sourced(cost, f"profile:grid @ {n.id}", Confidence.LOW),
            notes=f"headroom at {n.name} ({n.operator})",
        )
        out.append(
            _Candidate(
                routes=(route,),
                firm_capacity_mw=hr.value,
                capacity_confidence=hr.confidence,
                capacity_source=hr.source,
                total_cost=cost,
            )
        )
    return out


def _firmed_generation_candidates(
    assets: list[GenerationAsset], profile: ScoringProfile, target_mw: float
) -> list[_Candidate]:
    gen_cfg = _route_cfg(profile, "ppa_private_wire")
    firm_cfg = _route_cfg(profile, "bess_firming")
    if gen_cfg is None or firm_cfg is None:
        return []

    eligible = frozenset(gen_cfg["eligible_technologies"])
    max_wire_m = gen_cfg["max_private_wire_m"]
    cost_per_km = gen_cfg["cost_per_km_wire"]

    out: list[_Candidate] = []
    for a in assets:
        cap = a.capacity_mw
        tech = a.technology.value
        if cap.is_absent or tech not in eligible:
            continue
        # NOTE: this is currently a second exclusion gate, not a firming
        # switch. Only an intermittent technology can host a private wire
        # today, so a firm-but-eligible technology (e.g. biomass, gas) is
        # silently dropped here rather than given an unfirmed firm route.
        # The approved design instead wants INTERMITTENT_TECHNOLOGIES to
        # govern whether bess_firming is *attached* (conditional firming),
        # with a firm eligible technology getting its own firm route without
        # BESS. Implementing that is deferred to Phase 3b/4; the shipped
        # profile's eligible_technologies and INTERMITTENT_TECHNOLOGIES
        # currently overlap completely, so the gap is config-only reachable.
        if tech not in INTERMITTENT_TECHNOLOGIES:
            continue
        if a.status.value != "operational" or cap.value < target_mw:
            continue
        # Fail closed on an unknown distance: an asset we cannot locate cannot be
        # shown as a reachable power route.
        dist = a.distance_m
        if dist.is_absent or dist.value > max_wire_m:
            continue

        distance_km = dist.value / 1000.0
        wire_cost = distance_km * cost_per_km
        gen_cost = target_mw * gen_cfg["cost_per_mw"] + wire_cost
        firm_cost = target_mw * firm_cfg["cost_per_mw"]
        routes = (
            PowerRoute(
                kind="ppa_private_wire",
                firm=False,
                capacity_mw=cap,
                est_cost=Sourced(gen_cost, f"profile:ppa @ {a.id}", Confidence.LOW),
                notes=(
                    f"{tech} PPA/private wire from {a.id} "
                    f"({distance_km:.1f} km run)"
                ),
            ),
            PowerRoute(
                kind="bess_firming",
                firm=True,
                capacity_mw=Sourced(target_mw, "profile:bess_firming", Confidence.LOW, unit="MW"),
                est_cost=Sourced(firm_cost, "profile:bess_firming", Confidence.LOW),
                notes="firming for intermittent PPA route",
            ),
        )
        out.append(
            _Candidate(
                routes=routes,
                firm_capacity_mw=cap.value,
                capacity_confidence=combine_confidence(cap.confidence, Confidence.LOW),
                capacity_source=f"{cap.source} + profile:bess_firming",
                total_cost=gen_cost + firm_cost,
            )
        )
    return out


def _passes_firmness_gate(c: _Candidate) -> bool:
    return any(r.firm for r in c.routes)


def select_package(
    grid_nodes: list[GridNode],
    generation_assets: list[GenerationAsset],
    profile: ScoringProfile,
    target_mw: float,
) -> PowerPackage | None:
    candidates = _grid_candidates(grid_nodes, profile, target_mw)
    candidates += _firmed_generation_candidates(generation_assets, profile, target_mw)
    viable = [c for c in candidates if _passes_firmness_gate(c)]
    if not viable:
        return None
    best = min(viable, key=lambda c: c.total_cost)
    return PowerPackage(
        routes=best.routes,
        secured_firm_mw=Sourced(
            value=min(best.firm_capacity_mw, target_mw),
            source=best.capacity_source,
            confidence=best.capacity_confidence,
            unit="MW",
        ),
        est_total_cost=Sourced(
            value=best.total_cost,
            source="profile route economics (indicative)",
            confidence=Confidence.LOW,
        ),
    )
