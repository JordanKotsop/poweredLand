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
from app.core.models import PowerPackage, Sourced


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
