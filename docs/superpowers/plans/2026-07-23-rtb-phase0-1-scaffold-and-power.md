# RTB Site Tool — Phase 0 (Scaffold) + Phase 1 (Power) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stand up the geography-pluggable core (canonical models, CountryPack contract, registry, UK pack skeleton) and deliver Phase 1: given a point in SSEN/SPEN territory, return nearby grid nodes with headroom and a firm-power package with `secured_firm_mw`, all provenance-tagged.

**Architecture:** Stable core (`app/core/`) that never contains country facts; swappable country packs (`app/packs/`) that own all normalisation; a deterministic engine of pure, unit-tested functions. Phase 1 wires the UK pack's grid + queue layers (SSEN/SPEN/NESO data into PostGIS) into `power_strategy.py` with the firmness gate.

**Tech Stack:** Python 3.12, FastAPI (later), PostgreSQL 16 + PostGIS, SQLAlchemy (raw SQL via `text()`), Alembic, Shapely, pyproj, pytest, docker-compose.

**Source spec:** `rtb-site-tool-build-spec.md` (repo root). Read §5–§8 and §10 Phases 0–1 before starting.

## Global Constraints

- **Core purity:** nothing under `app/core/` may mention a country, a data portal, a currency, or a jurisdiction threshold. Facts live in packs; logic lives in core.
- **Provenance discipline:** every data-derived value is a `Sourced[T]` carrying `source`, `as_of`, `confidence`. No engine output presents a number without provenance.
- **Never a silent zero:** a missing/blank value becomes `Confidence.ABSENT`, never `0`.
- **Determinism:** engine modules are pure functions over canonical entities + a `ScoringProfile`; every one has unit tests with fixtures. No LLM calls anywhere in this plan.
- **Python:** `>=3.12`. **UK working CRS:** `EPSG:27700`. **UK currency:** `GBP`.
- **Firmness gate:** intermittent generation (wind/solar) never counts toward `secured_firm_mw` unless paired with a firming source (grid import, BESS, gas).
- **Data endpoints:** never hardcode a portal URL from the spec without verifying it resolves at build time; pin verified URLs + retrieval date in `app/packs/uk/sources.py`.
- **Secrets:** via env only (`.env`, never committed). `.env.example` documents every variable.
- **Tests:** `pytest` unit tests run by default; DB-dependent tests carry `@pytest.mark.db` and are excluded by default (`addopts = "-m 'not db'"`), run with `pytest -m db` against the docker-compose PostGIS.
- **Commits:** conventional-commit style (`feat:`, `test:`, `chore:`), one commit per task minimum.

## Naming contract (used across tasks — do not drift)

| Thing | Name |
|---|---|
| Provenance wrapper | `Sourced[T]`, `Confidence` (HIGH/MEDIUM/LOW/ABSENT), `Sourced.absent(source)` |
| Pack contract | `CountryPack`, `PackMeta`, `LayerCapability`, `CapabilityRegistry`, `ModeProfile`, `ScoringProfile` |
| Registry | `app.core.registry.load(code) -> CountryPack`, raises `UnknownPackError` |
| UK pack | `app.packs.uk.UKPack`, module-level `get_pack()` |
| Ingest records | `GridNodeRecord`, `QueueRecord`, `ColumnMap`, `ParseResult(records, skipped)` |
| Engine | `power_strategy.select_package(...) -> PowerPackage | None`, `PowerRoute`, `PowerPackage` |
| Tool wrapper | `app.core.tools.power_options(country, lat, lon, target_mw) -> dict` |
| Geo helper | `app.core.geo.lonlat_to_point(lon, lat, crs) -> shapely.Point` |
| DB engine | `app.db.session.get_engine()` (reads `DATABASE_URL`) |

---

# Phase 0 — Scaffold

### Task 1: Repo scaffold, PostGIS compose, CI

**Files:**
- Create: `.gitignore`, `README.md`, `pyproject.toml`, `docker-compose.yml`, `.env.example`, `.github/workflows/ci.yml`, `tests/test_smoke.py`, `app/__init__.py`, `app/core/__init__.py`, `app/core/engine/__init__.py`, `app/packs/__init__.py`, `app/db/__init__.py`, `tests/__init__.py`

**Interfaces:**
- Produces: an installable package `rtb-site-tool` (import root `app`), a running PostGIS on `localhost:5432` (user/pass/db all `rtb`), pytest configured with the `db` marker excluded by default.

- [ ] **Step 1: Init repo**

```bash
cd /Users/jpkot/claudeCode/sideProjects/poweredLand
git init
```

- [ ] **Step 2: Write `.gitignore`**

```gitignore
__pycache__/
*.pyc
.venv/
venv/
.env
.pytest_cache/
.ruff_cache/
*.egg-info/
dist/
.DS_Store
```

- [ ] **Step 3: Write `pyproject.toml`**

```toml
[project]
name = "rtb-site-tool"
version = "0.1.0"
description = "Finds land parcels worth acquiring to develop to Ready-to-Build for data centres."
requires-python = ">=3.12"
dependencies = [
    "sqlalchemy>=2.0",
    "psycopg[binary]>=3.1",
    "alembic>=1.13",
    "shapely>=2.0",
    "pyproj>=3.6",
    "httpx>=0.27",
]

[project.optional-dependencies]
dev = ["pytest>=8", "ruff>=0.4"]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["app"]

[tool.pytest.ini_options]
markers = ["db: requires the docker-compose PostGIS instance (run: pytest -m db)"]
addopts = "-m 'not db'"

[tool.ruff]
line-length = 100
target-version = "py312"
```

(FastAPI/uvicorn/geopandas/anthropic are deferred to the phases that need them — YAGNI.)

- [ ] **Step 4: Write `docker-compose.yml`**

```yaml
services:
  db:
    image: postgis/postgis:16-3.4
    environment:
      POSTGRES_USER: rtb
      POSTGRES_PASSWORD: rtb
      POSTGRES_DB: rtb
    ports:
      - "5432:5432"
    volumes:
      - pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U rtb -d rtb"]
      interval: 5s
      timeout: 3s
      retries: 10

volumes:
  pgdata:
```

(Spec §4 mentions api + worker services; they're added in Phase 6 when there's an API to run. Phase 0 acceptance only requires working PostGIS.)

- [ ] **Step 5: Write `.env.example`**

```bash
# Local PostGIS from docker-compose
DATABASE_URL=postgresql+psycopg://rtb:rtb@localhost:5432/rtb
# Anthropic API (used from Phase 2 onward for entity resolution / judgment)
ANTHROPIC_API_KEY=
```

- [ ] **Step 6: Write `README.md`**

```markdown
# RTB Site Sourcing Tool

Finds land parcels worth acquiring to develop to Ready-to-Build (RTB) for data
centres, quantifies cost/time to RTB, flags blockers, and produces a bankable
per-site credit pack. Geography-pluggable: stable core + swappable country
packs. UK first; Scotland first live region.

Spec: `rtb-site-tool-build-spec.md`.

## Quickstart

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
docker-compose up -d db
pytest            # unit tests (no DB needed)
```
```

- [ ] **Step 7: Create package skeleton + smoke test**

Create empty `__init__.py` files: `app/__init__.py`, `app/core/__init__.py`, `app/core/engine/__init__.py`, `app/packs/__init__.py`, `app/db/__init__.py`, `tests/__init__.py`.

`tests/test_smoke.py`:

```python
def test_app_imports():
    import app  # noqa: F401
```

- [ ] **Step 8: Write `.github/workflows/ci.yml`**

```yaml
name: ci
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install -e ".[dev]"
      - run: ruff check .
      - run: pytest -q
```

- [ ] **Step 9: Verify everything runs**

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -q
```
Expected: `1 passed`.

```bash
docker-compose up -d db && sleep 8
docker-compose exec db psql -U rtb -d rtb -c "SELECT postgis_version();"
```
Expected: a PostGIS version string (e.g. `3.4 ...`).

- [ ] **Step 10: Commit**

```bash
git add -A
git commit -m "chore: scaffold repo, PostGIS compose, pytest + CI"
```

---

### Task 2: Canonical data model (`app/core/models.py`)

**Files:**
- Create: `app/core/models.py`
- Test: `tests/core/test_models.py` (+ empty `tests/core/__init__.py`)

**Interfaces:**
- Produces: `Confidence`, `Mode`, `Sourced[T]` (fields `value, source, confidence, unit=None, as_of=None`; classmethod `Sourced.absent(source: str = "unavailable")`; property `is_absent`), and entities `Parcel`, `Owner`, `GridNode`, `ConnectionQueueEntry`, `GenerationAsset`, `FibreAsset`, `ConstraintOverlay`, `ConstraintKind`. (`Site`, `PowerRoute`, `PowerPackage` are added later: `PowerRoute`/`PowerPackage` in Task 11, `Site` in the Phase 5 plan when its components exist.)

- [ ] **Step 1: Write the failing tests** — `tests/core/test_models.py`:

```python
from datetime import date

from app.core.models import Confidence, GridNode, Sourced


def test_sourced_absent_helper():
    s = Sourced.absent("HMLR INSPIRE")
    assert s.value is None
    assert s.confidence is Confidence.ABSENT
    assert s.is_absent


def test_sourced_carries_provenance():
    s = Sourced(
        value=12.5,
        source="SSEN ECR 2026-06",
        confidence=Confidence.MEDIUM,
        unit="MW",
        as_of=date(2026, 6, 1),
    )
    assert s.value == 12.5
    assert s.unit == "MW"
    assert not s.is_absent


def test_sourced_none_value_is_absent():
    s = Sourced(value=None, source="SSEN ECR", confidence=Confidence.MEDIUM)
    assert s.is_absent


def test_grid_node_holds_sourced_fields():
    from shapely.geometry import Point

    node = GridNode(
        id="ssen:test-1",
        name="Test GSP",
        operator="SSEN",
        geometry=Point(385000, 801000),
        voltage_kv=Sourced(33.0, "SSEN ECR", Confidence.HIGH, unit="kV"),
        firm_headroom_mw=Sourced.absent("SSEN ECR"),
        distance_m=Sourced(1200.0, "computed", Confidence.HIGH, unit="m"),
    )
    assert node.firm_headroom_mw.is_absent
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/core/test_models.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.models'`

