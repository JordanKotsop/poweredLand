# RTB Site Tool — Phase 2 (Land + Ownership) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A point resolves to parcel(s) with geometry/area/tenure from ingested cadastral data (Registers of Scotland first, HMLR INSPIRE for England/Wales); ownership resolves to a beneficial group with a confidence via LLM entity resolution; multi-title parcels are flagged.

**Architecture:** Same seam as Phase 1 — the UK pack gains two real layers (`land`, `ownership`) backed by PostGIS tables, all normalisation (CRS, GML quirks, dataset semantics) inside the pack. The one new element is the LLM boundary: `query/resolve.py` wraps entity-resolution *judgment* behind an injectable completion function, so unit tests run against a deterministic fake and no default test run ever calls the Anthropic API.

**Tech Stack additions:** GeoPandas + pyogrio (GML/OGR ingest), Anthropic SDK (entity resolution). Everything else as Phase 0–1.

**Source spec:** `rtb-site-tool-build-spec.md` §5, §6, §8.1 (Land geometry + Ownership rows), §10 Phase 2, §11 (LLM boundary). Prior plan: `2026-07-23-rtb-phase0-1-scaffold-and-power.md` (naming contract carries over).

## Global Constraints

- All Phase 0–1 global constraints still bind (core purity — enforced by `tests/core/test_core_purity.py`; Sourced provenance; ABSENT never 0; pinned-and-verified source URLs; secrets via env).
- **LLM boundary (spec §11):** the LLM is used ONLY for entity-resolution judgment. It never produces a number, an area, a date, or a count that enters engine output. Resolver output is `group_name / members / confidence / rationale` — strings and an enum only.
- **No live LLM or DB in the default test run:** new pytest marker `llm` registered; `addopts = "-m 'not db and not llm'"`. Live-API tests are opt-in (`pytest -m llm`, require `ANTHROPIC_API_KEY`).
- **Anthropic client:** built only inside `EntityResolver.from_env()`; model id from env `RESOLVE_MODEL` (default set at implementation time from the current Anthropic model list — cheap tier, Haiku class). API key from `ANTHROPIC_API_KEY`, never committed.
- **Geometry:** all parcel geometry stored as `geometry(MultiPolygon, 27700)`; every ingest reprojects from the file's declared CRS (fail loudly if a file has none) and coerces Polygon→MultiPolygon; invalid geometries pass through shapely `make_valid` and are skipped (and counted) if still not polygonal.
- **Dataset-semantics facts live in the pack:** e.g. "an HMLR INSPIRE index polygon is a freehold registered title" is a UK pack fact, never core logic.
- **DB tests** carry `@pytest.mark.db` and run against the auto-created `rtb_test` database (Phase 1 conftest — do not change its mechanism).
- **Commits:** conventional style, one per task minimum.

## Deferred items carried from the Phase 0–1 final review (tracked, NOT in scope unless a task below names them)

