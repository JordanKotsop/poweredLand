"""Thin deterministic wrappers exposed to the skills layer. INVARIANT: no
country facts; everything is routed through the pack contract. The LLM never
computes numbers — it calls these."""
from __future__ import annotations

from dataclasses import asdict, replace
from datetime import date
from typing import Any

from app.core import registry
from app.core.engine.power_strategy import select_package
from app.core.geo import lonlat_to_point
from app.core.models import GenerationAsset, Owner, Parcel, PowerPackage, Sourced


def _sourced(s: Sourced) -> dict[str, Any]:
    return {
        "value": s.value,
        "unit": s.unit,
        "source": s.source,
        "as_of": s.as_of.isoformat() if isinstance(s.as_of, date) else None,
        "confidence": s.confidence.value,
    }


def _package(pkg: PowerPackage | None) -> dict[str, Any] | None:
    if pkg is None:
        return None
    return {
        "routes": [
            {
                "kind": r.kind,
                "firm": r.firm,
                "capacity_mw": _sourced(r.capacity_mw),
                "est_cost": _sourced(r.est_cost),
                "notes": r.notes,
            }
            for r in pkg.routes
        ],
        "secured_firm_mw": _sourced(pkg.secured_firm_mw),
        "est_total_cost": _sourced(pkg.est_total_cost),
    }


def _generation_asset(a: GenerationAsset) -> dict[str, Any]:
    return {
        "id": a.id,
        "technology": _sourced(a.technology),
        "status": _sourced(a.status),
        "capacity_mw": _sourced(a.capacity_mw),
        "distance_m": _sourced(a.distance_m),
        "subsidy_regime": _sourced(a.subsidy_regime),
        "offtake_availability": _sourced(a.offtake_availability),
        "curtailment_signal": _sourced(a.curtailment_signal),
        "connection_point": _sourced(a.connection_point),
    }


def power_options(country: str, lat: float, lon: float, target_mw: float) -> dict[str, Any]:
    """Grid nodes and real REPD generation assets near a point, plus the
    cheapest firm power package (grid, or PPA/private-wire + BESS firming),
    all with provenance. `generation_truncated` signals when the generation
    layer's result cap (`pack.scoring.search_limits["generation"]`) was
    reached, so the caller knows the generation list may be incomplete."""
    if target_mw <= 0:
        raise ValueError("target_mw must be positive")
    pack = registry.load(country)
    point = lonlat_to_point(lon, lat, pack.meta.working_crs)
    nodes = pack.grid(point)
    generation = pack.generation(point, radius_m=pack.scoring.search_radii["generation"])
    package = select_package(nodes, generation, pack.scoring, target_mw)
    return {
        "country": pack.meta.code,
        "target_mw": target_mw,
        "grid_capability": asdict(pack.capability.get("grid")),
        "generation_capability": asdict(pack.capability.get("generation")),
        "nodes": [
            {
                "id": n.id,
                "name": n.name,
                "operator": n.operator,
                "voltage_kv": _sourced(n.voltage_kv),
                "firm_headroom_mw": _sourced(n.firm_headroom_mw),
                "distance_m": _sourced(n.distance_m),
            }
            for n in nodes
        ],
        "generation": [_generation_asset(a) for a in generation],
        # Never let a cap truncate silently: if the layer returned exactly its cap,
        # the caller must know the list may be incomplete.
        "generation_truncated": len(generation) >= pack.scoring.search_limits["generation"],
        "package": _package(package),
    }


def _owner(o: Owner) -> dict[str, Any]:
    return {
        "name": _sourced(o.name),
        "entity_type": _sourced(o.entity_type),
        "resolved_group": _sourced(o.resolved_group),
        "contactability": _sourced(o.contactability),
    }


def _parcel(p: Parcel, owners: list[Owner], groups: list[Any]) -> dict[str, Any]:
    return {
        "id": p.id,
        "area_m2": _sourced(p.area_m2),
        "tenure": _sourced(p.tenure),
        "title_count": _sourced(p.title_count),
        "current_use": _sourced(p.current_use),
        "developable_area_m2": _sourced(p.developable_area_m2),
        "mode": p.mode.value,
        "owners": [_owner(o) for o in owners],
        "resolved_groups": [
            {
                "group_name": g.group_name,
                "members": list(g.members),
                "confidence": g.confidence.value,
                "rationale": g.rationale,
            }
            for g in groups
        ],
    }


def _fill_resolved_groups(owners: list[Owner], groups: list[Any]) -> list[Owner]:
    """Stamp each owner with the resolved group containing its name.

    `owners_for` cannot do this -- resolution happens at the tool layer with an
    injected resolver -- so without this the field is permanently ABSENT. An
    owner in no group keeps its ABSENT value rather than inventing a singleton;
    confidence is the resolver's own, never upgraded.
    """
    by_member: dict[str, Any] = {}
    for g in groups:
        for member in g.members:
            by_member[member] = g

    filled: list[Owner] = []
    for o in owners:
        group = by_member.get(o.name.value) if o.name.value else None
        if group is None:
            filled.append(o)
            continue
        filled.append(
            replace(
                o,
                resolved_group=Sourced(
                    value=group.group_name,
                    source="app.query.resolve entity resolution (LLM)",
                    confidence=group.confidence,
                ),
            )
        )
    return filled


def land_ownership(country: str, lat: float, lon: float, resolver: Any = None) -> dict[str, Any]:
    """Parcel(s) at a point + ownership, with beneficial-owner clustering when
    a `resolver` (duck-typed: `.resolve(names) -> [ResolvedGroup-like]`) is
    given. `resolver=None` degrades gracefully: owners still serialise, groups
    are simply `[]`. Keeps this module LLM-free -- no `anthropic`/`app.query`
    import here; the resolver is always passed in by the caller."""
    pack = registry.load(country)
    point = lonlat_to_point(lon, lat, pack.meta.working_crs)
    parcels = pack.land(point)

    parcel_dicts = []
    for p in parcels:
        owners = pack.ownership(p)
        names = [o.name.value for o in owners if o.name.value]
        groups = resolver.resolve(names) if resolver is not None and names else []
        parcel_dicts.append(_parcel(p, _fill_resolved_groups(owners, groups), groups))

    return {
        "country": pack.meta.code,
        "land_capability": asdict(pack.capability.get("land")),
        "ownership_capability": asdict(pack.capability.get("ownership")),
        "multi_parcel_point": len(parcels) > 1,
        "parcels": parcel_dicts,
    }