- [ ] **Step 3: Implement `app/core/models.py`**

```python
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
    source: str  # e.g. "HMLR INSPIRE 2026-06"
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
    subsidy_regime: Sourced[str]  # "CfD" | "ROC" | "merchant"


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
```

- [ ] **Step 4: Run tests to verify pass**

Run: `pytest tests/core/test_models.py -v`
Expected: 4 PASS

- [ ] **Step 5: Commit**

```bash
git add app/core/models.py tests/core/
git commit -m "feat: canonical data model with Sourced provenance wrapper"
```

---

### Task 3: Country-pack contract (`app/core/pack.py`)

**Files:**
- Create: `app/core/pack.py`
- Test: `tests/core/test_pack.py`

**Interfaces:**
- Consumes: `Confidence`, `Mode`, entities from `app.core.models` (Task 2).
- Produces: `PackMeta(code, name, working_crs, currency)`, `LayerCapability(available, confidence, cadence=None, licence=None, cost=None, notes=None)`, `CapabilityRegistry(layers: dict).get(layer) -> LayerCapability` (unknown layer → absent capability), `ModeProfile(weights, gates)`, `ScoringProfile(modes, rtb_durations_months, power_routes, financing)`, `LAYERS` tuple, and the `@runtime_checkable` `CountryPack` Protocol with the seven layer methods.

- [ ] **Step 1: Write the failing tests** — `tests/core/test_pack.py`:

```python
from app.core.models import Confidence
from app.core.pack import LAYERS, CapabilityRegistry, LayerCapability


def test_capability_registry_defaults_unknown_layer_to_absent():
    reg = CapabilityRegistry()
    cap = reg.get("fibre")
    assert cap.available is False
    assert cap.confidence is Confidence.ABSENT


def test_capability_registry_returns_registered_layer():
    reg = CapabilityRegistry(
        layers={"grid": LayerCapability(available=True, confidence=Confidence.MEDIUM)}
    )
    assert reg.get("grid").available is True


def test_canonical_layer_names():
    assert LAYERS == (
        "land", "ownership", "grid", "queue", "generation", "fibre", "constraints",
    )
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/core/test_pack.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.pack'`

- [ ] **Step 3: Implement `app/core/pack.py`**

```python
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
    code: str  # ISO-ish country code, e.g. "UK"
    name: str
    working_crs: str  # e.g. "EPSG:27700"
    currency: str  # ISO 4217, e.g. "GBP"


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
```

(Spec §6 lists an optional `overlays: list[Overlay]` attribute — the `Overlay` type is introduced in the Phase 3 plan with the first concrete overlays, AIGZ/curtailment. Adding it now would be an untested stub.)

- [ ] **Step 4: Run tests to verify pass**

Run: `pytest tests/core/test_pack.py -v`
Expected: 3 PASS

- [ ] **Step 5: Commit**

```bash
git add app/core/pack.py tests/core/test_pack.py
git commit -m "feat: CountryPack contract, CapabilityRegistry, ScoringProfile"
```

---

### Task 4: Pack registry (`app/core/registry.py`)

**Files:**
- Create: `app/core/registry.py`
- Test: `tests/core/test_registry.py`

**Interfaces:**
- Consumes: `CountryPack` Protocol (Task 3).
- Produces: `load(code: str) -> CountryPack` (case-insensitive), `UnknownPackError(KeyError)`. Registry maps `"UK" -> "app.packs.uk"`; each pack module must expose `get_pack() -> CountryPack`. (PL/US entries are added by the Phase 7 plan when the stubs exist.)

- [ ] **Step 1: Write the failing tests** — `tests/core/test_registry.py`:

```python
import pytest

from app.core import registry
from app.core.registry import UnknownPackError


def test_load_unknown_code_raises():
    with pytest.raises(UnknownPackError):
        registry.load("XX")
```