Queue token-set matching + SPEN node identity (required before Phase 4 consumes `pack.queue()`); queue confidence model + Gate mapping; `radius_m` into profile config (Phase 3); shared ingest `_parse` helper (revisit when the third CSV parser lands — this phase's parsers are GML/CCOD, different shapes, still judge DRY case-by-case); CLI arg validation; voltage confidence; `Sourced.absent` losing `as_of`; slug-collision surfacing; duplicated default DB URL; purity-test prefix `from app import packs` (Task 1 picks this one up — one-token change); SSEN MVA power-factor calibration (owner decision); SPEN GSP/BSP node identity re-cut (Phase 3).

## Naming contract (do not drift)

| Thing | Name |
|---|---|
| Land ingest records | `ParcelRecord(inspire_id, region, geometry, area_m2, source, as_of)`, `ParcelParseResult(records, skipped)` |
| Land normalisation | `app.packs.uk.ingest.land.normalise_parcels(gdf, id_column, region, source, as_of) -> ParcelParseResult` |
| Land load CLI | `python -m app.packs.uk.ingest.load_land <ros|hmlr> <path>` (`load_records(engine, records) -> int`) |
| Land query | `app.packs.uk.land.parcels_at(engine, point) -> list[Parcel]`; `UKPack.land(point)` |
| Ownership records | `OwnershipRecord(id, title_number, proprietor_name, proprietorship_category, company_reg_no, country_incorporated, dataset, source, as_of)`, `OwnershipParseResult(records, skipped)` |
| Ownership parse | `app.packs.uk.ingest.ccod.parse_ccod_rows(rows, cmap, dataset, source, as_of)`, `CcodColumnMap`, `CCOD_COLUMNS` |
| Ownership load CLIs | `python -m app.packs.uk.ingest.load_ownership <ccod|ocod> <csv>`; `python -m app.packs.uk.ingest.load_parcel_titles <csv>` |
| Ownership query | `app.packs.uk.ownership.owners_for(engine, parcel) -> list[Owner]`; `UKPack.ownership(parcel)` |
| Resolver | `app.query.resolve.EntityResolver(complete: Callable[[str], str])`, `.resolve(names: list[str]) -> list[ResolvedGroup]`, `EntityResolver.from_env()`, `ResolvedGroup(group_name, members, confidence, rationale)` |
| Core tool | `app.core.tools.land_ownership(country, lat, lon, resolver=None) -> dict` |
| Regions | `"scotland"`, `"england_wales"` (string constants `REGION_SCOTLAND`, `REGION_ENGLAND_WALES` in `app/packs/uk/ingest/land.py`) |

---

### Task 1: Dependencies, `llm` marker, land/ownership schema

**Files:**
- Modify: `pyproject.toml` (deps + markers + addopts), `tests/core/test_core_purity.py` (add `from app import packs` to forbidden prefixes)
- Create: `app/db/migrations/versions/<rev>_parcels_and_ownership.py`
- Test: `tests/db/test_schema.py` (extend)

**Interfaces:**
- Produces: installed `geopandas`, `pyogrio`, `anthropic`; pytest markers `db` and `llm` with `addopts = "-m 'not db and not llm'"`; tables `parcels`, `ownership_records`, `parcel_titles` (schema below).

- [ ] **Step 1: Update `pyproject.toml`**

In `[project] dependencies` add:

```toml
    "geopandas>=1.0",
    "pyogrio>=0.9",
    "anthropic>=0.34",
```

Replace the pytest options block:

```toml
[tool.pytest.ini_options]
markers = [
    "db: requires the docker-compose PostGIS instance (run: pytest -m db)",
    "llm: calls the live Anthropic API (requires ANTHROPIC_API_KEY; run: pytest -m llm)",
]
addopts = "-m 'not db and not llm'"
```

Run: `source .venv/bin/activate && pip install -e ".[dev]"` — expect clean install (pyogrio wheels bundle GDAL on macOS arm64).

- [ ] **Step 2: Harden the purity test** — in `tests/core/test_core_purity.py`, add `"from app import packs"` to the forbidden-prefixes collection (exact mechanism per the existing file's structure). Run: `pytest tests/core/test_core_purity.py -v` → PASS.

- [ ] **Step 3: Write the migration**

```bash
alembic revision -m "parcels and ownership"
```

```python
from alembic import op


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE parcels (
            inspire_id TEXT PRIMARY KEY,
            region TEXT NOT NULL,
            geom geometry(MultiPolygon, 27700) NOT NULL,
            area_m2 DOUBLE PRECISION NOT NULL,
            tenure TEXT,
            source TEXT NOT NULL,
            as_of DATE,
            ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX parcels_geom_idx ON parcels USING GIST (geom)")
    op.execute(
        """
        CREATE TABLE ownership_records (
            id TEXT PRIMARY KEY,
            title_number TEXT NOT NULL,
            proprietor_name TEXT NOT NULL,
            proprietorship_category TEXT,
            company_reg_no TEXT,
            country_incorporated TEXT,
            dataset TEXT NOT NULL,
            source TEXT NOT NULL,
            as_of DATE,
            ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX ownership_title_idx ON ownership_records (title_number)")
    op.execute(
        """
        CREATE TABLE parcel_titles (
            inspire_id TEXT NOT NULL,
            title_number TEXT NOT NULL,
            source TEXT NOT NULL,
            as_of DATE,
            PRIMARY KEY (inspire_id, title_number)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE parcel_titles")
    op.execute("DROP TABLE ownership_records")
    op.execute("DROP TABLE parcels")
```

- [ ] **Step 4: Extend the schema test** — in `tests/db/test_schema.py`, extend the existing table loop to also cover `parcels`, `ownership_records`, `parcel_titles` (convert to `@pytest.mark.parametrize` over the five table names while touching it — the Phase 1 review noted the loop pattern).

- [ ] **Step 5: Verify**

```bash
pytest -m db tests/db -v   # conftest migrates rtb_test; expect 5 parametrized PASS
pytest -q                  # unit suite unaffected
ruff check .
```

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml tests/core/test_core_purity.py app/db/migrations/ tests/db/
git commit -m "feat: land/ownership schema, geopandas+anthropic deps, llm marker"
```

---

### Task 2: Resolve + pin land & ownership data sources, capture fixtures

Research task (Task 6 of Phase 0–1 is the template — same verification discipline).

**Files:**
- Modify: `app/packs/uk/sources.py` (add `ROS_LAND`, `HMLR_LAND`, `CCOD_OWNERSHIP`, `OCOD_OWNERSHIP`)
- Create: `tests/fixtures/uk/ros_parcels_sample.*` (GML preferred, GeoJSON acceptable — see Step 3), `tests/fixtures/uk/hmlr_parcels_sample.*`, `tests/fixtures/uk/ccod_sample.csv`
- Test: `tests/packs/test_uk_sources.py` (extend)

**Interfaces:**
- Produces: four new pinned `SourceRef`s with verified URLs + retrieval dates; committed parcel fixtures (≤25 features each, small file size) whose id columns are recorded in `notes`; a CCOD-schema fixture CSV.

- [ ] **Step 1: Registers of Scotland INSPIRE cadastral parcels.** Search for the current RoS INSPIRE download (historically via RoS/spatialdata.gov.scot; INSPIRE-compliant cadastral parcels, open licence). Verify the download URL resolves (`curl -sIL … | head -5` → 200/302-chain). Prefer a county/area covering **Perth & Kinross** (the grid fixtures are Perth-area — end-to-end tests can then use one lat/lon across layers). Record dataset name, licence, CRS as published, and the parcel-id field name in `notes`.

- [ ] **Step 2: HMLR INSPIRE index polygons (England/Wales).** Historically per-local-authority GML zips from HMLR's INSPIRE download service (OGL). Verify one LA's zip URL resolves; pick any small LA. Record the id field (`INSPIREID` historically) and licence in `notes`.

- [ ] **Step 3: Trim parcel fixtures.** Download each, extract ≤25 features into a committed fixture. Preferred: GML via `pyogrio.write_dataframe(df.head(25), path, driver="GML")` to preserve format fidelity; if GML write fails in practice, write GeoJSON and record in `SourceRef.notes` that the fixture format differs from the source format (the ingest path is OGR-driver-agnostic via `geopandas.read_file`, so parse coverage is preserved; note it anyway). Keep committed fixtures under ~500 KB each. Verify each fixture reads back: `python -c "import geopandas; print(geopandas.read_file('<fixture>').shape)"`.

- [ ] **Step 4: CCOD / OCOD (ownership).** These HMLR datasets are **registration-gated** downloads. Do NOT create an account. Instead: (a) pin the dataset landing/documentation page URL that resolves publicly, licence terms, and update cadence; (b) pin the published technical specification (column list) URL; (c) build `tests/fixtures/uk/ccod_sample.csv` as a **synthetic fixture with the real published schema** — exact column headers from the spec (Title Number, Tenure, up to four proprietor name/registration/category/country column groups, price paid etc. as published), 10–15 plausible rows including: one title with two proprietors, one company with a registration number, one row with blank category. Mark clearly in `CCOD_OWNERSHIP.notes`: "fixture is SYNTHETIC (schema-true per published spec <version/date>); real data requires registered download — swap in a real extract when an account exists." OCOD: pin the SourceRef only (notes: same access pattern); no separate fixture (schema shares the proprietor-group shape; the parser takes a column map).

- [ ] **Step 5: Extend `tests/packs/test_uk_sources.py`** — add the four new refs to the provenance test loop, and a fixture-existence test covering the three new fixture files (parcels fixtures: assert `geopandas.read_file(...)` yields ≥3 rows with valid geometry; CCOD: `csv.DictReader` yields ≥3 rows). RED → implement sources.py additions → GREEN.

- [ ] **Step 6: Commit**

```bash
git add app/packs/uk/sources.py tests/fixtures/uk/ tests/packs/test_uk_sources.py
git commit -m "feat: pin RoS/HMLR INSPIRE and CCOD/OCOD sources with fixtures"
```

---

### Task 3: Land normalisation (pure) — GeoDataFrame → `ParcelRecord`

**Files:**
- Create: `app/packs/uk/ingest/land.py`
- Test: `tests/packs/test_land_parse.py`

**Interfaces:**
- Consumes: fixtures + id-column notes from Task 2.
- Produces (in `app.packs.uk.ingest.land`): `REGION_SCOTLAND = "scotland"`, `REGION_ENGLAND_WALES = "england_wales"`, `ParcelRecord`, `ParcelParseResult`, `normalise_parcels(gdf, id_column, region, source, as_of)`, and pinned constants `ROS_ID_COLUMN`, `HMLR_ID_COLUMN` (from the real fixture columns — fixture tests enforce).

- [ ] **Step 1: Write the failing tests** — `tests/packs/test_land_parse.py`:

```python
from datetime import date

import geopandas as gpd
import pytest
from shapely.geometry import MultiPolygon, Polygon

from app.packs.uk.ingest.land import (
    HMLR_ID_COLUMN,
    REGION_ENGLAND_WALES,
    REGION_SCOTLAND,
    ROS_ID_COLUMN,
    normalise_parcels,
)

SQ = Polygon([(0, 0), (0, 100), (100, 100), (100, 0)])  # 10_000 m2 in a metric CRS


def synth_gdf(geoms, ids=None, crs="EPSG:27700"):
    ids = ids or [f"P{i}" for i in range(len(geoms))]
    return gpd.GeoDataFrame({"pid": ids}, geometry=geoms, crs=crs)


def test_polygon_coerced_to_multipolygon_with_computed_area():
    result = normalise_parcels(synth_gdf([SQ]), "pid", REGION_SCOTLAND, "test", date(2026, 7, 1))
    rec = result.records[0]
    assert isinstance(rec.geometry, MultiPolygon)
    assert rec.area_m2 == pytest.approx(10_000.0)
    assert rec.region == REGION_SCOTLAND
    assert rec.inspire_id == "P0"


def test_reprojects_to_27700():
    # same square expressed in WGS84 must land back in metric BNG area terms
    gdf = synth_gdf([SQ], crs="EPSG:27700").to_crs("EPSG:4326")
    result = normalise_parcels(gdf, "pid", REGION_SCOTLAND, "test", None)
    assert result.records[0].area_m2 == pytest.approx(10_000.0, rel=1e-3)


def test_missing_crs_raises():
    gdf = gpd.GeoDataFrame({"pid": ["P0"]}, geometry=[SQ])  # no crs
    with pytest.raises(ValueError):
        normalise_parcels(gdf, "pid", REGION_SCOTLAND, "test", None)


def test_blank_id_or_empty_geometry_skipped_and_counted():
    gdf = synth_gdf([SQ, SQ], ids=["", "P1"])
    result = normalise_parcels(gdf, "pid", REGION_SCOTLAND, "test", None)
    assert result.skipped == 1
    assert [r.inspire_id for r in result.records] == ["P1"]


def test_invalid_geometry_is_made_valid_not_dropped():
    bowtie = Polygon([(0, 0), (100, 100), (100, 0), (0, 100)])  # self-intersecting
    result = normalise_parcels(synth_gdf([bowtie]), "pid", REGION_SCOTLAND, "test", None)
    assert result.skipped == 0
    assert result.records[0].geometry.is_valid


def test_ros_fixture_parses_with_pinned_id_column():
    gdf = gpd.read_file("tests/fixtures/uk/" + _ros_fixture_name())
    result = normalise_parcels(gdf, ROS_ID_COLUMN, REGION_SCOTLAND, "ros-fixture", None)
    assert len(result.records) >= 3
    assert all(r.geometry.is_valid and r.area_m2 > 0 for r in result.records)


def test_hmlr_fixture_parses_with_pinned_id_column():
    gdf = gpd.read_file("tests/fixtures/uk/" + _hmlr_fixture_name())
    result = normalise_parcels(gdf, HMLR_ID_COLUMN, REGION_ENGLAND_WALES, "hmlr-fixture", None)
    assert len(result.records) >= 3


def _ros_fixture_name():
    import os
    return next(f for f in os.listdir("tests/fixtures/uk") if f.startswith("ros_parcels_sample"))


def _hmlr_fixture_name():
    import os
    return next(f for f in os.listdir("tests/fixtures/uk") if f.startswith("hmlr_parcels_sample"))
```

Run: `pytest tests/packs/test_land_parse.py -v` → FAIL (module missing).

- [ ] **Step 2: Implement `app/packs/uk/ingest/land.py`**

```python
"""Normalise cadastral GeoDataFrames into ParcelRecords. Pure — no DB.

Id columns are pinned against the fixtures captured in tests/fixtures/uk/;
a portal schema change breaks the fixture tests loudly.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import geopandas as gpd
from shapely.geometry import MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.validation import make_valid

REGION_SCOTLAND = "scotland"
REGION_ENGLAND_WALES = "england_wales"


@dataclass(frozen=True)
class ParcelRecord:
    inspire_id: str
    region: str
    geometry: BaseGeometry  # MultiPolygon, EPSG:27700
    area_m2: float
    source: str
    as_of: date | None


@dataclass(frozen=True)
class ParcelParseResult:
    records: list[ParcelRecord]
    skipped: int


def _to_multipolygon(geom: BaseGeometry) -> MultiPolygon | None:
    if geom is None or geom.is_empty:
        return None
    if not geom.is_valid:
        geom = make_valid(geom)
    if isinstance(geom, Polygon):
        return MultiPolygon([geom])
    if isinstance(geom, MultiPolygon):
        return geom
    if geom.geom_type == "GeometryCollection":
        polys = [g for g in geom.geoms if isinstance(g, Polygon)]
        return MultiPolygon(polys) if polys else None
    return None


def normalise_parcels(
    gdf: gpd.GeoDataFrame,
    id_column: str,
    region: str,
    source: str,
    as_of: date | None,
) -> ParcelParseResult:
    if gdf.crs is None:
        raise ValueError("parcel dataset has no declared CRS — refuse to guess")
    gdf = gdf.to_crs("EPSG:27700")
    records: list[ParcelRecord] = []
    skipped = 0
    for _, row in gdf.iterrows():
        raw_id = str(row.get(id_column) or "").strip()
        geom = _to_multipolygon(row.geometry)
        if not raw_id or geom is None:
            skipped += 1
            continue
        records.append(
            ParcelRecord(
                inspire_id=raw_id,
                region=region,
                geometry=geom,
                area_m2=float(geom.area),
                source=source,
                as_of=as_of,
            )
        )
    return ParcelParseResult(records=records, skipped=skipped)


# Pinned from the Task 2 fixtures — update from the actual fixture columns;
# the fixture tests fail on a wrong pin.
ROS_ID_COLUMN = "<id column observed in the RoS fixture>"
HMLR_ID_COLUMN = "<id column observed in the HMLR fixture, historically INSPIREID>"
```

Fill the two pinned columns from the fixtures (`geopandas.read_file(...).columns`).

- [ ] **Step 3: Run tests** → 7 PASS. `pytest -q` + `ruff check .` green.

- [ ] **Step 4: Commit**

```bash
git add app/packs/uk/ingest/land.py tests/packs/test_land_parse.py
git commit -m "feat: cadastral parcel normalisation with CRS and validity discipline"
```

---

### Task 4: Land load job + `UKPack.land()` spatial query

**Files:**
- Create: `app/packs/uk/ingest/load_land.py`, `app/packs/uk/land.py`
- Modify: `app/packs/uk/__init__.py` (wire `land()`, remove the `land` assertion from the skeleton test the same way Task 9 of Phase 1 handled `grid`), `app/packs/uk/capability.py` (flip `land`), `tests/packs/test_uk_skeleton.py`
- Test: `tests/packs/test_uk_land_db.py` (`@pytest.mark.db`)

**Interfaces:**
- Consumes: `ParcelRecord`, `normalise_parcels`, pinned id columns (Task 3); `parcels` table (Task 1); `get_engine` (cached).
- Produces:
  - `load_records(engine, records) -> int` — upsert by `inspire_id`; geometry via `ST_Multi(ST_SetSRID(ST_GeomFromText(:wkt), 27700))` (records are already 27700, WKT from `geometry.wkt`).
  - CLI `python -m app.packs.uk.ingest.load_land <ros|hmlr> <path>` — reads via `geopandas.read_file(path)`, selects region/id-column/SourceRef by operator key (`ros` → REGION_SCOTLAND/`ROS_ID_COLUMN`/`sources.ROS_LAND`; `hmlr` → REGION_ENGLAND_WALES/`HMLR_ID_COLUMN`/`sources.HMLR_LAND`).
  - `parcels_at(engine, point) -> list[Parcel]` — `SELECT inspire_id, region, ST_AsBinary(geom) AS wkb, area_m2, tenure, source, as_of, (SELECT count(*) FROM parcel_titles pt WHERE pt.inspire_id = parcels.inspire_id) AS mapped_titles FROM parcels WHERE ST_Intersects(geom, ST_SetSRID(ST_MakePoint(:x,:y),27700))`.
  - `Parcel` construction (UK pack facts, in `land.py`):
    - `geometry`: `shapely.wkb.loads(row["wkb"])`
    - `area_m2`: `Sourced(area, "computed:shapely@27700 from " + source, HIGH, unit="m2", as_of=as_of)`
    - `tenure`: stored value if non-null; else region fact — `england_wales` → `Sourced("freehold", "HMLR INSPIRE dataset semantics (index polygons are freehold registered titles)", MEDIUM)`; `scotland` → `Sourced.absent(source)`
    - `title_count`: if `mapped_titles > 0` → `Sourced(mapped_titles, "parcel_titles mapping", MEDIUM)`; else `Sourced(1, "dataset semantics: one cadastral polygon = one registered plot", LOW)`
    - `current_use`, `developable_area_m2`: `Sourced.absent(source)` (Phase 4 territory)
    - `mode`: `Mode.GREENFIELD` with a code comment — mode classification is constraint-driven (Phase 4); greenfield is the conservative default for scoring gates.
  - `UKPack.land(point)` wired; capability `land` → `available=True, confidence=Confidence.HIGH, licence="OGL", cadence="monthly"` with notes naming both datasets.

- [ ] **Step 1: Write the failing DB tests** — `tests/packs/test_uk_land_db.py`:

```python
from datetime import date

import pytest
from shapely.geometry import MultiPolygon, Point, Polygon
from sqlalchemy import text

from app.core import registry
from app.core.models import Confidence
from app.packs.uk.ingest.land import REGION_ENGLAND_WALES, REGION_SCOTLAND, ParcelRecord
from app.packs.uk.ingest.load_land import load_records


def square(cx, cy, half=50.0):
    return MultiPolygon([Polygon([
        (cx - half, cy - half), (cx - half, cy + half),
        (cx + half, cy + half), (cx + half, cy - half),
    ])])


def rec(id_, cx, cy, region=REGION_SCOTLAND):
    g = square(cx, cy)
    return ParcelRecord(inspire_id=id_, region=region, geometry=g,
                        area_m2=g.area, source="test-src", as_of=date(2026, 7, 1))


@pytest.fixture
def seeded(db_engine):
    with db_engine.begin() as conn:
        conn.execute(text("DELETE FROM parcel_titles"))
        conn.execute(text("DELETE FROM parcels"))
    load_records(db_engine, [
        rec("ROS-1", 300_000, 700_000),
        rec("ROS-2", 300_060, 700_060),  # overlaps ROS-1's corner region? no — adjacent; point test uses centres
        rec("HMLR-1", 400_000, 300_000, region=REGION_ENGLAND_WALES),
    ])
    return db_engine


@pytest.mark.db
def test_point_resolves_to_containing_parcel_with_provenance(seeded):
    pack = registry.load("UK")
    parcels = pack.land(Point(300_000, 700_000))
    assert [p.id for p in parcels] == ["ROS-1"]
    p = parcels[0]
    assert p.area_m2.value == pytest.approx(10_000.0)
    assert p.area_m2.confidence is Confidence.HIGH
    assert p.tenure.is_absent  # Scotland: no tenure claim from INSPIRE polygons
    assert p.title_count.value == 1 and p.title_count.confidence is Confidence.LOW


@pytest.mark.db
def test_ew_parcel_carries_freehold_dataset_semantics(seeded):
    pack = registry.load("UK")
    p = pack.land(Point(400_000, 300_000))[0]
    assert p.tenure.value == "freehold"
    assert p.tenure.confidence is Confidence.MEDIUM


@pytest.mark.db
def test_mapped_titles_raise_title_count(seeded):
    with seeded.begin() as conn:
        conn.execute(text(
            "INSERT INTO parcel_titles (inspire_id, title_number, source) "
            "VALUES ('ROS-1','T1','test'), ('ROS-1','T2','test')"
        ))
    pack = registry.load("UK")
    p = pack.land(Point(300_000, 700_000))[0]
    assert p.title_count.value == 2
    assert p.title_count.confidence is Confidence.MEDIUM


@pytest.mark.db
def test_point_outside_all_parcels_returns_empty(seeded):
    pack = registry.load("UK")
    assert pack.land(Point(100_000, 100_000)) == []


@pytest.mark.db
def test_load_is_idempotent(seeded):
    n = load_records(seeded, [rec("ROS-1", 300_000, 700_000)])
    assert n == 1
    with seeded.connect() as conn:
        count = conn.execute(text("SELECT count(*) FROM parcels")).scalar()
    assert count == 3
```

RED → implement → GREEN.

- [ ] **Step 2: Implement `load_land.py`** (upsert SQL mirrors Phase 1 `load_grid.py`; parcel upsert sets region/geom/area_m2/source/as_of, `ingested_at = now()` on update; CLI prints `loaded N parcels (M skipped) from <path>`; open with `geopandas.read_file`).

- [ ] **Step 3: Implement `land.py`** per the Interfaces block above (single `_QUERY = text(...)`, `parcels_at` builds the canonical `Parcel`s; keep all dataset-semantics strings exactly as specified).

- [ ] **Step 4: Wire `UKPack.land`, flip capability, edit skeleton test** — remove the `pack.land(p) == []` assertion (land is a real layer now; add the explanatory comment like the grid edit did).

- [ ] **Step 5: CLI sanity against real fixtures**

```bash
python -m app.packs.uk.ingest.load_land ros tests/fixtures/uk/<ros fixture>
python -m app.packs.uk.ingest.load_land hmlr tests/fixtures/uk/<hmlr fixture>
```
Expected: `loaded N parcels` with N ≥ 3 each (this loads the DEV db — fine, it's real fixture data).

- [ ] **Step 6: Full checks + commit**

```bash
pytest -q && pytest -m db -v && ruff check .
git add app/packs/uk/ tests/packs/
git commit -m "feat: parcel load job and UKPack.land spatial query"
```

---

### Task 5: CCOD/OCOD ownership parse + load + title mapping loader

**Files:**
- Create: `app/packs/uk/ingest/ccod.py`, `app/packs/uk/ingest/load_ownership.py`, `app/packs/uk/ingest/load_parcel_titles.py`
- Test: `tests/packs/test_ccod_parse.py` (pure), `tests/packs/test_uk_ownership_db.py` (`@pytest.mark.db`, load-side only in this task)

**Interfaces:**
- Consumes: `ccod_sample.csv` + `CCOD_OWNERSHIP` ref (Task 2); `ownership_records`/`parcel_titles` tables (Task 1).
- Produces (in `app.packs.uk.ingest.ccod`):
  - `CcodColumnMap(title_number, proprietor_name_cols: tuple[str, ...], category_cols: tuple[str, ...], reg_no_cols: tuple[str, ...], country_cols: tuple[str, ...])` — the four proprietor column *groups* (CCOD publishes up to 4 proprietors per title as parallel column sets).
  - `OwnershipRecord(id, title_number, proprietor_name, proprietorship_category, company_reg_no, country_incorporated, dataset, source, as_of)` — one record per (title, proprietor slot) with a non-blank name; id = `f"{dataset}:{title}:{slot}"`.
  - `OwnershipParseResult(records, skipped)` — a row with a blank title number is skipped+counted; blank optional fields → `None` (never empty-string).
  - `parse_ccod_rows(rows, cmap, dataset, source, as_of) -> OwnershipParseResult`
  - `CCOD_COLUMNS: CcodColumnMap` pinned from the fixture header.
- Produces (loaders): `load_ownership.load_records(engine, records) -> int` (upsert by id) + CLI `<ccod|ocod> <csv>`; `load_parcel_titles.load_rows(engine, rows: list[dict], source, as_of) -> int` + CLI taking a CSV with headers `inspire_id,title_number` (this is the manually-curated / licensed-data seam — documented in the module docstring).

- [ ] **Step 1: Pure failing tests** — `tests/packs/test_ccod_parse.py` (synthetic rows via a small `SYNTH_MAP` with 2 proprietor slots, plus a fixture test with `CCOD_COLUMNS` against `ccod_sample.csv`): a title with two proprietors yields two records with slot-suffixed ids; blank title skipped+counted; blank reg-no → `None`; fixture parses ≥3 records. RED.

- [ ] **Step 2: Implement `ccod.py`** — iterate proprietor slots per row (`zip(cmap.proprietor_name_cols, cmap.category_cols, cmap.reg_no_cols, cmap.country_cols)`), emit a record per non-blank name; `_clean(raw) -> str | None` strips and maps `""` → `None`. Pin `CCOD_COLUMNS` from the fixture header. GREEN.

- [ ] **Step 3: Loaders + DB test** — `test_uk_ownership_db.py`: seed via `load_ownership.load_records` + `load_parcel_titles.load_rows`, assert row counts and idempotent upsert (mirror Phase 1 loader tests). RED → implement → GREEN.

- [ ] **Step 4: Checks + commit**

```bash
pytest -q && pytest -m db -v && ruff check .
git add app/packs/uk/ingest/ tests/packs/
git commit -m "feat: CCOD/OCOD ownership parsing and title-mapping loaders"
```

---

### Task 6: `UKPack.ownership()` — owners for a parcel

**Files:**
- Create: `app/packs/uk/ownership.py`
- Modify: `app/packs/uk/__init__.py` (wire `ownership()`), `app/packs/uk/capability.py` (flip `ownership`)
- Test: `tests/packs/test_uk_ownership_db.py` (extend)

**Interfaces:**
- Consumes: `parcel_titles` + `ownership_records` (Task 5); `Parcel` (Task 4); `Owner` model.
- Produces: `owners_for(engine, parcel) -> list[Owner]`:
  - Query joins `parcel_titles` → `ownership_records` on the parcel's `inspire_id` (parcel.id).
  - `Owner.name = Sourced(name, source, MEDIUM, as_of=as_of)` (spec §8.1 rates ownership confidence Medium); `entity_type` from `proprietorship_category` (or absent); `resolved_group = Sourced.absent("resolution on demand — query.resolve")` (filled at the tool layer, Task 8); `contactability = Sourced.absent(source)`.
  - No mapping rows → `[]` (ABSENT-style degradation; the capability notes say why).
- `UKPack.ownership(parcel)` wired; capability `ownership` → `available=True, confidence=Confidence.LOW`, `cost="CCOD/OCOD registration-gated; per-title lookups ~GBP3"`, notes: "records ingested by title; parcel→title mapping sparse until licensed data — expect [] for unmapped parcels".
- Skeleton test: the `ownership` stub was never asserted in `test_uk_skeleton_layers_return_empty_not_error` (Phase 1 review noted this) — verify, no edit expected.

- [ ] **Step 1: Failing DB test** (extend `test_uk_ownership_db.py`): seed a parcel (`load_land.load_records`), ownership records for titles T1/T2 (two proprietors on T1), mapping rows; assert `pack.ownership(parcel)` returns 3 `Owner`s with `name.confidence is MEDIUM`, `resolved_group.is_absent`; assert unmapped parcel → `[]`. RED.

- [ ] **Step 2: Implement + wire + flip capability.** GREEN.

- [ ] **Step 3: Checks + commit**

```bash
pytest -q && pytest -m db -v && ruff check .
git add app/packs/uk/ tests/packs/
git commit -m "feat: UKPack.ownership via title-mapping join"
```

---

### Task 7: LLM entity resolution (`app/query/resolve.py`)

The first LLM code in the repo. Judgment only — the resolver clusters proprietor names into beneficial groups; it never emits a number.

**Files:**
- Create: `app/query/__init__.py`, `app/query/resolve.py`
- Test: `tests/query/test_resolve.py` (+ `tests/query/__init__.py`), one `@pytest.mark.llm` live test

**Interfaces:**
- Produces:
  - `ResolvedGroup(group_name: str, members: tuple[str, ...], confidence: Confidence, rationale: str)` (frozen dataclass)
  - `EntityResolver(complete: Callable[[str], str])` — `complete` takes a prompt string, returns the model's text. `.resolve(names: list[str]) -> list[ResolvedGroup]`:
    - `[]` in → `[]` out, no LLM call.
    - Builds the prompt (template below), parses the reply as strict JSON (tolerating a fenced ```json block), validates: every member must be one of the input names (case-exact); names the model omitted are appended as singleton groups with `Confidence.LOW` and rationale `"not clustered by resolver"`; unknown members are dropped; invalid JSON or wrong shape raises `ResolutionError`.
    - Confidence strings map to the `Confidence` enum; anything else → `ResolutionError`.
  - `ResolutionError(RuntimeError)`
  - `EntityResolver.from_env() -> EntityResolver` — constructs the Anthropic client (SDK reads `ANTHROPIC_API_KEY` from env); model id from `RESOLVE_MODEL` env var, defaulting to the current Haiku-class model id (**implementation note: confirm the exact current model id from the Anthropic docs/SDK at build time — cheap tier for entity resolution per spec §3**); `max_tokens=1024`.
- Prompt template (module constant `PROMPT_TEMPLATE`):

```python
PROMPT_TEMPLATE = """You are resolving registered land-owner names into beneficial ownership groups.

Cluster the proprietor names below into groups that likely share a beneficial owner
(e.g. SPVs, holdcos, and subsidiaries of the same parent). Only use evidence in the
names themselves (shared distinctive tokens, numbered SPV patterns, group suffixes).
Do not invent facts. Every input name must appear in exactly one group.

Return ONLY a JSON object, no prose:
{{"groups": [{{"group_name": "<representative name>", "members": ["<name>", ...],
  "confidence": "high" | "medium" | "low", "rationale": "<one sentence>"}}]}}

Proprietor names:
{names}
"""
```

- [ ] **Step 1: Failing unit tests** — `tests/query/test_resolve.py` with a fake `complete`:

```python
import json

import pytest

from app.core.models import Confidence
from app.query.resolve import EntityResolver, ResolutionError


def fake(reply):
    return EntityResolver(complete=lambda prompt: reply)


def test_empty_input_no_call():
    calls = []
    r = EntityResolver(complete=lambda p: calls.append(p) or "")
    assert r.resolve([]) == []
    assert calls == []


def test_clusters_parse_and_map_confidence():
    reply = json.dumps({"groups": [{
        "group_name": "Alpha Group",
        "members": ["ALPHA WIND 1 LTD", "ALPHA WIND 2 LTD"],
        "confidence": "high",
        "rationale": "numbered SPVs sharing the ALPHA WIND stem",
    }]})
    groups = fake(reply).resolve(["ALPHA WIND 1 LTD", "ALPHA WIND 2 LTD"])
    assert groups[0].confidence is Confidence.HIGH
    assert set(groups[0].members) == {"ALPHA WIND 1 LTD", "ALPHA WIND 2 LTD"}


def test_fenced_json_block_tolerated():
    reply = '```json\n{"groups": [{"group_name": "X", "members": ["X LTD"], "confidence": "low", "rationale": "r"}]}\n```'
    assert fake(reply).resolve(["X LTD"])[0].group_name == "X"


def test_omitted_names_become_low_singletons():
    reply = json.dumps({"groups": [{"group_name": "X", "members": ["X LTD"],
                                    "confidence": "medium", "rationale": "r"}]})
    groups = fake(reply).resolve(["X LTD", "ORPHAN LTD"])
    orphan = next(g for g in groups if "ORPHAN LTD" in g.members)
    assert orphan.confidence is Confidence.LOW


def test_hallucinated_members_dropped():
    reply = json.dumps({"groups": [{"group_name": "X", "members": ["X LTD", "MADE UP LTD"],
                                    "confidence": "high", "rationale": "r"}]})
    groups = fake(reply).resolve(["X LTD"])
    assert all("MADE UP LTD" not in g.members for g in groups)


def test_garbage_reply_raises():
    with pytest.raises(ResolutionError):
        fake("I think they are related companies.").resolve(["X LTD"])


def test_bad_confidence_raises():
    reply = json.dumps({"groups": [{"group_name": "X", "members": ["X LTD"],
                                    "confidence": "certain", "rationale": "r"}]})
    with pytest.raises(ResolutionError):
        fake(reply).resolve(["X LTD"])
```

Plus the opt-in live test:

```python
import os


@pytest.mark.llm
def test_live_resolution_clusters_obvious_spvs():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        pytest.skip("no ANTHROPIC_API_KEY")
    r = EntityResolver.from_env()
    groups = r.resolve(["GREENFIELD ENERGY 1 LIMITED", "GREENFIELD ENERGY 2 LIMITED",
                        "UNRELATED BAKERY LTD"])
    joined = next(g for g in groups if "GREENFIELD ENERGY 1 LIMITED" in g.members)
    assert "GREENFIELD ENERGY 2 LIMITED" in joined.members
    assert all("UNRELATED BAKERY LTD" not in g.members or len(g.members) == 1 for g in groups)
```

RED → implement → GREEN (unit tests; the llm test is deselected by default).

- [ ] **Step 2: Implement `resolve.py`** per the Interfaces block (JSON extraction helper strips an optional ```json fence; validation exactly as specified — the guarantees the unit tests pin are the contract).

- [ ] **Step 3: Checks + commit**

```bash
pytest -q && ruff check .
git add app/query/ tests/query/
git commit -m "feat: LLM entity resolution behind injectable completion boundary"
```

---

### Task 8: `land_ownership()` tool + Phase 2 acceptance

**Files:**
- Modify: `app/core/tools.py` (add `land_ownership`), `README.md` (Usage extension)
- Test: `tests/core/test_tools_land_db.py` (`@pytest.mark.db`)

**Interfaces:**
- Consumes: `UKPack.land/ownership` (Tasks 4/6), `EntityResolver` (Task 7 — passed IN, tools never constructs a live client).
- Produces: `land_ownership(country: str, lat: float, lon: float, resolver=None) -> dict`:
  - Serialises: `country`, `land_capability`, `ownership_capability`, `multi_parcel_point` (bool: >1 parcel at the point — the multi-title/assembly flag at point level), `parcels: [...]` — each with `id`, `region`-free canonical fields (`area_m2`, `tenure`, `title_count`, `current_use`, `developable_area_m2` all `_sourced`-serialised), `mode`, `owners: [...]` (`name`, `entity_type`, `resolved_group`, `contactability` serialised), and `resolved_groups: [...]` (`group_name`, `members`, `confidence`, `rationale`) — computed by calling `resolver.resolve(owner names)` per parcel when a resolver is given and names exist, else `[]`.
  - Geometry itself is NOT serialised in this tool (a map layer is Phase 6's concern); `area_m2` carries the size.
  - The core stays LLM-free: `resolver` is an argument; `app/core/tools.py` must not import `anthropic` or `app.query` (a duck-typed `resolver.resolve(names)` call keeps core decoupled — pass `None` and groups are simply `[]`).
- README `## Usage` gains a land example (real fixture coordinates — pick a centroid from the loaded RoS fixture parcels, same discipline as Phase 1's example).

- [ ] **Step 1: Failing DB test** — `tests/core/test_tools_land_db.py`: seed one parcel + two mapped titles with three proprietors (reuse Task 6's seeding helpers); a `FakeResolver` class with `resolve(names)` returning one `ResolvedGroup`-shaped object clustering two names; assert the tool output: `multi_parcel_point is False`, parcel `title_count` value 2, three serialised owners, `resolved_groups[0]["confidence"] == "high"`, and that with `resolver=None` the groups list is `[]` but owners still serialise. RED.

- [ ] **Step 2: Implement `land_ownership` in `tools.py`** (reuse `_sourced`; keep the function under ~60 lines by extracting `_owner(o)` and `_parcel(p, owners, groups)` helpers).

- [ ] **Step 3: Acceptance run against real fixture data**

```bash
python -m app.packs.uk.ingest.load_land ros tests/fixtures/uk/<ros fixture>
# pick a real parcel centroid:
docker-compose exec -T db psql -U rtb -d rtb -tc \
  "SELECT inspire_id, ST_X(ST_Centroid(geom)), ST_Y(ST_Centroid(geom)) FROM parcels WHERE region='scotland' LIMIT 3;"
# convert one centroid to lat/lon (pyproj 27700→4326) and call:
python -c "from app.core.tools import land_ownership; import json; \
  print(json.dumps(land_ownership('UK', lat=<lat>, lon=<lon>), indent=2))"
```
Expected: the parcel returns with geometry-derived area + tenure/title_count provenance. Ownership will be `[]` for real RoS parcels (no licensed mapping) — that IS the documented graceful degradation; the DB test proves the mapped path. Record the real coordinates in README.

**Phase 2 acceptance (spec §10):** point → parcel(s) with geometry/area/tenure ✅; ownership → beneficial group with confidence ✅ (mapped-title path + resolver, live LLM optional); multi-title parcels flagged ✅ (`title_count` + `multi_parcel_point`).

- [ ] **Step 4: Full checks + commit**

```bash
pytest -q && pytest -m db -v && ruff check .
git add app/core/tools.py tests/core/ README.md
git commit -m "feat: land_ownership tool (Phase 2 acceptance)"
```

---

## Deferred to later plans

| Item | Where |
|---|---|
| Constraint-driven `mode`/`current_use`/`developable_area` | Phase 4 |
| Real fibre/generation layers, overlays | Phase 3 |
| Licensed National Polygon Service / per-title lookups to densify `parcel_titles` | Owner decision (spec §12 cost) |
| Persisting resolution results (cache table) | When resolution volume justifies it |
| `Site` model + credit pack | Phase 5 |
| The Phase 0–1 deferral list above | Phases 3–4 as annotated |
