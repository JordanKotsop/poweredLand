"""Thin deterministic wrappers exposed to the skills layer. INVARIANT: no
country facts; everything is routed through the pack contract. The LLM never
computes numbers — it calls these."""
from __future__ import annotations

from dataclasses import asdict
from datetime import date
from typing import Any

from app.core import registry
from app.core.engine.power_strategy import select_package
from app.core.geo import lonlat_to_point
from app.core.models import Owner, Parcel, PowerPackage, Sourced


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


def power_options(country: str, lat: float, lon: float, target_mw: float) -> dict[str, Any]:
    """Grid nodes near a point + the cheapest firm power package, with provenance."""
    if target_mw <= 0:
        raise ValueError("target_mw must be positive")
    pack = registry.load(country)
    point = lonlat_to_point(lon, lat, pack.meta.working_crs)
    nodes = pack.grid(point)
    generation = pack.generation(point, radius_m=10_000.0)  # [] until Phase 3
    package = select_package(nodes, generation, pack.scoring, target_mw)
    return {
        "country": pack.meta.code,
        "target_mw": target_mw,
        "grid_capability": asdict(pack.capability.get("grid")),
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
        parcel_dicts.append(_parcel(p, owners, groups))

    return {
        "country": pack.meta.code,
        "land_capability": asdict(pack.capability.get("land")),
        "ownership_capability": asdict(pack.capability.get("ownership")),
        "multi_parcel_point": len(parcels) > 1,
        "parcels": parcel_dicts,
    }