(Loading the real UK pack — including case-insensitivity — is tested in Task 5's `tests/packs/test_uk_skeleton.py`, once the pack exists. Task 4 stays green on its own.)

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/core/test_registry.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.core.registry'`

- [ ] **Step 3: Implement `app/core/registry.py`**

```python
"""Pack discovery/loading by country code. INVARIANT: knows module paths only,
never country facts."""
from __future__ import annotations

from importlib import import_module

from app.core.pack import CountryPack

_PACK_MODULES: dict[str, str] = {
    "UK": "app.packs.uk",
    # "PL" and "US" stubs are registered in Phase 7.
}


class UnknownPackError(KeyError):
    pass


def load(code: str) -> CountryPack:
    module_path = _PACK_MODULES.get(code.upper())
    if module_path is None:
        raise UnknownPackError(f"No country pack registered for {code!r}")
    module = import_module(module_path)
    pack = module.get_pack()
    if not isinstance(pack, CountryPack):
        raise TypeError(f"{module_path}.get_pack() does not satisfy CountryPack")
    return pack
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/core/test_registry.py -v`
Expected: 1 PASS

- [ ] **Step 5: Commit**

```bash
git add app/core/registry.py tests/core/test_registry.py
git commit -m "feat: country-pack registry with loader"
```

---

### Task 5: UK pack skeleton (`app/packs/uk/`)

**Files:**
- Create: `app/packs/uk/__init__.py`, `app/packs/uk/capability.py`, `app/packs/uk/scoring.py`, `app/packs/base.py` (empty for now — shared pack helpers land when two packs need one)
- Test: `tests/packs/test_uk_skeleton.py` (+ `tests/packs/__init__.py`)

**Interfaces:**
- Consumes: `PackMeta`, `CapabilityRegistry`, `ScoringProfile`, `ModeProfile`, `Mode`, `Confidence` (Tasks 2–3).
- Produces: `UKPack` class + `get_pack()` in `app.packs.uk`; `app.packs.uk.capability.uk_capability() -> CapabilityRegistry`; `app.packs.uk.scoring.uk_scoring_profile() -> ScoringProfile`. All seven layer methods return `[]` (replaced layer-by-layer in later tasks).

- [ ] **Step 1: Write the failing tests** — `tests/packs/test_uk_skeleton.py`:

```python
from shapely.geometry import Point

from app.core import registry
from app.core.models import Confidence, Mode
from app.core.pack import LAYERS


def test_registry_loads_uk_pack_case_insensitively():
    for code in ("UK", "uk"):
        pack = registry.load(code)
        assert pack.meta.code == "UK"
        assert pack.meta.working_crs == "EPSG:27700"
        assert pack.meta.currency == "GBP"


def test_uk_capability_covers_all_layers():
    pack = registry.load("UK")
    for layer in LAYERS:
        assert layer in pack.capability.layers, f"missing capability entry: {layer}"


def test_uk_skeleton_layers_return_empty_not_error():
    pack = registry.load("UK")
    p = Point(385000, 801000)  # arbitrary BNG point
    assert pack.land(p) == []
    assert pack.grid(p) == []
    assert pack.generation(p, radius_m=10_000) == []
    assert pack.fibre(p) == []
    assert pack.constraints(p) == []


def test_uk_scoring_has_both_modes_and_power_dominant_weights():
    pack = registry.load("UK")
    for mode in (Mode.GREENFIELD, Mode.BROWNFIELD):
        weights = pack.scoring.modes[mode].weights
        assert weights["power"] == max(weights.values())
    assert pack.scoring.financing["currency"] == "GBP"
    assert "grid_offer" in pack.scoring.rtb_durations_months
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/packs/test_uk_skeleton.py -v`
Expected: FAIL — `UnknownPackError` is not raised but `ModuleNotFoundError: No module named 'app.packs.uk'` via registry.

- [ ] **Step 3: Implement `app/packs/uk/capability.py`**

```python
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
```

- [ ] **Step 4: Implement `app/packs/uk/scoring.py`**

```python
"""UK ScoringProfile. All UK tunables live here, never in the engine.

Cost figures are indicative config defaults, LOW-confidence, for route ranking
only — flagged for owner calibration against real comps (spec §12).
"""
from app.core.models import Mode
from app.core.pack import ModeProfile, ScoringProfile


def uk_scoring_profile() -> ScoringProfile:
    return ScoringProfile(
        modes={
            Mode.GREENFIELD: ModeProfile(
                weights={"power": 0.45, "land": 0.20, "constraints": 0.25, "fibre": 0.10},
                gates={"no_firm_power_route": True, "green_belt": True},
            ),
            Mode.BROWNFIELD: ModeProfile(
                weights={"power": 0.45, "land": 0.25, "constraints": 0.20, "fibre": 0.10},
                gates={"no_firm_power_route": True, "prohibitive_contamination": True},
            ),
        },
        rtb_durations_months={
            "grid_offer": (12.0, 24.0),  # usual critical path
            "planning": (12.0, 24.0),
            "ecology": (6.0, 18.0),  # surveys season-locked Apr-Sep
            "land_assembly": (3.0, 12.0),
            "water_consent": (3.0, 9.0),
        },
        power_routes={
            "grid": {"viable": True, "firm": True, "cost_per_mw": 500_000},
            "gas": {"viable": True, "firm": True, "cost_per_mw": 700_000,
                    "notes": "bridge only; carbon/consent drag"},
            "bess_firming": {"viable": True, "firm": True, "cost_per_mw": 400_000,
                             "notes": "firming add-on for intermittent routes"},
            "ppa_private_wire": {"viable": True, "firm": False, "cost_per_mw": 350_000,
                                 "notes": "strong in Scotland; intermittent — needs firming"},
            "smr": {"viable": False, "firm": True, "notes": "future-only"},
        },
        financing={
            "currency": "GBP",
            "exit_basis": "gbp_per_mw_powered_land",  # configurable; see spec §12
        },
    )
```

- [ ] **Step 5: Implement `app/packs/uk/__init__.py`**

```python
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
from app.packs.uk.capability import uk_capability
from app.packs.uk.scoring import uk_scoring_profile


class UKPack:
    meta = PackMeta(code="UK", name="United Kingdom", working_crs="EPSG:27700", currency="GBP")

    def __init__(self) -> None:
        self.capability = uk_capability()
        self.scoring = uk_scoring_profile()

    def land(self, point: Point) -> list[Parcel]:
        return []

    def ownership(self, parcel: Parcel) -> list[Owner]:
        return []

    def grid(self, point: Point) -> list[GridNode]:
        return []

    def queue(self, node: GridNode) -> list[ConnectionQueueEntry]:
        return []

    def generation(self, point: Point, radius_m: float) -> list[GenerationAsset]:
        return []

    def fibre(self, point: Point) -> list[FibreAsset]:
        return []

    def constraints(self, point: Point) -> list[ConstraintOverlay]:
        return []


def get_pack() -> UKPack:
    return UKPack()
```

Also create empty `app/packs/base.py` with just the module docstring:

```python
"""Helpers shared by country packs (NOT core logic). Populated when a second
pack needs something the UK pack already has."""
```

- [ ] **Step 6: Run the full suite**

Run: `pytest -q`
Expected: ALL PASS.

**Phase 0 acceptance check** (spec §10): `docker-compose up` gives working PostGIS ✅ (Task 1); `registry.load("UK")` returns a pack ✅; models + contract import cleanly ✅; CI runs pytest ✅.

- [ ] **Step 7: Commit**

```bash
git add app/packs/ tests/packs/
git commit -m "feat: UK pack skeleton with capability registry and scoring profile"
```

---

# Phase 1 — Power first

### Task 6: Resolve + pin UK power data sources, capture fixtures

External portals change; the spec forbids trusting any URL without verifying it resolves **now**. This task is research + pinning, and it produces the fixture files every later parse test uses.

**Files:**
- Create: `app/packs/uk/sources.py`, `tests/fixtures/uk/ssen_grid_sample.csv`, `tests/fixtures/uk/spen_grid_sample.csv`, `tests/fixtures/uk/neso_queue_sample.csv`
- Test: `tests/packs/test_uk_sources.py`

**Interfaces:**
- Produces: `SourceRef` dataclass and module constants `SSEN_GRID`, `SPEN_GRID`, `NESO_QUEUE` in `app.packs.uk.sources`, each with a **verified** `url`, `dataset` name, `licence`, `retrieved` date (the actual date you verified it), and `notes`. Fixture CSVs are real downloaded extracts trimmed to ≤25 data rows **with the original header row preserved** — Task 8/10 column maps are read off these headers.

- [ ] **Step 1: Locate and verify the SSEN dataset.** Search for SSEN's open data portal and its network-capacity / embedded-capacity-register dataset (historically `data.ssen.co.uk`, ENA Open Networks format). Verify the concrete CSV export URL responds:

```bash
curl -sIL "<candidate-url>" | head -5
```
Expected: `HTTP/2 200` (or a redirect chain ending in 200) with a CSV-ish content type. If the portal requires an export API pattern (e.g. Opendatasoft `/api/explore/v2.1/catalog/datasets/<id>/exports/csv`), pin that.

- [ ] **Step 2: Locate and verify the SPEN dataset** (historically `spenergynetworks.opendatasoft.com`). Same verification as Step 1. SPEN's Scottish licence area (SP Distribution) is the one we care about.

- [ ] **Step 3: Locate and verify the NESO connections register** (historically the NESO Data Portal, TEC Register dataset — CSV resource on a CKAN-style portal). Same verification.

- [ ] **Step 4: Download extracts and trim to fixtures**

```bash
mkdir -p tests/fixtures/uk
curl -sL "<ssen-url>" -o /tmp/ssen_full.csv && head -26 /tmp/ssen_full.csv > tests/fixtures/uk/ssen_grid_sample.csv
curl -sL "<spen-url>" -o /tmp/spen_full.csv && head -26 /tmp/spen_full.csv > tests/fixtures/uk/spen_grid_sample.csv
curl -sL "<neso-url>" -o /tmp/neso_full.csv && head -26 /tmp/neso_full.csv > tests/fixtures/uk/neso_queue_sample.csv
```

Inspect each fixture's header row and confirm it contains, in some form: a site name/identifier, coordinates (lat/long or easting/northing), voltage, and a demand-headroom / capacity field (SSEN/SPEN); project name, connection site, capacity MW, status (NESO). If a source has no demand-headroom column, keep the closest capacity field and note it in `SourceRef.notes` — the parser maps blank/missing headroom to ABSENT, never zero.

- [ ] **Step 5: Write the failing test** — `tests/packs/test_uk_sources.py`:

```python
import csv
from pathlib import Path

from app.packs.uk import sources

FIXTURES = Path("tests/fixtures/uk")


def test_all_sources_pinned_with_provenance():
    for ref in (sources.SSEN_GRID, sources.SPEN_GRID, sources.NESO_QUEUE):
        assert ref.url.startswith("http")
        assert ref.retrieved is not None
        assert ref.licence


def test_fixtures_exist_and_parse_as_csv():
    for name in ("ssen_grid_sample.csv", "spen_grid_sample.csv", "neso_queue_sample.csv"):
        path = FIXTURES / name
        assert path.exists(), f"missing fixture {name}"
        with path.open() as f:
            rows = list(csv.DictReader(f))
        assert len(rows) >= 3, f"fixture {name} too small"
```

Run: `pytest tests/packs/test_uk_sources.py -v` → FAIL (`No module named 'app.packs.uk.sources'`).

- [ ] **Step 6: Implement `app/packs/uk/sources.py`** (fill the real verified values — the strings below show the shape, the URLs must be the ones you verified in Steps 1–3):

```python
"""Pinned UK data-source endpoints. Every URL here was verified to resolve on
the ``retrieved`` date. If an ingest job starts failing, re-resolve the portal
endpoint and update the pin + retrieved date."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class SourceRef:
    key: str
    dataset: str
    url: str
    licence: str
    retrieved: date
    notes: str = ""


SSEN_GRID = SourceRef(
    key="ssen_grid",
    dataset="<exact dataset name as shown on the portal>",
    url="<verified CSV export URL>",
    licence="<licence stated on the portal, e.g. OGL-3.0 / CC-BY>",
    retrieved=date(2026, 7, 23),  # the ACTUAL date you verified it
    notes="<coordinate columns + headroom column names observed in the fixture>",
)

SPEN_GRID = SourceRef(
    key="spen_grid",
    dataset="<exact dataset name>",
    url="<verified CSV export URL>",
    licence="<...>",
    retrieved=date(2026, 7, 23),
    notes="<...>",
)

NESO_QUEUE = SourceRef(
    key="neso_queue",
    dataset="<exact dataset name, e.g. TEC Register>",
    url="<verified CSV resource URL>",
    licence="<...>",
    retrieved=date(2026, 7, 23),
    notes="<...>",
)
```

- [ ] **Step 7: Run tests to verify pass**

Run: `pytest tests/packs/test_uk_sources.py -v`
Expected: 2 PASS

- [ ] **Step 8: Commit**

```bash
git add app/packs/uk/sources.py tests/fixtures/uk/ tests/packs/test_uk_sources.py
git commit -m "feat: pin verified SSEN/SPEN/NESO source endpoints with fixtures"
```

---

### Task 7: DB bootstrap — Alembic + `grid_nodes` + `connection_queue`

**Files:**
- Create: `app/db/session.py`, `alembic.ini`, `app/db/migrations/` (alembic scaffold), `app/db/migrations/versions/<rev>_grid_and_queue.py`
- Test: `tests/db/test_schema.py` (+ `tests/db/__init__.py`), `tests/conftest.py`

**Interfaces:**
- Produces: `app.db.session.get_engine() -> sqlalchemy.Engine` (reads `DATABASE_URL`, default `postgresql+psycopg://rtb:rtb@localhost:5432/rtb`); tables `grid_nodes` and `connection_queue` (schema below); pytest fixture `db_engine` in `tests/conftest.py` (marked usage: `@pytest.mark.db`).

- [ ] **Step 1: Implement `app/db/session.py`**

```python
from __future__ import annotations

import os

from sqlalchemy import Engine, create_engine

_DEFAULT_URL = "postgresql+psycopg://rtb:rtb@localhost:5432/rtb"


def get_engine() -> Engine:
    return create_engine(os.environ.get("DATABASE_URL", _DEFAULT_URL))
```

- [ ] **Step 2: Scaffold alembic**

```bash
alembic init app/db/migrations
```

Edit `alembic.ini`: set `script_location = app/db/migrations` (leave `sqlalchemy.url` blank). Edit `app/db/migrations/env.py` to read the URL from env — replace the `config.get_main_option("sqlalchemy.url")` usage:

```python
import os
config.set_main_option(
    "sqlalchemy.url",
    os.environ.get("DATABASE_URL", "postgresql+psycopg://rtb:rtb@localhost:5432/rtb"),
)
```

- [ ] **Step 3: Write the migration**

```bash
alembic revision -m "grid nodes and connection queue"
```

Fill the generated file's `upgrade()`/`downgrade()`:

```python
from alembic import op

def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    op.execute(
        """
        CREATE TABLE grid_nodes (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            operator TEXT NOT NULL,
            geom geometry(Point, 27700) NOT NULL,
            voltage_kv DOUBLE PRECISION,
            firm_headroom_mw DOUBLE PRECISION,
            headroom_confidence TEXT NOT NULL,
            source TEXT NOT NULL,
            as_of DATE,
            ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX grid_nodes_geom_idx ON grid_nodes USING GIST (geom)")
    op.execute(
        """
        CREATE TABLE connection_queue (
            id TEXT PRIMARY KEY,
            project_name TEXT,
            connection_site TEXT,
            connection_site_norm TEXT,
            capacity_mw DOUBLE PRECISION,
            status TEXT,
            offer_date DATE,
            reform_status TEXT,
            source TEXT NOT NULL,
            as_of DATE,
            ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX connection_queue_site_idx ON connection_queue (connection_site_norm)")


def downgrade() -> None:
    op.execute("DROP TABLE connection_queue")
    op.execute("DROP TABLE grid_nodes")
```

- [ ] **Step 4: Write `tests/conftest.py` and the failing DB test**

`tests/conftest.py`:

```python
import pytest

from app.db.session import get_engine


@pytest.fixture
def db_engine():
    return get_engine()
```

`tests/db/test_schema.py`:

```python
import pytest
from sqlalchemy import text


@pytest.mark.db
def test_grid_and_queue_tables_exist(db_engine):
    with db_engine.connect() as conn:
        for table in ("grid_nodes", "connection_queue"):
            ok = conn.execute(
                text("SELECT to_regclass(:t) IS NOT NULL"), {"t": table}
            ).scalar()
            assert ok, f"table {table} missing — run: alembic upgrade head"
```

- [ ] **Step 5: Apply and verify**

```bash
docker-compose up -d db
alembic upgrade head
pytest -m db tests/db -v
```
Expected: 1 PASS. Also `pytest -q` (unit suite) still passes and does NOT touch the DB.

- [ ] **Step 6: Commit**

```bash
git add alembic.ini app/db/ tests/conftest.py tests/db/
git commit -m "feat: alembic bootstrap with grid_nodes and connection_queue tables"
```

---

### Task 8: Grid ingest parsers (pure) — SSEN + SPEN → `GridNodeRecord`

**Files:**
- Create: `app/packs/uk/ingest/__init__.py`, `app/packs/uk/ingest/grid.py`
- Test: `tests/packs/test_grid_parse.py`

**Interfaces:**
- Consumes: fixture CSVs + `SourceRef`s from Task 6; `Confidence` from Task 2.
- Produces (in `app.packs.uk.ingest.grid`):
  - `ColumnMap(id, name, voltage_kv, headroom_mw, lat=None, lon=None, easting=None, northing=None)` — column-name mapping for one portal's CSV.
  - `GridNodeRecord(id, name, operator, easting, northing, voltage_kv: float | None, firm_headroom_mw: float | None, headroom_confidence: Confidence, source: str, as_of: date | None)`
  - `ParseResult(records: list[GridNodeRecord], skipped: int)`
  - `parse_grid_rows(rows: Iterable[dict], cmap: ColumnMap, operator: str, source: str, as_of: date | None) -> ParseResult`
  - `SSEN_COLUMNS: ColumnMap`, `SPEN_COLUMNS: ColumnMap` — filled from the **actual fixture headers** captured in Task 6. The fixture-driven tests below fail if the maps are wrong, so a bad guess cannot survive.

- [ ] **Step 1: Write the failing tests** — `tests/packs/test_grid_parse.py`:

```python
import csv
from datetime import date
from pathlib import Path

from app.core.models import Confidence
from app.packs.uk import sources
from app.packs.uk.ingest.grid import (
    SPEN_COLUMNS,
    SSEN_COLUMNS,
    ColumnMap,
    parse_grid_rows,
)

FIXTURES = Path("tests/fixtures/uk")

# Synthetic rows exercise the parse logic independent of portal schemas.
SYNTH_MAP = ColumnMap(
    id="site_id", name="site_name", voltage_kv="voltage",
    headroom_mw="demand_headroom", lat="latitude", lon="longitude",
)


def synth_row(**overrides):
    row = {
        "site_id": "S1", "site_name": "Testtown GSP", "voltage": "33",
        "demand_headroom": "12.5", "latitude": "57.15", "longitude": "-2.1",
    }
    row.update(overrides)
    return row


def test_parses_valid_row_with_latlon_transformed_to_bng():
    result = parse_grid_rows([synth_row()], SYNTH_MAP, "SSEN", "test", date(2026, 7, 1))
    assert result.skipped == 0
    rec = result.records[0]
    assert rec.operator == "SSEN"
    assert rec.firm_headroom_mw == 12.5
    assert rec.headroom_confidence is Confidence.MEDIUM
    # Aberdeen-ish lat/lon must land in plausible BNG range
    assert 350_000 < rec.easting < 450_000
    assert 780_000 < rec.northing < 850_000


def test_blank_headroom_is_absent_not_zero():
    result = parse_grid_rows(
        [synth_row(demand_headroom="")], SYNTH_MAP, "SSEN", "test", None
    )
    rec = result.records[0]
    assert rec.firm_headroom_mw is None
    assert rec.headroom_confidence is Confidence.ABSENT


def test_row_without_coordinates_is_skipped_and_counted():
    result = parse_grid_rows(
        [synth_row(latitude="", longitude=""), synth_row()],
        SYNTH_MAP, "SSEN", "test", None,
    )
    assert result.skipped == 1
    assert len(result.records) == 1


def test_voltage_with_kv_suffix_parses():
    result = parse_grid_rows([synth_row(voltage="33kV")], SYNTH_MAP, "SSEN", "test", None)
    assert result.records[0].voltage_kv == 33.0


def test_ids_are_operator_prefixed_and_unique_per_operator():
    result = parse_grid_rows([synth_row()], SYNTH_MAP, "SSEN", "test", None)
    assert result.records[0].id.startswith("ssen:")


def _parse_fixture(name, cmap, operator, ref):
    with (FIXTURES / name).open() as f:
        rows = list(csv.DictReader(f))
    return parse_grid_rows(rows, cmap, operator, ref.dataset, ref.retrieved)


def test_ssen_fixture_parses_with_pinned_columns():
    result = _parse_fixture("ssen_grid_sample.csv", SSEN_COLUMNS, "SSEN", sources.SSEN_GRID)
    assert len(result.records) >= 1
    assert all(r.easting and r.northing for r in result.records)


def test_spen_fixture_parses_with_pinned_columns():
    result = _parse_fixture("spen_grid_sample.csv", SPEN_COLUMNS, "SPEN", sources.SPEN_GRID)
    assert len(result.records) >= 1
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/packs/test_grid_parse.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.packs.uk.ingest'`

- [ ] **Step 3: Implement `app/packs/uk/ingest/grid.py`**

```python
"""Parse SSEN/SPEN capacity CSVs into GridNodeRecords. Pure — no I/O, no DB.

Column maps are pinned against the fixture headers captured in
tests/fixtures/uk/. If a portal reshuffles its schema, the fixture tests break
loudly instead of the ingest silently mis-mapping.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Iterable

from pyproj import Transformer

from app.core.models import Confidence

_TO_BNG = Transformer.from_crs("EPSG:4326", "EPSG:27700", always_xy=True)


@dataclass(frozen=True)
class ColumnMap:
    id: str
    name: str
    voltage_kv: str | None
    headroom_mw: str | None
    lat: str | None = None
    lon: str | None = None
    easting: str | None = None
    northing: str | None = None


@dataclass(frozen=True)
class GridNodeRecord:
    id: str
    name: str
    operator: str
    easting: float
    northing: float
    voltage_kv: float | None
    firm_headroom_mw: float | None
    headroom_confidence: Confidence
    source: str
    as_of: date | None


@dataclass(frozen=True)
class ParseResult:
    records: list[GridNodeRecord]
    skipped: int


def _num(raw: str | None) -> float | None:
    if raw is None:
        return None
    cleaned = re.sub(r"[^0-9.\-]", "", str(raw))
    if cleaned in ("", "-", "."):
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _coords(row: dict, cmap: ColumnMap) -> tuple[float, float] | None:
    if cmap.easting and cmap.northing:
        e, n = _num(row.get(cmap.easting)), _num(row.get(cmap.northing))
        if e is not None and n is not None:
            return e, n
    if cmap.lat and cmap.lon:
        lat, lon = _num(row.get(cmap.lat)), _num(row.get(cmap.lon))
        if lat is not None and lon is not None:
            x, y = _TO_BNG.transform(lon, lat)
            return x, y
    return None


def _slug(raw: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")


def parse_grid_rows(
    rows: Iterable[dict],
    cmap: ColumnMap,
    operator: str,
    source: str,
    as_of: date | None,
) -> ParseResult:
    records: list[GridNodeRecord] = []
    skipped = 0
    for row in rows:
        coords = _coords(row, cmap)
        raw_id = (row.get(cmap.id) or "").strip()
        name = (row.get(cmap.name) or "").strip()
        if coords is None or not (raw_id or name):
            skipped += 1
            continue
        headroom = _num(row.get(cmap.headroom_mw)) if cmap.headroom_mw else None
        records.append(
            GridNodeRecord(
                id=f"{operator.lower()}:{_slug(raw_id or name)}",
                name=name or raw_id,
                operator=operator,
                easting=coords[0],
                northing=coords[1],
                voltage_kv=_num(row.get(cmap.voltage_kv)) if cmap.voltage_kv else None,
                firm_headroom_mw=headroom,
                # Demand headroom is patchy across DNOs (spec §8.1): MEDIUM when
                # present, ABSENT when blank — never zero.
                headroom_confidence=Confidence.MEDIUM if headroom is not None else Confidence.ABSENT,
                source=source,
                as_of=as_of,
            )
        )
    return ParseResult(records=records, skipped=skipped)


# Pinned against tests/fixtures/uk/*.csv headers (Task 6). Update these from the
# actual fixture header row — the fixture tests fail on a wrong mapping.
SSEN_COLUMNS = ColumnMap(
    id="<fixture header for site id>",
    name="<fixture header for site name>",
    voltage_kv="<fixture header for voltage>",
    headroom_mw="<fixture header for demand headroom>",
    lat="<fixture header for latitude, if lat/lon>",
    lon="<fixture header for longitude, if lat/lon>",
    # or easting=/northing= if the portal publishes BNG coordinates
)

SPEN_COLUMNS = ColumnMap(
    id="<...>",
    name="<...>",
    voltage_kv="<...>",
    headroom_mw="<...>",
    lat="<...>",
    lon="<...>",
)
```

Fill `SSEN_COLUMNS`/`SPEN_COLUMNS` by reading the first line of each fixture:

```bash
head -1 tests/fixtures/uk/ssen_grid_sample.csv
head -1 tests/fixtures/uk/spen_grid_sample.csv
```

- [ ] **Step 4: Run tests to verify pass**

Run: `pytest tests/packs/test_grid_parse.py -v`
Expected: 7 PASS. If a fixture test fails, the column map doesn't match the real data — fix the map (or, if the portal genuinely lacks a field, set that map entry to `None` and note it in the `SourceRef.notes`).

- [ ] **Step 5: Commit**

```bash
git add app/packs/uk/ingest/ tests/packs/test_grid_parse.py
git commit -m "feat: SSEN/SPEN grid CSV parsers with provenance-aware headroom"
```

---

### Task 9: Grid load job + `UKPack.grid()` spatial query

**Files:**
- Create: `app/packs/uk/ingest/load_grid.py`, `app/packs/uk/grid.py`
- Modify: `app/packs/uk/__init__.py` (wire `grid()`, flip `grid` capability), `app/packs/uk/capability.py`
- Test: `tests/packs/test_uk_grid_db.py` (all `@pytest.mark.db`)

**Interfaces:**
- Consumes: `GridNodeRecord`, `parse_grid_rows`, column maps (Task 8); `get_engine` (Task 7); `SourceRef`s (Task 6).
- Produces:
  - `app.packs.uk.ingest.load_grid.load_records(engine, records: list[GridNodeRecord]) -> int` (upsert; returns row count) and a CLI `python -m app.packs.uk.ingest.load_grid <ssen|spen> <csv-path>`.
  - `app.packs.uk.grid.nearby_nodes(engine, point: Point, radius_m: float, limit: int) -> list[GridNode]`.
  - `UKPack.grid(point, radius_m=20_000.0, limit=5)` now returns real `GridNode`s; `uk_capability()` marks `grid` `available=True, confidence=Confidence.MEDIUM`.

- [ ] **Step 1: Write the failing DB tests** — `tests/packs/test_uk_grid_db.py`:

```python
from datetime import date

import pytest
from shapely.geometry import Point
from sqlalchemy import text

from app.core import registry
from app.core.models import Confidence
from app.packs.uk.ingest.grid import GridNodeRecord
from app.packs.uk.ingest.load_grid import load_records


def rec(id_, easting, northing, headroom, conf=Confidence.MEDIUM):
    return GridNodeRecord(
        id=id_, name=id_, operator="SSEN", easting=easting, northing=northing,
        voltage_kv=33.0, firm_headroom_mw=headroom, headroom_confidence=conf,
        source="test-src", as_of=date(2026, 7, 1),
    )


@pytest.fixture
def seeded(db_engine):
    with db_engine.begin() as conn:
        conn.execute(text("DELETE FROM grid_nodes"))
    load_records(db_engine, [
        rec("ssen:near", 385_000, 801_000, 40.0),
        rec("ssen:far", 386_000, 802_000, 10.0),
        rec("ssen:absent", 385_500, 801_500, None, Confidence.ABSENT),
        rec("ssen:out-of-range", 500_000, 200_000, 99.0),
    ])
    return db_engine


@pytest.mark.db
def test_load_is_idempotent(seeded):
    n = load_records(seeded, [rec("ssen:near", 385_000, 801_000, 45.0)])
    assert n == 1
    with seeded.connect() as conn:
        hr = conn.execute(
            text("SELECT firm_headroom_mw FROM grid_nodes WHERE id='ssen:near'")
        ).scalar()
    assert hr == 45.0


@pytest.mark.db
def test_uk_pack_grid_returns_provenance_tagged_nodes_by_distance(seeded):
    pack = registry.load("UK")
    nodes = pack.grid(Point(385_000, 801_000))
    ids = [n.id for n in nodes]
    assert ids[0] == "ssen:near"
    assert "ssen:out-of-range" not in ids  # beyond 20km radius
    near = nodes[0]
    assert near.firm_headroom_mw.value == 40.0
    assert near.firm_headroom_mw.source == "test-src"
    assert near.firm_headroom_mw.confidence is Confidence.MEDIUM
    assert near.distance_m.value == pytest.approx(0.0, abs=1.0)


@pytest.mark.db
def test_absent_headroom_survives_round_trip(seeded):
    pack = registry.load("UK")
    nodes = pack.grid(Point(385_500, 801_500))
    absent = next(n for n in nodes if n.id == "ssen:absent")
    assert absent.firm_headroom_mw.is_absent
```

Run: `pytest -m db tests/packs/test_uk_grid_db.py -v` → FAIL (`No module named 'app.packs.uk.ingest.load_grid'`).

- [ ] **Step 2: Implement `app/packs/uk/ingest/load_grid.py`**

```python
"""Load GridNodeRecords into PostGIS. CLI: python -m app.packs.uk.ingest.load_grid ssen path.csv"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

from sqlalchemy import Engine, text

from app.db.session import get_engine
from app.packs.uk import sources
from app.packs.uk.ingest.grid import (
    SPEN_COLUMNS,
    SSEN_COLUMNS,
    GridNodeRecord,
    parse_grid_rows,
)

_UPSERT = text(
    """
    INSERT INTO grid_nodes
        (id, name, operator, geom, voltage_kv, firm_headroom_mw,
         headroom_confidence, source, as_of)
    VALUES
        (:id, :name, :operator,
         ST_SetSRID(ST_MakePoint(:easting, :northing), 27700),
         :voltage_kv, :firm_headroom_mw, :headroom_confidence, :source, :as_of)
    ON CONFLICT (id) DO UPDATE SET
        name = EXCLUDED.name,
        geom = EXCLUDED.geom,
        voltage_kv = EXCLUDED.voltage_kv,
        firm_headroom_mw = EXCLUDED.firm_headroom_mw,
        headroom_confidence = EXCLUDED.headroom_confidence,
        source = EXCLUDED.source,
        as_of = EXCLUDED.as_of,
        ingested_at = now()
    """
)


def load_records(engine: Engine, records: list[GridNodeRecord]) -> int:
    with engine.begin() as conn:
        for r in records:
            conn.execute(
                _UPSERT,
                {
                    "id": r.id, "name": r.name, "operator": r.operator,
                    "easting": r.easting, "northing": r.northing,
                    "voltage_kv": r.voltage_kv, "firm_headroom_mw": r.firm_headroom_mw,
                    "headroom_confidence": r.headroom_confidence.value,
                    "source": r.source, "as_of": r.as_of,
                },
            )
    return len(records)


_OPERATORS = {
    "ssen": (SSEN_COLUMNS, "SSEN", sources.SSEN_GRID),
    "spen": (SPEN_COLUMNS, "SPEN", sources.SPEN_GRID),
}


def main(argv: list[str]) -> int:
    operator_key, csv_path = argv[0].lower(), Path(argv[1])
    cmap, operator, ref = _OPERATORS[operator_key]
    with csv_path.open() as f:
        result = parse_grid_rows(csv.DictReader(f), cmap, operator, ref.dataset, ref.retrieved)
    n = load_records(get_engine(), result.records)
    print(f"loaded {n} nodes ({result.skipped} rows skipped) from {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
```

- [ ] **Step 3: Implement `app/packs/uk/grid.py`**

```python
"""UK grid layer: spatial query over ingested DNO capacity data."""
from __future__ import annotations

from shapely.geometry import Point as ShapelyPoint
from sqlalchemy import Engine, text

from app.core.models import Confidence, GridNode, Sourced

_QUERY = text(
    """
    SELECT id, name, operator,
           ST_X(geom) AS easting, ST_Y(geom) AS northing,
           voltage_kv, firm_headroom_mw, headroom_confidence, source, as_of,
           ST_Distance(geom, ST_SetSRID(ST_MakePoint(:x, :y), 27700)) AS dist_m
    FROM grid_nodes
    WHERE ST_DWithin(geom, ST_SetSRID(ST_MakePoint(:x, :y), 27700), :radius)
    ORDER BY dist_m
    LIMIT :limit
    """
)


def nearby_nodes(
    engine: Engine, point: ShapelyPoint, radius_m: float, limit: int
) -> list[GridNode]:
    with engine.connect() as conn:
        rows = conn.execute(
            _QUERY, {"x": point.x, "y": point.y, "radius": radius_m, "limit": limit}
        ).mappings().all()
    nodes: list[GridNode] = []
    for row in rows:
        headroom: Sourced[float]
        if row["firm_headroom_mw"] is None:
            headroom = Sourced.absent(row["source"])
        else:
            headroom = Sourced(
                value=row["firm_headroom_mw"], source=row["source"],
                confidence=Confidence(row["headroom_confidence"]),
                unit="MW", as_of=row["as_of"],
            )
        voltage = (
            Sourced.absent(row["source"])
            if row["voltage_kv"] is None
            else Sourced(row["voltage_kv"], row["source"], Confidence.HIGH,
                         unit="kV", as_of=row["as_of"])
        )
        nodes.append(
            GridNode(
                id=row["id"], name=row["name"], operator=row["operator"],
                geometry=ShapelyPoint(row["easting"], row["northing"]),
                voltage_kv=voltage,
                firm_headroom_mw=headroom,
                distance_m=Sourced(row["dist_m"], "computed:postgis", Confidence.HIGH, unit="m"),
            )
        )
    return nodes
```

- [ ] **Step 4: Wire into `UKPack`** — modify `app/packs/uk/__init__.py`:

```python
from app.db.session import get_engine
from app.packs.uk.grid import nearby_nodes

    # replace the stub method on UKPack:
    def grid(
        self, point: Point, radius_m: float = 20_000.0, limit: int = 5
    ) -> list[GridNode]:
        return nearby_nodes(get_engine(), point, radius_m=radius_m, limit=limit)
```

And in `app/packs/uk/capability.py` flip the grid layer:

```python
"grid": LayerCapability(
    available=True, confidence=Confidence.MEDIUM,
    cadence="monthly", licence="open",
    notes="SSEN/SPEN capacity data; demand headroom patchy — MEDIUM when present",
),
```

- [ ] **Step 5: Run all tests**

```bash
docker-compose up -d db && alembic upgrade head
pytest -m db tests/packs/test_uk_grid_db.py -v   # expected: 3 PASS
pytest -q                                        # unit suite still green, no DB
```

- [ ] **Step 6: Load the real fixtures end-to-end (sanity, not a test)**

```bash
python -m app.packs.uk.ingest.load_grid ssen tests/fixtures/uk/ssen_grid_sample.csv
python -m app.packs.uk.ingest.load_grid spen tests/fixtures/uk/spen_grid_sample.csv
```
Expected: `loaded N nodes (...) from ...` with N ≥ 1 for each.

- [ ] **Step 7: Commit**

```bash
git add app/packs/uk/ tests/packs/test_uk_grid_db.py
git commit -m "feat: grid ingest load job and UKPack.grid spatial query"
```

---

### Task 10: NESO queue — parser, load job, `UKPack.queue()`

**Files:**
- Create: `app/packs/uk/ingest/queue.py`, `app/packs/uk/ingest/load_queue.py`, `app/packs/uk/queue.py`
- Modify: `app/packs/uk/__init__.py` (wire `queue()`), `app/packs/uk/capability.py` (flip `queue` layer)
- Test: `tests/packs/test_queue_parse.py` (pure), `tests/packs/test_uk_queue_db.py` (`@pytest.mark.db`)

**Interfaces:**
- Consumes: `neso_queue_sample.csv` + `sources.NESO_QUEUE` (Task 6); `get_engine` (Task 7); `GridNode` (Task 2).
- Produces (in `app.packs.uk.ingest.queue`):
  - `QueueColumnMap(id, project_name, connection_site, capacity_mw, status, offer_date=None, reform_status=None)`
  - `QueueRecord(id, project_name, connection_site, capacity_mw: float | None, status, offer_date: date | None, reform_status: str | None, source, as_of)`
  - `parse_queue_rows(rows, cmap, source, as_of) -> ParseResult` (reuses `ParseResult` shape: `records`, `skipped`)
  - `NESO_COLUMNS: QueueColumnMap` pinned from the fixture header
  - `normalise_site_name(name: str) -> str` — uppercase, strip punctuation, drop generic suffixes (`SUBSTATION`, `GSP`, `S/S`, `132KV`, `275KV`, `400KV`, `33KV`, `11KV`)
- Produces (in `app.packs.uk.queue`): `entries_for_node(engine, node: GridNode) -> list[ConnectionQueueEntry]` — matches on normalised site-name containment either direction. Deterministic only; LLM-based entity matching is explicitly out of scope until the Phase 2 resolve work exists.
- `UKPack.queue(node)` returns real entries; `queue` capability flips to `available=True, confidence=Confidence.MEDIUM`.

- [ ] **Step 1: Write the failing pure tests** — `tests/packs/test_queue_parse.py`:

```python
import csv
from pathlib import Path

from app.packs.uk import sources
from app.packs.uk.ingest.queue import (
    NESO_COLUMNS,
    QueueColumnMap,
    normalise_site_name,
    parse_queue_rows,
)

FIXTURES = Path("tests/fixtures/uk")

SYNTH_MAP = QueueColumnMap(
    id="ref", project_name="project", connection_site="site",
    capacity_mw="mw", status="status", offer_date="offer",
)


def synth_row(**overrides):
    row = {"ref": "Q1", "project": "Big Wind", "site": "Testtown 275kV Substation",
           "mw": "120", "status": "Scoping", "offer": "2025-11-01"}
    row.update(overrides)
    return row


def test_normalise_strips_voltage_and_substation_suffixes():
    assert normalise_site_name("Testtown 275kV Substation") == "TESTTOWN"
    assert normalise_site_name("testtown gsp") == "TESTTOWN"


def test_parses_valid_row():
    result = parse_queue_rows([synth_row()], SYNTH_MAP, "test", None)
    rec = result.records[0]
    assert rec.capacity_mw == 120.0
    assert rec.connection_site == "Testtown 275kV Substation"


def test_row_without_site_or_project_is_skipped():
    result = parse_queue_rows([synth_row(site="", project="")], SYNTH_MAP, "test", None)
    assert result.skipped == 1 and result.records == []


def test_neso_fixture_parses_with_pinned_columns():
    with (FIXTURES / "neso_queue_sample.csv").open() as f:
        rows = list(csv.DictReader(f))
    result = parse_queue_rows(rows, NESO_COLUMNS, sources.NESO_QUEUE.dataset,
                              sources.NESO_QUEUE.retrieved)
    assert len(result.records) >= 1
```

Run: `pytest tests/packs/test_queue_parse.py -v` → FAIL (module missing).

- [ ] **Step 2: Implement `app/packs/uk/ingest/queue.py`**

```python
"""Parse NESO connection-register CSVs into QueueRecords. Pure — no I/O."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Iterable

_GENERIC_SUFFIXES = re.compile(
    r"\b(SUBSTATION|S/S|GSP|BSP|\d+\s*KV)\b", flags=re.IGNORECASE
)


def normalise_site_name(name: str) -> str:
    cleaned = _GENERIC_SUFFIXES.sub(" ", name.upper())
    cleaned = re.sub(r"[^A-Z0-9 ]", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


@dataclass(frozen=True)
class QueueColumnMap:
    id: str
    project_name: str
    connection_site: str
    capacity_mw: str
    status: str
    offer_date: str | None = None
    reform_status: str | None = None


@dataclass(frozen=True)
class QueueRecord:
    id: str
    project_name: str
    connection_site: str
    capacity_mw: float | None
    status: str | None
    offer_date: date | None
    reform_status: str | None
    source: str
    as_of: date | None


@dataclass(frozen=True)
class ParseResult:
    records: list[QueueRecord]
    skipped: int


def _num(raw: str | None) -> float | None:
    if raw is None:
        return None
    cleaned = re.sub(r"[^0-9.\-]", "", str(raw))
    if cleaned in ("", "-", "."):
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _date(raw: str | None) -> date | None:
    if not raw:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%b-%Y", "%d %B %Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except ValueError:
            continue
    return None


def parse_queue_rows(
    rows: Iterable[dict], cmap: QueueColumnMap, source: str, as_of: date | None
) -> ParseResult:
    records: list[QueueRecord] = []
    skipped = 0
    for i, row in enumerate(rows):
        project = (row.get(cmap.project_name) or "").strip()
        site = (row.get(cmap.connection_site) or "").strip()
        if not project and not site:
            skipped += 1
            continue
        raw_id = (row.get(cmap.id) or "").strip() or f"{project}-{site}-{i}"
        records.append(
            QueueRecord(
                id=f"neso:{re.sub(r'[^a-z0-9]+', '-', raw_id.lower()).strip('-')}",
                project_name=project,
                connection_site=site,
                capacity_mw=_num(row.get(cmap.capacity_mw)),
                status=(row.get(cmap.status) or "").strip() or None,
                offer_date=_date(row.get(cmap.offer_date)) if cmap.offer_date else None,
                reform_status=(row.get(cmap.reform_status) or "").strip() or None
                if cmap.reform_status else None,
                source=source,
                as_of=as_of,
            )
        )
    return ParseResult(records=records, skipped=skipped)


# Pinned from tests/fixtures/uk/neso_queue_sample.csv header (Task 6).
NESO_COLUMNS = QueueColumnMap(
    id="<fixture header for the register reference/id>",
    project_name="<fixture header for project name>",
    connection_site="<fixture header for connection site>",
    capacity_mw="<fixture header for MW figure>",
    status="<fixture header for project status>",
    offer_date="<fixture header for agreement/offer date, if present>",
    reform_status="<fixture header for reform/gate status, if present — else None>",
)
```

Fill `NESO_COLUMNS` from `head -1 tests/fixtures/uk/neso_queue_sample.csv`.

- [ ] **Step 3: Run pure tests to verify pass**

Run: `pytest tests/packs/test_queue_parse.py -v`
Expected: 4 PASS

- [ ] **Step 4: Write the failing DB test** — `tests/packs/test_uk_queue_db.py`:

```python
from datetime import date

import pytest
from shapely.geometry import Point
from sqlalchemy import text

from app.core import registry
from app.core.models import Confidence, GridNode, Sourced
from app.packs.uk.ingest.load_queue import load_records
from app.packs.uk.ingest.queue import QueueRecord


def qrec(id_, site, mw=100.0):
    return QueueRecord(
        id=id_, project_name=f"proj-{id_}", connection_site=site, capacity_mw=mw,
        status="Scoping", offer_date=date(2025, 11, 1), reform_status="Gate 2",
        source="test-src", as_of=date(2026, 7, 1),
    )


def node(name):
    absent = Sourced.absent("test")
    return GridNode(
        id="ssen:x", name=name, operator="SSEN", geometry=Point(0, 0),
        voltage_kv=absent, firm_headroom_mw=absent, distance_m=absent,
    )


@pytest.mark.db
def test_queue_matches_node_by_normalised_site_name(db_engine):
    with db_engine.begin() as conn:
        conn.execute(text("DELETE FROM connection_queue"))
    load_records(db_engine, [
        qrec("neso:a", "Testtown 275kV Substation"),
        qrec("neso:b", "Otherplace GSP"),
    ])
    pack = registry.load("UK")
    entries = pack.queue(node("TESTTOWN"))
    assert [e.id for e in entries] == ["neso:a"]
    e = entries[0]
    assert e.capacity_mw.value == 100.0
    assert e.capacity_mw.source == "test-src"
    assert e.reform_status.value == "Gate 2"
```

Run: `pytest -m db tests/packs/test_uk_queue_db.py -v` → FAIL (`load_queue` missing).

- [ ] **Step 5: Implement `app/packs/uk/ingest/load_queue.py`**

```python
"""Load QueueRecords into PostGIS. CLI: python -m app.packs.uk.ingest.load_queue path.csv"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

from sqlalchemy import Engine, text

from app.db.session import get_engine
from app.packs.uk import sources
from app.packs.uk.ingest.queue import (
    NESO_COLUMNS,
    QueueRecord,
    normalise_site_name,
    parse_queue_rows,
)

_UPSERT = text(
    """
    INSERT INTO connection_queue
        (id, project_name, connection_site, connection_site_norm, capacity_mw,
         status, offer_date, reform_status, source, as_of)
    VALUES
        (:id, :project_name, :connection_site, :connection_site_norm, :capacity_mw,
         :status, :offer_date, :reform_status, :source, :as_of)
    ON CONFLICT (id) DO UPDATE SET
        project_name = EXCLUDED.project_name,
        connection_site = EXCLUDED.connection_site,
        connection_site_norm = EXCLUDED.connection_site_norm,
        capacity_mw = EXCLUDED.capacity_mw,
        status = EXCLUDED.status,
        offer_date = EXCLUDED.offer_date,
        reform_status = EXCLUDED.reform_status,
        source = EXCLUDED.source,
        as_of = EXCLUDED.as_of,
        ingested_at = now()
    """
)


def load_records(engine: Engine, records: list[QueueRecord]) -> int:
    with engine.begin() as conn:
        for r in records:
            conn.execute(
                _UPSERT,
                {
                    "id": r.id, "project_name": r.project_name,
                    "connection_site": r.connection_site,
                    "connection_site_norm": normalise_site_name(r.connection_site),
                    "capacity_mw": r.capacity_mw, "status": r.status,
                    "offer_date": r.offer_date, "reform_status": r.reform_status,
                    "source": r.source, "as_of": r.as_of,
                },
            )
    return len(records)


def main(argv: list[str]) -> int:
    csv_path = Path(argv[0])
    with csv_path.open() as f:
        result = parse_queue_rows(csv.DictReader(f), NESO_COLUMNS,
                                  sources.NESO_QUEUE.dataset, sources.NESO_QUEUE.retrieved)
    n = load_records(get_engine(), result.records)
    print(f"loaded {n} queue entries ({result.skipped} skipped) from {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
```

- [ ] **Step 6: Implement `app/packs/uk/queue.py` and wire `UKPack.queue`**

```python
"""UK connection-queue layer: deterministic site-name matching only.
LLM-assisted entity matching arrives with Phase 2's resolve module."""
from __future__ import annotations

from sqlalchemy import Engine, text

from app.core.models import Confidence, ConnectionQueueEntry, GridNode, Sourced
from app.packs.uk.ingest.queue import normalise_site_name

_QUERY = text(
    """
    SELECT id, project_name, connection_site, capacity_mw, status,
           offer_date, reform_status, source, as_of
    FROM connection_queue
    WHERE connection_site_norm LIKE '%' || :name || '%'
       OR :name LIKE '%' || connection_site_norm || '%'
    """
)


def _sourced(value, row, unit=None, confidence=Confidence.MEDIUM):
    if value is None:
        return Sourced.absent(row["source"])
    return Sourced(value=value, source=row["source"], confidence=confidence,
                   unit=unit, as_of=row["as_of"])


def entries_for_node(engine: Engine, node: GridNode) -> list[ConnectionQueueEntry]:
    name = normalise_site_name(node.name)
    if not name:
        return []
    with engine.connect() as conn:
        rows = conn.execute(_QUERY, {"name": name}).mappings().all()
    return [
        ConnectionQueueEntry(
            id=row["id"],
            project_name=_sourced(row["project_name"], row),
            connection_site=_sourced(row["connection_site"], row),
            capacity_mw=_sourced(row["capacity_mw"], row, unit="MW"),
            status=_sourced(row["status"], row),
            offer_date=_sourced(row["offer_date"], row),
            reform_status=_sourced(row["reform_status"], row),
        )
        for row in rows
    ]
```

In `app/packs/uk/__init__.py` replace the `queue` stub:

```python
from app.packs.uk.queue import entries_for_node

    def queue(self, node: GridNode) -> list[ConnectionQueueEntry]:
        return entries_for_node(get_engine(), node)
```

Flip capability in `app/packs/uk/capability.py`:

```python
"queue": LayerCapability(
    available=True, confidence=Confidence.MEDIUM,
    cadence="per NESO publication", licence="public",
    notes="NESO register; deterministic site-name match only until Phase 2 resolve",
),
```

- [ ] **Step 7: Run everything**

```bash
pytest -q                 # unit suite green
pytest -m db -v           # all DB tests green
```

- [ ] **Step 8: Commit**

```bash
git add app/packs/uk/ tests/packs/test_queue_parse.py tests/packs/test_uk_queue_db.py
git commit -m "feat: NESO queue ingest and UKPack.queue site-name matching"
```

---

### Task 11: `power_strategy.py` — firmness gate + cheapest firm package

Pure engine module. No DB, no country facts — everything tunable comes in via `ScoringProfile.power_routes`.

**Files:**
- Create: `app/core/engine/power_strategy.py`
- Modify: `app/core/models.py` (add `PowerRoute`, `PowerPackage`)
- Test: `tests/engine/test_power_strategy.py` (+ `tests/engine/__init__.py`)

**Interfaces:**
- Consumes: `GridNode`, `GenerationAsset`, `Sourced`, `Confidence` (Task 2); `ScoringProfile` (Task 3).
- Produces:
  - In `models.py`: `PowerRoute(kind, firm, capacity_mw: Sourced[float], est_cost: Sourced[float], notes: str = "")` and `PowerPackage(routes: tuple[PowerRoute, ...], secured_firm_mw: Sourced[float], est_total_cost: Sourced[float])` (both frozen dataclasses).
  - In `power_strategy.py`: `select_package(grid_nodes, generation_assets, profile: ScoringProfile, target_mw: float) -> PowerPackage | None`, plus `INTERMITTENT_TECHNOLOGIES = frozenset({"wind", "solar"})` and `combine_confidence(*confs) -> Confidence` (minimum by HIGH>MEDIUM>LOW>ABSENT order).
- Route enumeration v1 (deterministic, data-backed only):
  1. **Grid route** — for each node whose `firm_headroom_mw` is not absent and ≥ `target_mw`, if `profile.power_routes["grid"]["viable"]`: firm route costing `target_mw * cost_per_mw`.
  2. **Intermittent generation + BESS firming** — for each generation asset with intermittent technology, non-absent `capacity_mw` ≥ `target_mw`, and operational status, if both `ppa_private_wire` and `bess_firming` routes are viable: a two-route package (PPA route `firm=False` + firming route `firm=True`), total cost `target_mw * (ppa cost_per_mw + bess cost_per_mw)`.
  3. Routes in the profile without backing data (e.g. gas — no gas-network layer yet) are **not** enumerated; that's graceful degradation, not zero.
- Selection: cheapest candidate package whose firm-gated capacity ≥ `target_mw`. `secured_firm_mw = min(capacity, target_mw)` with `confidence = combine_confidence(component confidences)` and `source` joining component sources with `" + "`. Intermittent-only candidates never form a package. No candidates → `None`.

- [ ] **Step 1: Write the failing tests** — `tests/engine/test_power_strategy.py`:

```python
from dataclasses import replace

from shapely.geometry import Point

from app.core.engine.power_strategy import combine_confidence, select_package
from app.core.models import Confidence, GenerationAsset, GridNode, Sourced
from app.packs.uk.scoring import uk_scoring_profile

PROFILE = uk_scoring_profile()  # test fixture only — engine itself never imports packs


def node(headroom, conf=Confidence.MEDIUM, id_="n1"):
    hr = (Sourced.absent("ecr") if headroom is None
          else Sourced(headroom, "ecr", conf, unit="MW"))
    return GridNode(
        id=id_, name=id_, operator="SSEN", geometry=Point(0, 0),
        voltage_kv=Sourced(33.0, "ecr", Confidence.HIGH, unit="kV"),
        firm_headroom_mw=hr,
        distance_m=Sourced(1000.0, "computed", Confidence.HIGH, unit="m"),
    )


def wind(mw, status="operational", id_="g1"):
    s = lambda v: Sourced(v, "repd", Confidence.MEDIUM)
    return GenerationAsset(
        id=id_, geometry=Point(0, 0),
        capacity_mw=Sourced(mw, "repd", Confidence.MEDIUM, unit="MW"),
        technology=s("wind"), status=s(status), offtake_availability=s("unknown"),
        curtailment_signal=s("unknown"), connection_point=s("unknown"),
        subsidy_regime=s("merchant"),
    )


NO_FIRMING = replace(
    PROFILE,
    power_routes={**PROFILE.power_routes, "bess_firming": {"viable": False, "firm": True}},
)


def test_grid_headroom_yields_firm_package():
    pkg = select_package([node(80.0)], [], PROFILE, target_mw=50.0)
    assert pkg is not None
    assert pkg.secured_firm_mw.value == 50.0
    assert pkg.secured_firm_mw.confidence is Confidence.MEDIUM
    assert "ecr" in pkg.secured_firm_mw.source
    assert all(r.firm for r in pkg.routes)


def test_intermittent_only_is_rejected_when_no_firming_route():
    # Wind alone, with no viable firming route in the profile, never counts as firm.
    assert select_package([], [wind(200.0)], NO_FIRMING, target_mw=50.0) is None


def test_wind_plus_bess_is_firm_even_with_no_grid_nodes():
    # Firming comes from the profile's BESS route; it does not depend on grid nodes.
    pkg = select_package([], [wind(200.0)], PROFILE, target_mw=50.0)
    assert pkg is not None
    assert {r.kind for r in pkg.routes} == {"ppa_private_wire", "bess_firming"}


def test_wind_plus_bess_firming_counts_as_firm():
    pkg = select_package([node(None)], [wind(200.0)], PROFILE, target_mw=50.0)
    assert pkg is not None
    kinds = {r.kind for r in pkg.routes}
    assert kinds == {"ppa_private_wire", "bess_firming"}
    assert pkg.secured_firm_mw.value == 50.0


def test_absent_headroom_is_never_treated_as_capacity():
    assert select_package([node(None)], [], PROFILE, target_mw=50.0) is None


def test_insufficient_headroom_rejected():
    assert select_package([node(30.0)], [], PROFILE, target_mw=50.0) is None


def test_cheapest_firm_package_wins():
    # grid: 50 * 500k = 25m; wind+bess: 50 * (350k + 400k) = 37.5m -> grid wins
    pkg = select_package([node(80.0)], [wind(200.0)], PROFILE, target_mw=50.0)
    assert {r.kind for r in pkg.routes} == {"grid"}


def test_pipeline_generation_does_not_count():
    assert select_package([], [wind(200.0, status="pipeline")], PROFILE, 50.0) is None


def test_combine_confidence_takes_minimum():
    assert combine_confidence(Confidence.HIGH, Confidence.LOW) is Confidence.LOW
    assert combine_confidence(Confidence.MEDIUM) is Confidence.MEDIUM
```

- [ ] **Step 2: Run to verify failure**

Run: `pytest tests/engine/test_power_strategy.py -v`
Expected: FAIL — `No module named 'app.core.engine.power_strategy'`

- [ ] **Step 3: Add `PowerRoute`/`PowerPackage` to `app/core/models.py`** (append after `ConstraintOverlay`):

```python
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
```

- [ ] **Step 4: Implement `app/core/engine/power_strategy.py`**

```python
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

INTERMITTENT_TECHNOLOGIES = frozenset({"wind", "solar"})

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
    out: list[_Candidate] = []
    for a in assets:
        cap = a.capacity_mw
        tech = a.technology.value
        if cap.is_absent or tech not in INTERMITTENT_TECHNOLOGIES:
            continue
        if a.status.value != "operational" or cap.value < target_mw:
            continue
        gen_cost = target_mw * gen_cfg["cost_per_mw"]
        firm_cost = target_mw * firm_cfg["cost_per_mw"]
        routes = (
            PowerRoute(
                kind="ppa_private_wire",
                firm=False,
                capacity_mw=cap,
                est_cost=Sourced(gen_cost, f"profile:ppa @ {a.id}", Confidence.LOW),
                notes=f"{tech} PPA/private wire from {a.id}",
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
```

- [ ] **Step 5: Run tests to verify pass**

Run: `pytest tests/engine/test_power_strategy.py -v`
Expected: 9 PASS (all tests in the file)

- [ ] **Step 6: Guard core purity** — quick check that no core module imports packs:

```bash
grep -rn "app.packs" app/core/ && echo "VIOLATION" || echo "core clean"
```
Expected: `core clean` (the test file importing `uk_scoring_profile` lives in `tests/`, which is fine — it's a fixture).

- [ ] **Step 7: Commit**

```bash
git add app/core/models.py app/core/engine/power_strategy.py tests/engine/
git commit -m "feat: power_strategy with firmness gate and cheapest-firm selection"
```

---

### Task 12: `tools.py` end-to-end — `power_options()` + Phase 1 acceptance

**Files:**
- Create: `app/core/tools.py`, `app/core/geo.py`
- Modify: `README.md` (usage section)
- Test: `tests/core/test_geo.py`, `tests/core/test_tools_db.py` (`@pytest.mark.db`)

**Interfaces:**
- Consumes: `registry.load` (Task 4), `UKPack.grid/queue` (Tasks 9–10), `select_package` (Task 11).
- Produces:
  - `app.core.geo.lonlat_to_point(lon: float, lat: float, crs: str) -> shapely.Point`
  - `app.core.tools.power_options(country: str, lat: float, lon: float, target_mw: float) -> dict` — the first deterministic tool the skills layer (Phase 4) will call. Returns JSON-safe dict: `{"country", "target_mw", "grid_capability": {...}, "nodes": [...], "package": {...} | None}` where every data value is serialised with its provenance (`value/unit/source/as_of/confidence`).

- [ ] **Step 1: Write the failing geo test** — `tests/core/test_geo.py`:

```python
from app.core.geo import lonlat_to_point


def test_lonlat_to_bng_lands_in_range():
    # Aberdeen-ish
    p = lonlat_to_point(-2.1, 57.15, "EPSG:27700")
    assert 350_000 < p.x < 450_000
    assert 780_000 < p.y < 850_000
```

Run: `pytest tests/core/test_geo.py -v` → FAIL.

- [ ] **Step 2: Implement `app/core/geo.py`**

```python
"""CRS helpers. INVARIANT: generic — the target CRS always comes from PackMeta."""
from __future__ import annotations

from functools import lru_cache

from pyproj import Transformer
from shapely.geometry import Point


@lru_cache(maxsize=8)
def _transformer(crs: str) -> Transformer:
    return Transformer.from_crs("EPSG:4326", crs, always_xy=True)


def lonlat_to_point(lon: float, lat: float, crs: str) -> Point:
    x, y = _transformer(crs).transform(lon, lat)
    return Point(x, y)
```

Run: `pytest tests/core/test_geo.py -v` → PASS.

- [ ] **Step 3: Write the failing end-to-end DB test** — `tests/core/test_tools_db.py`:

```python
from datetime import date

import pytest
from sqlalchemy import text

from app.core.models import Confidence
from app.core.tools import power_options
from app.packs.uk.ingest.grid import GridNodeRecord
from app.packs.uk.ingest.load_grid import load_records

# A point in SSEN territory (Aberdeenshire): lat 57.15, lon -2.1.
LAT, LON = 57.15, -2.1


@pytest.fixture
def seeded(db_engine):
    with db_engine.begin() as conn:
        conn.execute(text("DELETE FROM grid_nodes"))
    # ~BNG for the test point is (~392k, ~804k); place a node ~2km away.
    load_records(db_engine, [
        GridNodeRecord(
            id="ssen:aberdeen-test", name="Aberdeen Test GSP", operator="SSEN",
            easting=393_000, northing=805_000, voltage_kv=132.0,
            firm_headroom_mw=80.0, headroom_confidence=Confidence.MEDIUM,
            source="ssen-ecr-test", as_of=date(2026, 7, 1),
        ),
    ])
    return db_engine


@pytest.mark.db
def test_power_options_end_to_end(seeded):
    result = power_options("UK", lat=LAT, lon=LON, target_mw=50.0)
    assert result["country"] == "UK"
    assert result["grid_capability"]["available"] is True
    assert len(result["nodes"]) == 1
    n = result["nodes"][0]
    assert n["firm_headroom_mw"]["value"] == 80.0
    assert n["firm_headroom_mw"]["source"] == "ssen-ecr-test"
    assert n["firm_headroom_mw"]["confidence"] == "medium"
    pkg = result["package"]
    assert pkg is not None
    assert pkg["secured_firm_mw"]["value"] == 50.0
    assert pkg["secured_firm_mw"]["confidence"] == "medium"


@pytest.mark.db
def test_power_options_no_firm_route_returns_none_package(seeded):
    result = power_options("UK", lat=LAT, lon=LON, target_mw=500.0)
    assert result["package"] is None
    assert len(result["nodes"]) == 1  # nodes still reported so the gap is visible
```

Run: `pytest -m db tests/core/test_tools_db.py -v` → FAIL (`app.core.tools` missing).

- [ ] **Step 4: Implement `app/core/tools.py`**

```python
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
```

(Note: `asdict` on `LayerCapability` includes `confidence` as the enum; it serialises as its string value since `Confidence` is a `str` Enum.)

- [ ] **Step 5: Run all tests**

```bash
pytest -q          # full unit suite
pytest -m db -v    # full DB suite
```
Expected: everything green.

- [ ] **Step 6: Phase 1 acceptance check against real data (manual, recorded in README)**

```bash
docker-compose up -d db && alembic upgrade head
python -m app.packs.uk.ingest.load_grid ssen tests/fixtures/uk/ssen_grid_sample.csv
python -m app.packs.uk.ingest.load_grid spen tests/fixtures/uk/spen_grid_sample.csv
python -m app.packs.uk.ingest.load_queue tests/fixtures/uk/neso_queue_sample.csv
python -c "
from app.core.tools import power_options
import json
# pick lat/lon near one of the real fixture nodes (read one back from the DB)
print(json.dumps(power_options('UK', lat=<lat>, lon=<lon>, target_mw=20.0), indent=2))
"
```
Expected: nodes with headroom + provenance; a package when headroom suffices. Append the working example (with the real coordinates used) to README under a `## Usage` section:

```markdown
## Usage

```bash
docker-compose up -d db && alembic upgrade head
python -m app.packs.uk.ingest.load_grid ssen tests/fixtures/uk/ssen_grid_sample.csv
python -m app.packs.uk.ingest.load_queue tests/fixtures/uk/neso_queue_sample.csv
python -c "from app.core.tools import power_options; import json; \
  print(json.dumps(power_options('UK', lat=<lat>, lon=<lon>, target_mw=20.0), indent=2))"
```

Ingest full datasets by downloading the pinned URLs in `app/packs/uk/sources.py`
and pointing the same load commands at them.
```

**Phase 1 acceptance** (spec §10): point in SSEN/SPEN territory → nearby `GridNode`s with headroom ✅ + firm package with `secured_firm_mw` ✅, provenance-tagged ✅; firmness gate rejects intermittent-only ✅ (Task 11 tests); unit tests pass ✅.

- [ ] **Step 7: Commit**

```bash
git add app/core/tools.py app/core/geo.py tests/core/ README.md
git commit -m "feat: power_options end-to-end tool wrapper (Phase 1 acceptance)"
```

---

## Deferred to later plans (spec coverage map)

| Spec item | Where it lands |
|---|---|
| `Site` model, `credit.py`, `rtb.py`, `pack_output.py` | Phase 5 plan |
| `land.py`, `ownership.py`, `resolve.py` (LLM entity resolution) | Phase 2 plan |
| `generation.py`, `overlays/` (`aigz.py`, `curtailment.py`), `Overlay` type, PPA wiring with real data | Phase 3 plan |
| `constraints.py`, `blockers.py`, five `SKILL.md`s | Phase 4 plan |
| `scoring.py` engine module, FastAPI `api/`, `nl.py`, React/MapLibre frontend | Phases 5–6 plans |
| PL/US stubs + registry entries, seam proof | Phase 7 plan |
| Scheduled re-ingest / staleness surfacing (§11 data freshness) | Phase 2+ plans, once >1 dataset is live; `ingested_at` columns already recorded |

Open decisions from spec §12 remain owner decisions — nothing in this plan pre-empts them (exit-basis is left configurable in `financing`; entity-resolution aggressiveness untouched).
