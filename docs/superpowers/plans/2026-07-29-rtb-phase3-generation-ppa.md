# RTB Phase 3 — Generation (REPD) + PPA Route Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ingest the DESNZ Renewable Energy Planning Database into a `generation_assets` layer and wire a distance-gated PPA / private-wire route into the power engine.

**Architecture:** Mirrors the Phase 1 grid layer exactly — a pure parse module (`ingest/repd.py`), a CLI loader (`ingest/load_generation.py`), and a PostGIS spatial query (`generation.py`) that returns canonical `GenerationAsset`s with distance computed in SQL. The engine gains a private-wire range gate and a per-km wire cost term, both driven entirely by the `ScoringProfile`. Subsidy regime is derived only where REPD actually populates it; a blank maps to ABSENT, never `merchant`.

**Tech Stack:** Python 3.12, SQLAlchemy 2.0 Core (raw `text()` SQL, no ORM), PostGIS 3.4, Alembic, shapely, pyproj, pytest.

**Design doc:** `docs/superpowers/specs/2026-07-29-rtb-phase3-generation-ppa-design.md` — read it before starting. Section references below (§2, §5.3, etc.) point at it.

## Global Constraints

- **Provenance discipline (spec §11).** Every data-derived value is a `Sourced[T]` with `source`, `confidence`, and (where known) `as_of`. A missing value is `Confidence.ABSENT`, **never** a zero, empty string, or fabricated default.
- **Core purity.** `app/core/**` must never import `app/packs/**`, `anthropic`, or `app/query/**`. Pinned by `tests/core/test_core_purity.py`.
- **All tunables live in `ScoringProfile`.** No country facts, cost figures, radii, or technology vocabularies inside `app/core/engine/**`.
- **Packs own all normalisation** — CRS, units, vocabulary, encoding.
- **A blank REPD subsidy column maps to ABSENT, never `"merchant"`.** 91.3% of operational wind/solar rows have no subsidy field (93.2% in Scotland); treating blank as merchant would mislabel ~93% of Scottish candidates as strong PPA counterparties. This is the single most important correctness rule in the phase.
- **Line length 100** (`ruff`, `target-version = "py312"`).
- **Every task ends with the full non-db suite green:** `pytest -q` (which defaults to `-m 'not db and not llm'`) and `ruff check .`.
- **DB tests require colima:** `colima start && docker-compose up -d db` before `pytest -m db`.
- Commit at the end of every task. Never bundle two tasks into one commit.

---

## File Structure

**Created:**

| File | Responsibility |
|---|---|
| `app/packs/uk/ingest/repd.py` | Pure REPD parse: column map, vocabulary normalisation, subsidy derivation. No I/O, no DB. |
| `app/packs/uk/ingest/load_generation.py` | CLI + idempotent upsert into `generation_assets`. Owns the cp1252 encoding pin. |
| `app/packs/uk/generation.py` | PostGIS spatial query → `list[GenerationAsset]`. Owns query-time offtake derivation. |
| `app/db/migrations/versions/<hash>_generation_assets.py` | `generation_assets` table + GIST index. |
| `tests/fixtures/uk/repd_sample.csv` | 10 real REPD rows, cp1252, header byte-exact. |
| `tests/packs/test_repd_parse.py` | Parse unit tests. |
| `tests/packs/test_uk_generation_db.py` | Spatial query DB tests. |
| `tests/core/test_tools_generation_db.py` | `power_options` e2e acceptance. |

**Modified:**

| File | Change |
|---|---|
| `app/core/pack.py` | `ScoringProfile.search_radii` field. |
| `app/core/models.py` | `GenerationAsset.distance_m`. |
| `app/core/engine/power_strategy.py` | Eligibility + distance gate + per-km cost. |
| `app/core/tools.py` | Radii from profile; `_fill_resolved_groups`; surface generation. |
| `app/packs/uk/scoring.py` | `search_radii` + three `ppa_private_wire` keys. |
| `app/packs/uk/sources.py` | `REPD_GENERATION` SourceRef. |
| `app/packs/uk/capability.py` | Flip `generation`; reword stale `queue` note. |
| `app/packs/uk/land.py` | `ORDER BY inspire_id`. |
| `app/packs/uk/__init__.py` | Real `generation()`; profile-resolved grid radius. |
| `app/query/resolve.py` | Reject ABSENT confidence; drop dead catch; injection comment. |
| `tests/engine/test_power_strategy.py` | Helper gains `distance_m`; new gate tests. |
| `tests/packs/test_uk_skeleton.py` | `generation` no longer a skeleton layer. |
| `tests/query/test_resolve.py` | ABSENT-rejection test. |
| `tests/core/test_core_purity.py` | Docstring wording carry. |
| `tests/core/test_tools_land_db.py` | `resolved_group` fill assertions. |
| `tests/packs/test_uk_land_db.py` | Deterministic parcel ordering test. |

---

## Task 1: Carried-deferral cleanup + profile keys

Clears the Phase 0–2 correctness carries and lands every new `ScoringProfile` key, so later tasks only add features. No REPD code here.

**Files:**
- Modify: `app/query/resolve.py:132-135` (confidence validation), `app/query/resolve.py:1-11` (docstring)
- Modify: `app/core/pack.py:69-77` (`ScoringProfile`)
- Modify: `app/packs/uk/scoring.py:10-43`
- Modify: `app/packs/uk/land.py:11-20` (`_QUERY`)
- Modify: `app/core/tools.py:6` (imports), `app/core/tools.py:45-70` (`power_options`), `app/core/tools.py:104-127` (`land_ownership`)
- Modify: `app/packs/uk/capability.py:29-33` (queue note)
- Modify: `tests/core/test_core_purity.py:1-5` (docstring)
- Test: `tests/query/test_resolve.py`, `tests/packs/test_uk_land_db.py`, `tests/core/test_tools_land_db.py`

**Interfaces:**
- Produces: `ScoringProfile.search_radii: dict[str, float]` with keys `"grid"` and `"generation"`; `power_routes["ppa_private_wire"]` keys `max_private_wire_m: float`, `cost_per_km_wire: float`, `eligible_technologies: tuple[str, ...]`. Tasks 5 and 6 read all of these.
- Produces: `app/core/tools.py::_fill_resolved_groups(owners: list[Owner], groups: list[Any]) -> list[Owner]`.

- [ ] **Step 1: Write the failing test for ABSENT resolver confidence**

Append to `tests/query/test_resolve.py`:

```python
def test_absent_confidence_is_rejected():
    """ABSENT means "no data". A group the model asserted into existence cannot
    simultaneously have absent confidence -- per spec §11, ABSENT is reserved
    for missing layers, not for low-quality assertions."""
    reply = json.dumps({"groups": [{
        "group_name": "ALPHA GROUP", "members": ["ALPHA LTD"],
        "confidence": "absent", "rationale": "unsure",
    }]})
    resolver = EntityResolver(complete=lambda _: reply)
    with pytest.raises(ResolutionError, match="ABSENT"):
        resolver.resolve(["ALPHA LTD"])
```

Check the file's existing imports first — it needs `json`, `pytest`, `EntityResolver`, and `ResolutionError`. Add only what is missing.

- [ ] **Step 2: Run it to confirm it fails**

Run: `pytest tests/query/test_resolve.py::test_absent_confidence_is_rejected -v`
Expected: FAIL — currently `Confidence("absent")` is accepted, so no exception is raised (`DID NOT RAISE`).

- [ ] **Step 3: Reject ABSENT and drop the dead `TypeError` catch**

In `app/query/resolve.py`, replace lines 132-135:

```python
            try:
                confidence = Confidence(confidence_raw)
            except (ValueError, TypeError) as exc:
                raise ResolutionError(f"unknown confidence value: {confidence_raw!r}") from exc
```

with:

```python
            # `Confidence(x)` raises ValueError for every bad input, including
            # unhashable ones (Python's EnumMeta converts the internal TypeError),
            # so a TypeError arm here would be dead code.
            try:
                confidence = Confidence(confidence_raw)
            except ValueError as exc:
                raise ResolutionError(f"unknown confidence value: {confidence_raw!r}") from exc
            if confidence is Confidence.ABSENT:
                raise ResolutionError(
                    "resolver may not report ABSENT confidence for a group: ABSENT is "
                    "reserved for missing data, not for a low-confidence assertion"
                )
```

- [ ] **Step 4: Add the prompt-injection acknowledgment comment**

In `app/query/resolve.py`, append this paragraph to the module docstring (after the existing "The Anthropic SDK is imported only inside..." sentence, before the closing `"""`):

```
Prompt-injection posture: proprietor names come from CCOD/OCOD, a registry
third parties can write into (a company can be named to read as an
instruction). Those names are interpolated into PROMPT_TEMPLATE, so the
model's reply must never be trusted as authority. Containment is structural
rather than filter-based: the reply may only yield strings that already
appear case-exact in the caller-supplied `names`, plus one of four
`Confidence` values, and it can never emit a number. A hostile name can
therefore mis-cluster a group, but cannot introduce an entity, a figure, or
an instruction into any downstream output.
```

- [ ] **Step 5: Run the resolver tests**

Run: `pytest tests/query/test_resolve.py -v`
Expected: PASS, including the new test. If a pre-existing test asserted `"absent"` was accepted, that test encoded the bug — update it and note the change in the commit body.

- [ ] **Step 6: Write the failing test for deterministic parcel ordering**

Append to `tests/packs/test_uk_land_db.py`:

```python
@pytest.mark.db
def test_multi_parcel_point_returns_deterministic_order(seeded):
    """Two parcels covering the same point must come back in a stable order.
    Without ORDER BY, Postgres may return either sequence, making
    `parcels[0]` and the multi_parcel_point path non-reproducible."""
    load_records(seeded, [
        rec("ORD-B", 320_000, 720_000),
        rec("ORD-A", 320_000, 720_000),  # identical geometry, id sorts first
    ])
    pack = registry.load("UK")
    ids = [p.id for p in pack.land(Point(320_000, 720_000))]
    assert ids == ["ORD-A", "ORD-B"]
```

- [ ] **Step 7: Run it to confirm it fails**

Run: `pytest tests/packs/test_uk_land_db.py::test_multi_parcel_point_returns_deterministic_order -v -m db`
Expected: FAIL or flaky-pass. Without `ORDER BY` the sequence is unspecified; insertion order commonly yields `["ORD-B", "ORD-A"]`. If it passes by luck, the assertion is still correct — proceed to Step 8 and rely on it as a regression pin.

- [ ] **Step 8: Add `ORDER BY inspire_id`**

In `app/packs/uk/land.py`, change the `_QUERY` `WHERE` clause (line 18) so the statement ends:

```python
    FROM parcels
    WHERE ST_Intersects(geom, ST_SetSRID(ST_MakePoint(:x, :y), 27700))
    ORDER BY inspire_id
    """
```

- [ ] **Step 9: Run it to confirm it passes**

Run: `pytest tests/packs/test_uk_land_db.py -v -m db`
Expected: PASS (all tests in the file).

- [ ] **Step 10: Add `search_radii` to `ScoringProfile`**

In `app/core/pack.py`, replace the `ScoringProfile` class body (lines 69-77) with:

```python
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
```

- [ ] **Step 11: Populate the new profile keys**

In `app/packs/uk/scoring.py`, replace the `ppa_private_wire` entry inside `power_routes` with:

```python
            "ppa_private_wire": {
                "viable": True, "firm": False, "cost_per_mw": 350_000,
                # Wire length dominates private-wire economics, so cost carries a
                # per-km term and candidacy is gated on a maximum run. Both are
                # indicative LOW-confidence defaults pending owner calibration
                # against real wayleave/cable comps (spec §12).
                "cost_per_km_wire": 400_000,
                "max_private_wire_m": 10_000.0,
                # Which technologies can physically host a private wire to an
                # onshore load. Offshore wind is excluded on commercial grounds:
                # it lands at an onshore substation, and its REPD coordinates sit
                # offshore, so a naive distance test would admit it wrongly.
                "eligible_technologies": ("onshore_wind", "solar"),
                "notes": "strong in Scotland; intermittent — needs firming",
            },
```

and add `search_radii` as the final argument to `ScoringProfile(...)`:

```python
        search_radii={
            # Metres. Search radii are intentionally wider than
            # power_routes["ppa_private_wire"]["max_private_wire_m"] so nearby
            # generation is surfaced as context even when it cannot host a wire.
            "grid": 20_000.0,
            "generation": 20_000.0,
        },
```

- [ ] **Step 12: Read radii from the profile in `tools.py`**

In `app/core/tools.py`, inside `power_options`, replace lines 51-52:

```python
    nodes = pack.grid(point)
    generation = pack.generation(point, radius_m=10_000.0)  # [] until Phase 3
```

with:

```python
    nodes = pack.grid(point)
    generation = pack.generation(point, radius_m=pack.scoring.search_radii["generation"])
```

`pack.grid()` is left argument-free on purpose: the `CountryPack` protocol declares
`grid(self, point)` with no radius, so passing one here would break a pack that
implements the bare signature. `UKPack.grid` resolves its own radius from the profile
(Task 6).

- [ ] **Step 13: Write the failing test for the `resolved_group` fill**

In `tests/core/test_tools_land_db.py`, append to `test_land_ownership_with_resolver_clusters_owners`:

```python
    # Owner.resolved_group must be filled from the resolver's groups. Phase 2
    # Task 6 promised this at the tool layer and Task 8 never delivered it, so
    # resolved_group was ABSENT on every owner even when clustering succeeded.
    by_name = {o["name"]["value"]: o for o in parcel["owners"]}
    assert by_name["ALPHA LTD"]["resolved_group"]["value"] == "ALPHA/BETA GROUP"
    assert by_name["ALPHA LTD"]["resolved_group"]["confidence"] == "high"
    assert by_name["BETA LLP"]["resolved_group"]["value"] == "ALPHA/BETA GROUP"
    # GAMMA PLC is in no returned group, so it stays honestly ABSENT.
    assert by_name["GAMMA PLC"]["resolved_group"]["value"] is None
    assert by_name["GAMMA PLC"]["resolved_group"]["confidence"] == "absent"
```

- [ ] **Step 14: Run it to confirm it fails**

Run: `pytest tests/core/test_tools_land_db.py -v -m db`
Expected: FAIL — `resolved_group.value` is `None` for `ALPHA LTD`, because `owners_for` sets `Sourced.absent(...)` and nothing overwrites it.

- [ ] **Step 15: Implement `_fill_resolved_groups`**

In `app/core/tools.py`, change the import on line 6 to include `replace`:

```python
from dataclasses import asdict, replace
```

Add this function immediately above `def land_ownership(`:

```python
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
```

Then in `land_ownership`, replace the loop body (lines 115-119):

```python
    for p in parcels:
        owners = pack.ownership(p)
        names = [o.name.value for o in owners if o.name.value]
        groups = resolver.resolve(names) if resolver is not None and names else []
        parcel_dicts.append(_parcel(p, owners, groups))
```

with:

```python
    for p in parcels:
        owners = pack.ownership(p)
        names = [o.name.value for o in owners if o.name.value]
        groups = resolver.resolve(names) if resolver is not None and names else []
        parcel_dicts.append(_parcel(p, _fill_resolved_groups(owners, groups), groups))
```

- [ ] **Step 16: Run it to confirm it passes**

Run: `pytest tests/core/test_tools_land_db.py -v -m db`
Expected: PASS — both tests. The `resolver=None` test still sees ABSENT, since `groups` is `[]`.

- [ ] **Step 17: Reword the two stale docstrings/notes**

In `app/packs/uk/capability.py`, change the `queue` layer's `notes` (line 32) from:

```python
                notes="NESO register; deterministic site-name match only until Phase 2 resolve",
```

to:

```python
                notes="NESO register; deterministic site-name match only until the "
                "queue-matching rework (token-set matching + SPEN GSP/BSP node identity), "
                "scheduled pre-Phase 4",
```

In `tests/core/test_core_purity.py`, change the docstring's second sentence so it names all three forbidden boundaries rather than only packs:

```python
"""Pin the architecture's most valuable invariant: app/core never statically
imports app/packs, the Anthropic SDK, or app/query. Country facts must only ever
reach core through the pack contract (app.core.pack.CountryPack) via
app.core.registry's dynamic import_module lookup -- never a static
`from app.packs import ...`; LLM access must stay behind an injected boundary.
"""
```

- [ ] **Step 18: Run the full suite and lint**

Run: `pytest -q && ruff check .`
Expected: 68 passed (unit suite unchanged in count except the one new resolver test → 69), lint clean.

Then run: `pytest -q -m db`
Expected: 22 passed + the 1 new ordering test → 23, plus the extended `test_tools_land_db` assertions.

- [ ] **Step 19: Commit**

```bash
git add app/query/resolve.py app/core/pack.py app/core/tools.py app/packs/uk/scoring.py \
        app/packs/uk/land.py app/packs/uk/capability.py tests/query/test_resolve.py \
        tests/packs/test_uk_land_db.py tests/core/test_tools_land_db.py \
        tests/core/test_core_purity.py
git commit -m "fix: clear Phase 0-2 correctness carries; add Phase 3 profile keys

- resolver rejects ABSENT as a group confidence; dead TypeError arm removed
- Owner.resolved_group filled at the tool layer (Phase 2 Task 6 gap)
- parcels query gains ORDER BY inspire_id (deterministic multi-parcel order)
- ScoringProfile.search_radii retires the radius_m=10_000 literal in tools.py
- ppa_private_wire gains max_private_wire_m/cost_per_km_wire/eligible_technologies
- prompt-injection posture documented in resolve.py"
```

---

## Task 2: Pin the REPD source and build the real fixture

**Files:**
- Modify: `app/packs/uk/sources.py` (append `REPD_GENERATION`)
- Create: `tests/fixtures/uk/repd_sample.csv`
- Test: `tests/packs/test_uk_sources.py`

**Interfaces:**
- Produces: `app.packs.uk.sources.REPD_GENERATION: SourceRef` — Task 4's loader reads `.dataset` and `.retrieved`.
- Produces: `tests/fixtures/uk/repd_sample.csv` — cp1252, header byte-exact. Tasks 3, 4 and 6 all read it. **Landed as 11 rows, not 10:** Step 6's contingency fired because the original Ref-ID set was entirely ASCII, which would have made the cp1252 regression test vacuous. Ref ID `14` (Chilton Energy Plant, operational biomass, carries a `0xA0` byte) was added. One row (`1613`) is skipped for missing coordinates, so the fixture yields **10 parsed records**.

- [ ] **Step 1: Download the source extract to a scratch path**

```bash
curl -sS -L -o /tmp/repd_full.csv \
  "https://assets.publishing.service.gov.uk/media/69fc56908cc72d2f863ea58d/REPD_publication_Q1_2026.csv"
ls -la /tmp/repd_full.csv
```

Expected: ~4.95 MB. If this 404s, re-resolve from
`https://www.gov.uk/government/publications/renewable-energy-planning-database-monthly-extract`
(note the slug says `monthly` though the dataset is quarterly; a
`.../renewable-energy-planning-database-quarterly-extract` page also exists) and update
the URL and `retrieved` date in Step 4.

- [ ] **Step 2: Verify the pinned facts still hold**

```bash
python - <<'PY'
import csv, itertools
try:
    with open("/tmp/repd_full.csv", encoding="utf-8-sig") as f:
        next(csv.reader(f))
    raise SystemExit("UNEXPECTED: file decoded as UTF-8; re-check the encoding pin")
except UnicodeDecodeError as e:
    print("cp1252 pin holds — utf-8 fails as expected:", e)
with open("/tmp/repd_full.csv", encoding="cp1252", newline="") as f:
    rows = list(csv.reader(f))
header = rows[0]
print("columns:", len(header), "rows:", len(rows) - 1)
for c in ("Ref ID", "Technology Type", "Development Status (short)",
          "Installed Capacity (MWelec)", "X-coordinate", "Y-coordinate",
          "CfD Allocation Round", "CfD Capacity (MW)", "RO Banding (ROC/MWh)",
          "FiT Tariff (p/kWh)", "Record Last Updated (dd/mm/yyyy)",
          "Operator (or Applicant)", "Site Name"):
    assert c in header, f"MISSING COLUMN: {c}"
print("all required columns present")
PY
```

Expected: the UTF-8 attempt fails, 53 columns, 14316 rows, all required columns present.
If the column count or any name has changed, **stop** — the design's column map is stale and
the pin in Step 4 must be re-derived before continuing.

- [ ] **Step 3: Extract the fixture**

```bash
python - <<'PY'
import csv
SRC, DST = "/tmp/repd_full.csv", "tests/fixtures/uk/repd_sample.csv"
# Chosen so one fixture covers every parse branch:
#   3581 Lochelbank Wind Farm II  - onshore wind, operational, 9.6MW,  8.67km, blank subsidy
#   1930 Errol Estate             - solar,        operational, 13.0MW, 9.41km, blank subsidy
#   4817 Binn Eco Park            - onshore wind, operational, 10.0MW, 10.47km, RO Banding 0.9
#   7347 Aviva Headquarters       - solar,        operational, 1.8MW  (sub-target capacity)
#   7287 Perth Wastewater         - solar,        operational, 0.4MW  (sub-target capacity)
#   2521 Beatrice                 - OFFSHORE wind, operational, CfD Capacity 664 -> cfd regime
#   1198 Upper Clayhill Farm      - solar, RO Banding 1.4 AND FiT 6.38 -> roc>fit precedence
#  15205 Worthing Heat Network    - Technology Type 'Unknown' + blank capacity
#   6848 Foula Community          - Battery, operational, blank capacity
#   1613 Sainsbury's Stores       - operational but NO X-coordinate -> skip rule
KEEP = {"3581", "1930", "4817", "7347", "7287",
        "2521", "1198", "15205", "6848", "1613"}
with open(SRC, encoding="cp1252", newline="") as f:
    raw_header = f.readline()          # byte-exact header, no csv requoting
with open(SRC, encoding="cp1252", newline="") as f:
    reader = csv.reader(f)
    header = next(reader)
    idx = header.index("Ref ID")
    kept = [r for r in reader if r[idx].strip() in KEEP]
assert len(kept) == len(KEEP), f"expected {len(KEEP)} rows, matched {len(kept)}"
with open(DST, "w", encoding="cp1252", newline="") as out:
    out.write(raw_header)
    csv.writer(out).writerows(kept)
print(f"wrote {DST}: {len(kept)} rows")
PY
```

Expected: `wrote tests/fixtures/uk/repd_sample.csv: 10 rows`.

- [ ] **Step 4: Pin the SourceRef**

Append to `app/packs/uk/sources.py`:

```python
REPD_GENERATION = SourceRef(
    key="repd_generation",
    dataset="Renewable Energy Planning Database (REPD) -- Q1 2026 extract "
    "(published 2026-05-06)",
    url=(
        "https://assets.publishing.service.gov.uk/media/69fc56908cc72d2f863ea58d/"
        "REPD_publication_Q1_2026.csv"
    ),
    licence="Open Government Licence v3.0 (DESNZ)",
    retrieved=date(2026, 7, 29),
    notes=(
        "DESNZ planning tracker for all UK renewable electricity and CHP projects "
        "above 150kW (threshold lowered from 1MW in 2021). Landing page for "
        "re-resolution: https://www.gov.uk/government/publications/"
        "renewable-energy-planning-database-monthly-extract -- note the slug still "
        "says 'monthly' although the dataset is published QUARTERLY (a "
        "'-quarterly-extract' page also exists); check both if the asset URL 404s. "
        "Verified 2026-07-29: 14,316 rows, 53 columns, 4.72MB. "
        "ENCODING: cp1252, NOT UTF-8 -- decoding as 'utf-8'/'utf-8-sig' hard-fails "
        "on byte 0xa0 at position 5457. Open with encoding='cp1252'. "
        "COORDINATES: 'X-coordinate'/'Y-coordinate' are OSGB eastings/northings, "
        "i.e. EPSG:27700 already -- the pack working CRS, so no reprojection is "
        "needed (unlike SSEN's lat/lon). 99.9% populated on operational wind/solar; "
        "27 rows UK-wide have none and must be skipped, never defaulted to 0,0. "
        "IDs: 'Ref ID' is unique and non-blank across all 14,316 rows -- safe as a "
        "primary key. 'Record Last Updated (dd/mm/yyyy)' is 100% populated and "
        "parseable, spanning 2001-05-05..2026-04-24, so it carries real per-row "
        "as_of freshness rather than a single dataset vintage. "
        "VOCABULARY: 25 distinct 'Technology Type' values including a literal "
        "'Unknown' (must map to ABSENT, never guessed) and 15 distinct "
        "'Development Status (short)' values. "
        "SUBSIDY SPARSITY -- the reason offtake availability must never gate a "
        "power route: on operational wind+solar (n=2219) the four subsidy columns "
        "are populated at 6.1% (RO Banding), 2.9% (FiT Tariff), 2.6% (CfD "
        "Allocation Round) and 2.6% (CfD Capacity); only 8.7% have ANY of them, so "
        "91.3% are blank -- 93.2% in Scotland (368 of 395). A blank therefore means "
        "'not recorded', NOT 'merchant': mapping blank->merchant would label ~93% "
        "of Scottish candidates as strong PPA counterparties on the basis of "
        "missing data. Subsidy truth requires joining Ofgem's Renewables & CHP "
        "Register (RO/FiT accreditation) and the LCCC CfD register by "
        "station/operator name -- fuzzy matching deferred to Phase 3b alongside the "
        "queue layer's token-set work. "
        "Fixture tests/fixtures/uk/repd_sample.csv is 10 REAL rows (Ref IDs 3581, "
        "1930, 4817, 7347, 7287, 2521, 1198, 15205, 6848, 1613) chosen to cover "
        "every parse branch, with the header copied byte-exact; the Perth-area "
        "subset overlaps the RoS/SSEN fixtures so e2e tests can share one point."
    ),
)
```

- [ ] **Step 5: Write the source-pin tests**

Append to `tests/packs/test_uk_sources.py` (match the file's existing style — read it first):

```python
def test_repd_source_is_pinned_with_encoding_and_sparsity_notes():
    ref = sources.REPD_GENERATION
    assert ref.key == "repd_generation"
    assert ref.url.endswith(".csv")
    assert ref.retrieved == date(2026, 7, 29)
    # These notes are load-bearing, not decoration: the encoding pin prevents a
    # silent mis-parse and the sparsity figure is why offtake never gates.
    assert "cp1252" in ref.notes
    assert "EPSG:27700" in ref.notes
    assert "91.3%" in ref.notes


def test_repd_fixture_is_cp1252_not_utf8():
    """Regression pin for the encoding quirk. Phase 0-1 learned this lesson with
    NESO's UTF-8 BOM but never pinned it; this is that missing test."""
    path = Path(__file__).resolve().parents[1] / "fixtures" / "uk" / "repd_sample.csv"
    raw = path.read_bytes()
    with pytest.raises(UnicodeDecodeError):
        raw.decode("utf-8")
    assert raw.decode("cp1252").startswith("Old Ref ID,Ref ID,")
```

Add `from pathlib import Path` and `import pytest` if absent.

- [ ] **Step 6: Run the tests**

Run: `pytest tests/packs/test_uk_sources.py -v`
Expected: PASS.

If `test_repd_fixture_is_cp1252_not_utf8` fails because the 10 selected rows happen to
contain no non-ASCII byte, add one more row that does — find a candidate with:
`python -c "print([l[:40] for l in open('/tmp/repd_full.csv','rb').read().split(b'\n') if any(b>127 for b in l)][:5])"`
— then include its `Ref ID` in `KEEP` and re-run Step 3.

- [ ] **Step 7: Commit**

```bash
git add app/packs/uk/sources.py tests/fixtures/uk/repd_sample.csv tests/packs/test_uk_sources.py
git commit -m "feat: pin REPD source + real 10-row cp1252 fixture

Fixture covers every parse branch: Perth-area operational wind/solar for the
spatial e2e, an offshore CfD asset, a row with both RO and FiT populated,
'Unknown' technology, blank capacity, and a row with no coordinates.

Notes record the measured subsidy sparsity (91.3% blank on operational
wind/solar) as the standing reason offtake availability cannot gate a route."
```

---

## Task 3: REPD parse module

**Files:**
- Create: `app/packs/uk/ingest/repd.py`
- Test: `tests/packs/test_repd_parse.py`

**Interfaces:**
- Consumes: `tests/fixtures/uk/repd_sample.csv` (Task 2).
- Produces:
  - `GenerationAssetRecord` frozen dataclass with fields `id, site_name, operator, easting, northing, technology, technology_raw, status, status_raw, capacity_mw, capacity_confidence, subsidy_regime, subsidy_confidence, source, as_of`
  - `ParseResult(records: list[GenerationAssetRecord], skipped: int)`
  - `parse_repd_rows(rows: Iterable[dict], source: str, as_of_fallback: date | None) -> ParseResult`
  - `REQUIRED_COLUMNS: tuple[str, ...]`
  - `TECHNOLOGY_MAP: dict[str, str]`, `STATUS_MAP: dict[str, str]`
  - Task 4's loader calls `parse_repd_rows` and inserts `GenerationAssetRecord`s.

- [ ] **Step 1: Write the failing tests**

Create `tests/packs/test_repd_parse.py`:

```python
"""REPD parse tests. Most cases build row dicts inline -- parse_repd_rows takes
an Iterable[dict], so the CSV fixture is only needed to pin the real header."""
import csv
from datetime import date
from pathlib import Path

import pytest

from app.core.models import Confidence
from app.packs.uk.ingest.repd import (
    REQUIRED_COLUMNS,
    STATUS_MAP,
    TECHNOLOGY_MAP,
    parse_repd_rows,
)

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "uk" / "repd_sample.csv"
SRC, AS_OF = "REPD Q1 2026", date(2026, 5, 6)


def fixture_rows():
    with FIXTURE.open(encoding="cp1252", newline="") as f:
        return list(csv.DictReader(f))


def row(**over):
    base = {
        "Ref ID": "1", "Site Name": "Test Site",
        "Operator (or Applicant)": "Test Operator",
        "Technology Type": "Wind Onshore",
        "Development Status (short)": "Operational",
        "Installed Capacity (MWelec)": "10",
        "X-coordinate": "311998", "Y-coordinate": "722129",
        "CfD Allocation Round": "", "CfD Capacity (MW)": "",
        "RO Banding (ROC/MWh)": "", "FiT Tariff (p/kWh)": "",
        "Record Last Updated (dd/mm/yyyy)": "16/01/2026",
    }
    base.update(over)
    return base


def one(**over):
    result = parse_repd_rows([row(**over)], SRC, AS_OF)
    assert result.records, "row was unexpectedly skipped"
    return result.records[0]


def test_required_columns_all_present_in_real_header():
    header = set(fixture_rows()[0].keys())
    assert set(REQUIRED_COLUMNS) <= header


def test_id_is_namespaced_and_core_fields_parse():
    r = one()
    assert r.id == "repd:1"
    assert r.site_name == "Test Site"
    assert r.operator == "Test Operator"
    assert (r.easting, r.northing) == (311998.0, 722129.0)
    assert r.capacity_mw == 10.0
    assert r.capacity_confidence is Confidence.MEDIUM
    assert r.as_of == date(2026, 1, 16)


def test_every_mapped_technology_round_trips():
    """REPD has 25 distinct technology values: 24 in TECHNOLOGY_MAP plus the
    literal 'Unknown', which is handled by the two tests below. An unmapped value
    must never flow through as a silent pass-through string."""
    for raw, expected in TECHNOLOGY_MAP.items():
        r = one(**{"Technology Type": raw})
        assert r.technology == expected, raw
        assert r.technology_raw == raw


def test_unknown_technology_is_absent_not_guessed():
    r = one(**{"Technology Type": "Unknown"})
    assert r.technology is None
    assert r.technology_raw == "Unknown"


def test_unmapped_technology_is_absent_not_passed_through():
    r = one(**{"Technology Type": "Fusion Reactor"})
    assert r.technology is None
    assert r.technology_raw == "Fusion Reactor"


def test_wind_onshore_and_offshore_are_distinct():
    assert TECHNOLOGY_MAP["Wind Onshore"] == "onshore_wind"
    assert TECHNOLOGY_MAP["Wind Offshore"] == "offshore_wind"


def test_every_status_value_maps():
    for raw, expected in STATUS_MAP.items():
        r = one(**{"Development Status (short)": raw})
        assert r.status == expected, raw
        assert r.status_raw == raw


def test_no_application_required_is_not_silently_operational():
    assert STATUS_MAP["No Application Required"] == "no_application_required"


def test_blank_subsidy_is_absent_never_merchant():
    """THE load-bearing test. 91.3% of operational wind/solar rows are blank; a
    blank->merchant mapping would label ~93% of Scottish candidates as strong
    PPA counterparties on the strength of missing data."""
    r = one()
    assert r.subsidy_regime is None
    assert r.subsidy_regime != "merchant"
    assert r.subsidy_confidence is Confidence.ABSENT


@pytest.mark.parametrize(
    "over,expected",
    [
        ({"CfD Capacity (MW)": "664"}, "cfd"),
        ({"CfD Allocation Round": "AR4"}, "cfd"),
        ({"RO Banding (ROC/MWh)": "0.9"}, "roc"),
        ({"FiT Tariff (p/kWh)": "6.38"}, "fit"),
        # Precedence: CfD is the binding contract, so it outranks a legacy
        # RO/FiT accreditation when both are recorded.
        ({"CfD Capacity (MW)": "664", "RO Banding (ROC/MWh)": "0.9"}, "cfd"),
        ({"RO Banding (ROC/MWh)": "1.4", "FiT Tariff (p/kWh)": "6.38"}, "roc"),
    ],
)
def test_subsidy_regime_precedence(over, expected):
    r = one(**over)
    assert r.subsidy_regime == expected
    assert r.subsidy_confidence is Confidence.MEDIUM


def test_blank_capacity_is_kept_as_absent_not_zero():
    r = one(**{"Installed Capacity (MWelec)": ""})
    assert r.capacity_mw is None
    assert r.capacity_confidence is Confidence.ABSENT


def test_row_without_coordinates_is_skipped_and_counted():
    result = parse_repd_rows([row(**{"X-coordinate": ""})], SRC, AS_OF)
    assert result.records == []
    assert result.skipped == 1


def test_row_without_ref_id_is_skipped_and_counted():
    result = parse_repd_rows([row(**{"Ref ID": ""})], SRC, AS_OF)
    assert result.records == []
    assert result.skipped == 1


def test_unparseable_date_falls_back_to_dataset_vintage():
    r = one(**{"Record Last Updated (dd/mm/yyyy)": "not-a-date"})
    assert r.as_of == AS_OF


def test_real_fixture_parses_with_expected_shape():
    result = parse_repd_rows(fixture_rows(), SRC, AS_OF)
    assert result.skipped == 1  # Ref ID 1613 has no coordinates
    by_id = {r.id: r for r in result.records}
    # Fixture is 11 rows; 1613 is skipped for missing coordinates, leaving 10.
    assert len(by_id) == 10

    lochelbank = by_id["repd:3581"]
    assert lochelbank.technology == "onshore_wind"
    assert lochelbank.status == "operational"
    assert lochelbank.capacity_mw == pytest.approx(9.6)
    assert lochelbank.subsidy_regime is None

    binn = by_id["repd:4817"]
    assert binn.subsidy_regime == "roc"
    assert binn.subsidy_confidence is Confidence.MEDIUM

    beatrice = by_id["repd:2521"]
    assert beatrice.technology == "offshore_wind"
    assert beatrice.subsidy_regime == "cfd"

    clayhill = by_id["repd:1198"]
    assert clayhill.subsidy_regime == "roc"  # RO outranks FiT

    worthing = by_id["repd:15205"]
    assert worthing.technology is None
    assert worthing.capacity_mw is None
```

- [ ] **Step 2: Run them to confirm they fail**

Run: `pytest tests/packs/test_repd_parse.py -v`
Expected: collection error — `ModuleNotFoundError: No module named 'app.packs.uk.ingest.repd'`.

- [ ] **Step 3: Implement the parse module**

Create `app/packs/uk/ingest/repd.py`:

```python
"""Parse the DESNZ Renewable Energy Planning Database into GenerationAssetRecords.
Pure -- no I/O, no DB.

Column names are pinned byte-exact against the real Q1 2026 header (see
app/packs/uk/sources.py::REPD_GENERATION). If DESNZ reshuffles the schema, the
loader's REQUIRED_COLUMNS check fails loudly rather than silently mis-mapping.

Two normalisation rules carry the weight here:

* `Unknown` (a real REPD technology value) and any unmapped technology become
  None -> Confidence.ABSENT. Never guessed, never passed through as a raw string
  that downstream vocabulary checks would silently fail to match.
* A blank subsidy column becomes None -> Confidence.ABSENT, NEVER "merchant".
  91.3% of operational wind/solar rows have no subsidy field at all (93.2% in
  Scotland), so blank means "not recorded", not "no subsidy". Inferring merchant
  would fabricate a strong-offtake signal for ~93% of Scottish candidates.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Iterable

from app.core.models import Confidence

COL_ID = "Ref ID"
COL_SITE = "Site Name"
COL_OPERATOR = "Operator (or Applicant)"
COL_TECHNOLOGY = "Technology Type"
COL_STATUS = "Development Status (short)"
COL_CAPACITY = "Installed Capacity (MWelec)"
COL_EASTING = "X-coordinate"
COL_NORTHING = "Y-coordinate"
COL_CFD_ROUND = "CfD Allocation Round"
COL_CFD_CAPACITY = "CfD Capacity (MW)"
COL_RO_BANDING = "RO Banding (ROC/MWh)"
COL_FIT_TARIFF = "FiT Tariff (p/kWh)"
COL_UPDATED = "Record Last Updated (dd/mm/yyyy)"

REQUIRED_COLUMNS: tuple[str, ...] = (
    COL_ID, COL_SITE, COL_OPERATOR, COL_TECHNOLOGY, COL_STATUS, COL_CAPACITY,
    COL_EASTING, COL_NORTHING, COL_CFD_ROUND, COL_CFD_CAPACITY, COL_RO_BANDING,
    COL_FIT_TARIFF, COL_UPDATED,
)

# All 25 'Technology Type' values in the Q1 2026 extract. Onshore and offshore
# wind stay distinct: both are intermittent (core's firmness concern), but only
# onshore can host a private wire to an onshore load (the profile's concern).
# 'Unknown' is deliberately absent from this map -- see module docstring.
TECHNOLOGY_MAP: dict[str, str] = {
    "Wind Onshore": "onshore_wind",
    "Wind Offshore": "offshore_wind",
    "Solar Photovoltaics": "solar",
    "Battery": "bess",
    "Small Hydro": "hydro",
    "Large Hydro": "hydro",
    "Pumped Storage Hydroelectricity": "pumped_storage",
    "Biomass (dedicated)": "biomass_waste",
    "Biomass (co-firing)": "biomass_waste",
    "EfW Incineration": "biomass_waste",
    "Anaerobic Digestion": "biomass_waste",
    "Landfill Gas": "biomass_waste",
    "Sewage Sludge Digestion": "biomass_waste",
    "Advanced Conversion Technologies": "biomass_waste",
    "Tidal Stream": "marine",
    "Tidal Lagoon": "marine",
    "Shoreline Wave": "marine",
    "Geothermal": "geothermal",
    "Hot Dry Rocks (HDR)": "geothermal",
    "Hydrogen": "hydrogen",
    "Fuel Cell (Hydrogen)": "hydrogen",
    "Flywheels": "storage_other",
    "Compressed Air Energy Storage": "storage_other",
    "Liquid Air Energy Storage": "storage_other",
}

# All 15 'Development Status (short)' values. 'No Application Required' gets its
# own value rather than collapsing into 'operational' -- it means no planning
# application was needed, which says nothing about whether the plant is running.
STATUS_MAP: dict[str, str] = {
    "Operational": "operational",
    "Under Construction": "under_construction",
    "Awaiting Construction": "consented",
    "Application Granted": "consented",
    "Application Submitted": "in_planning",
    "Appeal Lodged": "in_planning",
    "Revised": "in_planning",
    "Application Refused": "dead",
    "Appeal Refused": "dead",
    "Application Withdrawn": "dead",
    "Appeal Withdrawn": "dead",
    "Abandoned": "dead",
    "Planning Permission Expired": "dead",
    "Decommissioned": "decommissioned",
    "No Application Required": "no_application_required",
}

_STATUS_UNMAPPED = "unknown_status"


@dataclass(frozen=True)
class GenerationAssetRecord:
    id: str
    site_name: str
    operator: str | None
    easting: float
    northing: float
    technology: str | None
    technology_raw: str
    status: str
    status_raw: str
    capacity_mw: float | None
    capacity_confidence: Confidence
    subsidy_regime: str | None
    subsidy_confidence: Confidence
    source: str
    as_of: date | None


@dataclass(frozen=True)
class ParseResult:
    records: list[GenerationAssetRecord]
    skipped: int


def _text(raw: object) -> str:
    return "" if raw is None else str(raw).strip()


def _num(raw: object) -> float | None:
    """Parse a numeric cell, tolerating thousands separators and stray units.
    Returns None for blanks so callers can map them to ABSENT rather than 0."""
    cleaned = re.sub(r"[^0-9.\-]", "", _text(raw))
    if cleaned in ("", "-", "."):
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _as_of(raw: object, fallback: date | None) -> date | None:
    """'Record Last Updated' is dd/mm/yyyy and 100% populated in the Q1 2026
    extract, so per-row freshness is real rather than a dataset-wide vintage
    (spec §11 requires surfacing staleness). Fallback covers future drift."""
    value = _text(raw)
    if not value:
        return fallback
    try:
        return datetime.strptime(value, "%d/%m/%Y").date()
    except ValueError:
        return fallback


def _subsidy(row: dict) -> tuple[str | None, Confidence]:
    """Derive the subsidy regime from populated columns only.

    Precedence cfd > roc > fit: a CfD is a binding offtake contract, so it
    outranks a legacy RO/FiT accreditation when a project records both.
    A blank in every column yields (None, ABSENT) -- never "merchant".
    """
    if _text(row.get(COL_CFD_CAPACITY)) or _text(row.get(COL_CFD_ROUND)):
        return "cfd", Confidence.MEDIUM
    if _text(row.get(COL_RO_BANDING)):
        return "roc", Confidence.MEDIUM
    if _text(row.get(COL_FIT_TARIFF)):
        return "fit", Confidence.MEDIUM
    return None, Confidence.ABSENT


def parse_repd_rows(
    rows: Iterable[dict],
    source: str,
    as_of_fallback: date | None,
) -> ParseResult:
    records: list[GenerationAssetRecord] = []
    skipped = 0
    for row in rows:
        raw_id = _text(row.get(COL_ID))
        easting = _num(row.get(COL_EASTING))
        northing = _num(row.get(COL_NORTHING))
        # 27 rows UK-wide carry no coordinates. A generation asset with no
        # location cannot be distance-gated, so it is dropped rather than
        # defaulted to (0, 0) -- which would sit off West Africa and pass a
        # naive radius test for nothing.
        if not raw_id or easting is None or northing is None:
            skipped += 1
            continue

        technology_raw = _text(row.get(COL_TECHNOLOGY))
        status_raw = _text(row.get(COL_STATUS))
        capacity = _num(row.get(COL_CAPACITY))
        subsidy_regime, subsidy_confidence = _subsidy(row)
        operator = _text(row.get(COL_OPERATOR))

        records.append(
            GenerationAssetRecord(
                id=f"repd:{raw_id}",
                site_name=_text(row.get(COL_SITE)) or raw_id,
                operator=operator or None,
                easting=easting,
                northing=northing,
                technology=TECHNOLOGY_MAP.get(technology_raw),
                technology_raw=technology_raw,
                status=STATUS_MAP.get(status_raw, _STATUS_UNMAPPED),
                status_raw=status_raw,
                capacity_mw=capacity,
                capacity_confidence=(
                    Confidence.MEDIUM if capacity is not None else Confidence.ABSENT
                ),
                subsidy_regime=subsidy_regime,
                subsidy_confidence=subsidy_confidence,
                source=source,
                as_of=_as_of(row.get(COL_UPDATED), as_of_fallback),
            )
        )
    return ParseResult(records=records, skipped=skipped)
```

- [ ] **Step 4: Run the tests**

Run: `pytest tests/packs/test_repd_parse.py -v`
Expected: all PASS.

- [ ] **Step 5: Run the full suite and lint**

Run: `pytest -q && ruff check .`
Expected: green.

- [ ] **Step 6: Commit**

```bash
git add app/packs/uk/ingest/repd.py tests/packs/test_repd_parse.py
git commit -m "feat: REPD parse with explicit technology/status vocabularies

Blank subsidy columns map to ABSENT, never 'merchant' -- 91.3% of operational
wind/solar rows are blank, so inferring merchant would fabricate a strong
offtake signal for ~93% of Scottish candidates.

'Unknown' and any unmapped technology also become ABSENT rather than passing
through as a raw string. Onshore and offshore wind stay distinct so the profile
can exclude offshore from private-wire candidacy while core still treats both
as intermittent."
```

---

## Task 4: Migration, loader, spatial query

**Files:**
- Create: `app/db/migrations/versions/<hash>_generation_assets.py` (via `alembic revision`)
- Create: `app/packs/uk/ingest/load_generation.py`
- Create: `app/packs/uk/generation.py`
- Modify: `app/core/models.py:91-101` (`GenerationAsset`)
- Modify: `tests/engine/test_power_strategy.py:26-35` (`wind()` helper)
- Test: `tests/packs/test_uk_generation_db.py`

**Interfaces:**
- Consumes: `parse_repd_rows`, `GenerationAssetRecord`, `REQUIRED_COLUMNS` (Task 3); `REPD_GENERATION` (Task 2).
- Produces:
  - `GenerationAsset.distance_m: Sourced[float]` — Task 5's engine gate reads it.
  - `app.packs.uk.ingest.load_generation.load_records(engine, records) -> int`
  - `app.packs.uk.ingest.load_generation.main(argv) -> int` (CLI)
  - `app.packs.uk.generation.nearby_generation(engine, point, radius_m, limit) -> list[GenerationAsset]` — Task 6 calls this from `UKPack.generation`.

- [ ] **Step 1: Add `distance_m` to `GenerationAsset`**

In `app/core/models.py`, add a final field to `GenerationAsset` (after `subsidy_regime`):

```python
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
```

- [ ] **Step 2: Keep the existing engine tests green**

In `tests/engine/test_power_strategy.py`, update the `wind()` helper (lines 26-35) to
supply the new field, and give it the `distance_m` and `technology` parameters Task 5
will lean on. **Leave the `technology` default as `"wind"`** — this task must not change
engine behaviour, and `"wind"` is what core's `INTERMITTENT_TECHNOLOGIES` currently
matches. Task 5 flips the default to `"onshore_wind"` at the same time it adds the
eligibility gate:

```python
def wind(mw, status="operational", id_="g1", distance_m=1_000.0, technology="wind"):
    def s(v):
        return Sourced(v, "repd", Confidence.MEDIUM)
    return GenerationAsset(
        id=id_, geometry=Point(0, 0),
        capacity_mw=Sourced(mw, "repd", Confidence.MEDIUM, unit="MW"),
        technology=s(technology), status=s(status),
        offtake_availability=Sourced.absent("repd"),
        curtailment_signal=Sourced.absent("overlay deferred to Phase 3b"),
        connection_point=Sourced.absent("repd"),
        subsidy_regime=Sourced.absent("repd"),
        distance_m=(
            Sourced.absent("computed:postgis") if distance_m is None
            else Sourced(distance_m, "computed:postgis", Confidence.HIGH, unit="m")
        ),
    )
```

The ABSENT subsidy/offtake/curtailment values are the honest shape for a real REPD row.

**Do not touch `app/core/engine/power_strategy.py` in this task.** The engine keeps its
current `INTERMITTENT_TECHNOLOGIES = frozenset({"wind", "solar"})` until Task 5 adds the
gates. Widening it here would make offshore wind a PPA candidate with no eligibility or
distance gate in place yet — a real, if transient, regression.

- [ ] **Step 3: Run the engine tests**

Run: `pytest tests/engine/test_power_strategy.py -v`
Expected: PASS, unchanged — the helper gained a field but the default technology and the
engine are both untouched.

- [ ] **Step 4: Generate and write the migration**

```bash
alembic revision -m "generation_assets"
```

Then replace the generated file's `upgrade`/`downgrade` bodies:

```python
def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE generation_assets (
            id TEXT PRIMARY KEY,
            site_name TEXT NOT NULL,
            operator TEXT,
            geom geometry(Point, 27700) NOT NULL,
            technology TEXT,
            technology_raw TEXT NOT NULL,
            status TEXT NOT NULL,
            status_raw TEXT NOT NULL,
            capacity_mw DOUBLE PRECISION,
            capacity_confidence TEXT NOT NULL,
            subsidy_regime TEXT,
            subsidy_confidence TEXT NOT NULL,
            source TEXT NOT NULL,
            as_of DATE,
            ingested_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX generation_assets_geom_idx ON generation_assets USING GIST (geom)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE generation_assets")
```

There is deliberately **no** `curtailment_signal`, `connection_point`, or
`offtake_availability` column: the first two have no REPD source (the curtailment
overlay is deferred to Phase 3b) and the third is a pure function of
`subsidy_regime`, derived at query time so the two cannot drift.

Confirm the revision chain: the new file's `down_revision` must be `'4ee7858c2a2a'`
(the current head, `parcels_and_ownership`).

- [ ] **Step 5: Apply the migration**

```bash
colima start && docker-compose up -d db
alembic upgrade head
```

Expected: the revision applies cleanly. Verify:

```bash
docker-compose exec -T db psql -U rtb -d rtb -c "\d generation_assets"
```

- [ ] **Step 6: Write the failing DB tests**

Create `tests/packs/test_uk_generation_db.py`:

```python
"""Spatial-query tests for the generation layer, seeded from the real REPD
fixture. The test point is the Perth point already used by the Phase 1-2 e2e
tests, so grid/land/generation fixtures all describe one place."""
import csv
from datetime import date
from pathlib import Path

import pytest
from shapely.geometry import Point
from sqlalchemy import text

from app.core.models import Confidence
from app.packs.uk.generation import nearby_generation
from app.packs.uk.ingest.load_generation import load_records
from app.packs.uk.ingest.repd import parse_repd_rows

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "uk" / "repd_sample.csv"
# 56.383217, -3.426759 in EPSG:27700 -- the RoS Perth parcel / SSEN Harbour Primary point.
POINT = Point(311_998, 722_129)


@pytest.fixture
def seeded(db_engine):
    with db_engine.begin() as conn:
        conn.execute(text("DELETE FROM generation_assets"))
    with FIXTURE.open(encoding="cp1252", newline="") as f:
        result = parse_repd_rows(csv.DictReader(f), "REPD Q1 2026", date(2026, 5, 6))
    load_records(db_engine, result.records)
    return db_engine


@pytest.mark.db
def test_nearby_generation_is_distance_ordered_within_radius(seeded):
    assets = nearby_generation(seeded, POINT, radius_m=20_000.0, limit=10)
    ids = [a.id for a in assets]
    # Aviva (2.18km) and Perth Wastewater (2.55km) are nearest; Lochelbank
    # (8.67km), Errol (9.41km) and Binn (10.47km) follow.
    assert ids.index("repd:3581") < ids.index("repd:4817")
    assert [a.distance_m.value for a in assets] == sorted(
        a.distance_m.value for a in assets
    )
    # Beatrice (offshore, Moray Firth) and the English rows are far outside 20km.
    assert "repd:2521" not in ids
    assert "repd:1198" not in ids


@pytest.mark.db
def test_radius_bound_is_respected(seeded):
    ids = [a.id for a in nearby_generation(seeded, POINT, radius_m=9_000.0, limit=10)]
    assert "repd:3581" in ids       # 8.67km, inside
    assert "repd:4817" not in ids   # 10.47km, outside


@pytest.mark.db
def test_limit_is_respected(seeded):
    assert len(nearby_generation(seeded, POINT, radius_m=20_000.0, limit=2)) == 2


@pytest.mark.db
def test_provenance_and_distance_are_populated(seeded):
    asset = next(
        a for a in nearby_generation(seeded, POINT, radius_m=20_000.0, limit=10)
        if a.id == "repd:3581"
    )
    assert asset.technology.value == "onshore_wind"
    assert asset.technology.confidence is Confidence.HIGH
    assert asset.status.value == "operational"
    assert asset.capacity_mw.value == pytest.approx(9.6)
    assert asset.capacity_mw.unit == "MW"
    assert asset.capacity_mw.confidence is Confidence.MEDIUM
    # Per-row freshness from REPD's 'Record Last Updated', not the dataset vintage.
    # Lochelbank's row was last touched 2011-06-06 -- assert the real value; an
    # `x == date(...) or x` form would pass for any non-null date.
    assert asset.capacity_mw.as_of == date(2011, 6, 6)
    assert asset.distance_m.value == pytest.approx(8_670, rel=0.05)
    assert asset.distance_m.confidence is Confidence.HIGH


@pytest.mark.db
def test_blank_subsidy_round_trips_as_absent_never_merchant(seeded):
    assets = {a.id: a for a in nearby_generation(seeded, POINT, 20_000.0, 10)}
    lochelbank = assets["repd:3581"]
    assert lochelbank.subsidy_regime.is_absent
    assert lochelbank.subsidy_regime.value != "merchant"
    assert lochelbank.offtake_availability.is_absent


@pytest.mark.db
def test_populated_subsidy_yields_derived_offtake(seeded):
    binn = {a.id: a for a in nearby_generation(seeded, POINT, 20_000.0, 10)}["repd:4817"]
    assert binn.subsidy_regime.value == "roc"
    assert binn.subsidy_regime.confidence is Confidence.MEDIUM
    # RO assets sell on merchant terms plus transferable certificates, so some
    # offtake is available -- derived, hence LOW.
    assert binn.offtake_availability.value == "partial"
    assert binn.offtake_availability.confidence is Confidence.LOW


@pytest.mark.db
def test_deferred_fields_are_absent_with_explanatory_source(seeded):
    asset = nearby_generation(seeded, POINT, 20_000.0, 1)[0]
    assert asset.curtailment_signal.is_absent
    assert "3b" in asset.curtailment_signal.source
    assert asset.connection_point.is_absent


@pytest.mark.db
def test_load_is_idempotent(seeded):
    before = nearby_generation(seeded, POINT, 20_000.0, 10)
    with FIXTURE.open(encoding="cp1252", newline="") as f:
        result = parse_repd_rows(csv.DictReader(f), "REPD Q1 2026", date(2026, 5, 6))
    load_records(seeded, result.records)
    after = nearby_generation(seeded, POINT, 20_000.0, 10)
    assert [a.id for a in before] == [a.id for a in after]


@pytest.mark.db
def test_point_far_from_all_assets_returns_empty(seeded):
    assert nearby_generation(seeded, Point(100_000, 100_000), 20_000.0, 10) == []
```

- [ ] **Step 7: Run them to confirm they fail**

Run: `pytest tests/packs/test_uk_generation_db.py -v -m db`
Expected: collection error — `No module named 'app.packs.uk.generation'`.

- [ ] **Step 8: Implement the loader**

Create `app/packs/uk/ingest/load_generation.py`:

```python
"""Load GenerationAssetRecords into PostGIS.

CLI: python -m app.packs.uk.ingest.load_generation <path-to-REPD.csv>

Owns the cp1252 encoding pin. REPD is NOT UTF-8: decoding it as UTF-8 raises
UnicodeDecodeError on byte 0xa0, so the encoding is passed explicitly rather
than left to the platform default.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

from sqlalchemy import Engine, text

from app.db.session import get_engine
from app.packs.uk import sources
from app.packs.uk.ingest.repd import (
    REQUIRED_COLUMNS,
    GenerationAssetRecord,
    parse_repd_rows,
)

ENCODING = "cp1252"

_UPSERT = text(
    """
    INSERT INTO generation_assets
        (id, site_name, operator, geom, technology, technology_raw, status,
         status_raw, capacity_mw, capacity_confidence, subsidy_regime,
         subsidy_confidence, source, as_of)
    VALUES
        (:id, :site_name, :operator,
         ST_SetSRID(ST_MakePoint(:easting, :northing), 27700),
         :technology, :technology_raw, :status, :status_raw,
         :capacity_mw, :capacity_confidence, :subsidy_regime,
         :subsidy_confidence, :source, :as_of)
    ON CONFLICT (id) DO UPDATE SET
        site_name = EXCLUDED.site_name,
        operator = EXCLUDED.operator,
        geom = EXCLUDED.geom,
        technology = EXCLUDED.technology,
        technology_raw = EXCLUDED.technology_raw,
        status = EXCLUDED.status,
        status_raw = EXCLUDED.status_raw,
        capacity_mw = EXCLUDED.capacity_mw,
        capacity_confidence = EXCLUDED.capacity_confidence,
        subsidy_regime = EXCLUDED.subsidy_regime,
        subsidy_confidence = EXCLUDED.subsidy_confidence,
        source = EXCLUDED.source,
        as_of = EXCLUDED.as_of,
        ingested_at = now()
    """
)


def load_records(engine: Engine, records: list[GenerationAssetRecord]) -> int:
    with engine.begin() as conn:
        for r in records:
            conn.execute(
                _UPSERT,
                {
                    "id": r.id, "site_name": r.site_name, "operator": r.operator,
                    "easting": r.easting, "northing": r.northing,
                    "technology": r.technology, "technology_raw": r.technology_raw,
                    "status": r.status, "status_raw": r.status_raw,
                    "capacity_mw": r.capacity_mw,
                    "capacity_confidence": r.capacity_confidence.value,
                    "subsidy_regime": r.subsidy_regime,
                    "subsidy_confidence": r.subsidy_confidence.value,
                    "source": r.source, "as_of": r.as_of,
                },
            )
    return len(records)


def _check_columns(fieldnames: list[str] | None) -> None:
    """Fail loudly on schema drift rather than silently mis-mapping.

    DESNZ reshuffles this export between releases; a missing column would
    otherwise read as a blank cell for every row, which the parser would
    faithfully record as ABSENT -- an entire dimension quietly going dark.
    """
    present = set(fieldnames or ())
    missing = [c for c in REQUIRED_COLUMNS if c not in present]
    if missing:
        raise ValueError(
            "REPD CSV is missing required column(s): "
            + ", ".join(repr(c) for c in missing)
            + " -- re-resolve the export and update app/packs/uk/sources.py"
            " (REPD_GENERATION) and app/packs/uk/ingest/repd.py column pins."
        )


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(
            "usage: python -m app.packs.uk.ingest.load_generation <path-to-REPD.csv>",
            file=sys.stderr,
        )
        return 2
    csv_path = Path(argv[0])
    if not csv_path.is_file():
        print(f"no such file: {csv_path}", file=sys.stderr)
        return 2

    ref = sources.REPD_GENERATION
    with csv_path.open(encoding=ENCODING, newline="") as f:
        reader = csv.DictReader(f)
        _check_columns(reader.fieldnames)
        result = parse_repd_rows(reader, ref.dataset, ref.retrieved)

    n = load_records(get_engine(), result.records)
    print(f"loaded {n} generation assets ({result.skipped} rows skipped) from {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
```

- [ ] **Step 9: Implement the spatial query**

Create `app/packs/uk/generation.py`:

```python
"""UK generation layer: spatial query over ingested REPD data.

`offtake_availability` is derived here rather than stored, because it is a pure
function of `subsidy_regime` -- storing both would let them drift. The derivation
is LOW confidence: it is an inference on top of an inference, and it never gates
a power route (see app/packs/uk/sources.py::REPD_GENERATION on why).
"""
from __future__ import annotations

from shapely.geometry import Point as ShapelyPoint
from sqlalchemy import Engine, text

from app.core.models import Confidence, GenerationAsset, Sourced

# Subsidy regime -> how available the output is for a private PPA.
#   cfd: output is sold at a strike price via the CfD counterparty, so it is
#        committed for the contract term.
#   fit: same practical effect via the FiT scheme.
#   roc: sold on merchant terms plus transferable certificates -- partly available.
_OFFTAKE_BY_REGIME = {
    "cfd": "committed",
    "fit": "committed",
    "roc": "partial",
}

_CURTAILMENT_ABSENT_SOURCE = (
    "curtailment overlay deferred to Phase 3b (no authoritative published "
    "constraint-zone dataset)"
)
_CONNECTION_POINT_ABSENT_SOURCE = "REPD carries no connection-point field"

_QUERY = text(
    """
    SELECT id, site_name, operator,
           ST_X(geom) AS easting, ST_Y(geom) AS northing,
           technology, technology_raw, status, status_raw,
           capacity_mw, capacity_confidence,
           subsidy_regime, subsidy_confidence,
           source, as_of,
           ST_Distance(geom, ST_SetSRID(ST_MakePoint(:x, :y), 27700)) AS dist_m
    FROM generation_assets
    WHERE ST_DWithin(geom, ST_SetSRID(ST_MakePoint(:x, :y), 27700), :radius)
    ORDER BY dist_m
    LIMIT :limit
    """
)


def nearby_generation(
    engine: Engine, point: ShapelyPoint, radius_m: float, limit: int
) -> list[GenerationAsset]:
    with engine.connect() as conn:
        rows = conn.execute(
            _QUERY, {"x": point.x, "y": point.y, "radius": radius_m, "limit": limit}
        ).mappings().all()

    assets: list[GenerationAsset] = []
    for row in rows:
        source, as_of = row["source"], row["as_of"]

        capacity: Sourced[float]
        if row["capacity_mw"] is None:
            capacity = Sourced.absent(source)
        else:
            capacity = Sourced(
                value=row["capacity_mw"], source=source,
                confidence=Confidence(row["capacity_confidence"]),
                unit="MW", as_of=as_of,
            )

        # An unmapped or 'Unknown' REPD technology is ABSENT, not a guess; the
        # raw value stays available in technology_raw for debugging.
        technology: Sourced[str]
        if row["technology"] is None:
            technology = Sourced.absent(f"{source} (raw: {row['technology_raw']!r})")
        else:
            technology = Sourced(row["technology"], source, Confidence.HIGH, as_of=as_of)

        regime_value = row["subsidy_regime"]
        subsidy: Sourced[str]
        offtake: Sourced[str]
        if regime_value is None:
            # Blank means "not recorded", never "merchant" -- 91.3% of
            # operational wind/solar rows are blank.
            subsidy = Sourced.absent(source)
            offtake = Sourced.absent(
                f"{source} (no subsidy regime recorded; requires the Ofgem/LCCC "
                "register join deferred to Phase 3b)"
            )
        else:
            subsidy = Sourced(
                regime_value, source, Confidence(row["subsidy_confidence"]), as_of=as_of
            )
            offtake = Sourced(
                value=_OFFTAKE_BY_REGIME[regime_value],
                source=f"derived from subsidy regime {regime_value!r} ({source})",
                confidence=Confidence.LOW,
                as_of=as_of,
            )

        assets.append(
            GenerationAsset(
                id=row["id"],
                geometry=ShapelyPoint(row["easting"], row["northing"]),
                capacity_mw=capacity,
                technology=technology,
                status=Sourced(row["status"], source, Confidence.HIGH, as_of=as_of),
                offtake_availability=offtake,
                curtailment_signal=Sourced.absent(_CURTAILMENT_ABSENT_SOURCE),
                connection_point=Sourced.absent(_CONNECTION_POINT_ABSENT_SOURCE),
                subsidy_regime=subsidy,
                distance_m=Sourced(
                    row["dist_m"], "computed:postgis", Confidence.HIGH, unit="m"
                ),
            )
        )
    return assets
```

- [ ] **Step 10: Run the DB tests**

Run: `pytest tests/packs/test_uk_generation_db.py -v -m db`
Expected: all PASS.

- [ ] **Step 11: Verify the CLI against the full extract**

```bash
python -m app.packs.uk.ingest.load_generation /tmp/repd_full.csv
```

Expected: `loaded 14289 generation assets (27 rows skipped) from /tmp/repd_full.csv`.
(14316 total − 27 with no coordinates.) Also confirm the loud-failure path:

```bash
head -1 /tmp/repd_full.csv | sed 's/Ref ID/Reference ID/' > /tmp/repd_broken.csv
tail -5 /tmp/repd_full.csv >> /tmp/repd_broken.csv
python -m app.packs.uk.ingest.load_generation /tmp/repd_broken.csv
```

Expected: `ValueError: REPD CSV is missing required column(s): 'Ref ID' -- ...`

- [ ] **Step 12: Run the full suite and lint**

Run: `pytest -q && ruff check . && pytest -q -m db`
Expected: all green.

- [ ] **Step 13: Commit**

```bash
git add app/core/models.py app/core/engine/power_strategy.py app/db/migrations/versions/ \
        app/packs/uk/generation.py app/packs/uk/ingest/load_generation.py \
        tests/packs/test_uk_generation_db.py tests/engine/test_power_strategy.py
git commit -m "feat: generation_assets table, REPD loader and spatial query

GenerationAsset gains distance_m (mirrors GridNode) so the engine can gate and
price private wire on real wire length.

offtake_availability is derived at query time from subsidy_regime rather than
stored, so the two cannot drift. curtailment_signal and connection_point have no
column at all -- no REPD source exists for either, and the curtailment overlay
is deferred to Phase 3b; both surface as ABSENT with an explanatory source.

Loader raises ValueError naming any missing pinned column rather than letting a
reshuffled export read as blank cells for every row."
```

---

## Task 5: Engine — eligibility, distance gate, per-km cost

**Files:**
- Modify: `app/core/engine/power_strategy.py:22` (constant), `app/core/engine/power_strategy.py:81-123` (`_firmed_generation_candidates`)
- Test: `tests/engine/test_power_strategy.py`

**Interfaces:**
- Consumes: `GenerationAsset.distance_m` (Task 4); `power_routes["ppa_private_wire"]` keys `max_private_wire_m`, `cost_per_km_wire`, `eligible_technologies` (Task 1).
- Produces: unchanged public signature — `select_package(grid_nodes, generation_assets, profile, target_mw) -> PowerPackage | None`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/engine/test_power_strategy.py`:

```python
FAR_M = 12_000.0  # beyond the profile's 10km max_private_wire_m


def test_asset_within_private_wire_range_is_admitted():
    pkg = select_package([], [wind(200.0, distance_m=2_000.0)], PROFILE, target_mw=50.0)
    assert pkg is not None
    assert {r.kind for r in pkg.routes} == {"ppa_private_wire", "bess_firming"}


def test_asset_beyond_private_wire_range_is_excluded():
    """The query radius (20km) is wider than the wire gate (10km) on purpose, so
    the engine must exclude assets it was handed but cannot economically reach."""
    assert select_package([], [wind(200.0, distance_m=FAR_M)], PROFILE, 50.0) is None


def test_absent_distance_fails_closed():
    """An unknown distance must not be admitted. Distance is always present from
    PostGIS, but a hand-built asset or a future pack could omit it, and silently
    treating that as in-range would surface an unreachable power route."""
    assert select_package([], [wind(200.0, distance_m=None)], PROFILE, 50.0) is None


def test_offshore_wind_is_excluded_despite_being_intermittent_and_in_range():
    """Offshore wind lands at an onshore substation, so it cannot host a private
    wire to a load -- and its REPD coordinates sit offshore, close enough to
    coastal land that a pure distance test would admit it."""
    asset = wind(200.0, distance_m=2_000.0, technology="offshore_wind")
    assert select_package([], [asset], PROFILE, 50.0) is None


def test_ineligible_technology_is_excluded():
    """Must isolate the profile's eligibility gate. Bare "wind" is in core's
    INTERMITTENT_TECHNOLOGIES (kept for back-compat) but NOT in the profile's
    eligible_technologies, so eligibility is the only thing that can reject it.
    A technology like biomass_waste would be rejected by the intermittency check
    too, leaving the test unable to fail if the eligibility gate were deleted."""
    asset = wind(200.0, distance_m=2_000.0, technology="wind")
    assert select_package([], [asset], PROFILE, 50.0) is None


def test_wire_length_is_priced_into_the_package():
    """50MW: gen 50*350k = 17.5m, bess 50*400k = 20m, wire 2km*400k = 0.8m."""
    pkg = select_package([], [wind(200.0, distance_m=2_000.0)], PROFILE, 50.0)
    assert pkg.est_total_cost.value == pytest.approx(38_300_000.0)


def test_nearer_asset_wins_on_wire_cost_alone():
    """`far` is passed FIRST on purpose. select_package picks with min(), which
    tie-breaks by insertion order, so listing `near` first would let this test
    pass even with the wire-cost term deleted -- it must be the cost, not the
    ordering, that selects the nearer asset."""
    far = wind(200.0, distance_m=9_000.0, id_="far")
    near = wind(200.0, distance_m=1_000.0, id_="near")
    pkg = select_package([], [far, near], PROFILE, 50.0)
    ppa = next(r for r in pkg.routes if r.kind == "ppa_private_wire")
    assert "near" in ppa.notes


def test_route_notes_explain_the_distance():
    pkg = select_package([], [wind(200.0, distance_m=2_500.0)], PROFILE, 50.0)
    ppa = next(r for r in pkg.routes if r.kind == "ppa_private_wire")
    assert "2.5" in ppa.notes and "km" in ppa.notes
```

Add `import pytest` at the top of the file if it is not already there.

- [ ] **Step 2: Run them to confirm they fail**

Run: `pytest tests/engine/test_power_strategy.py -v`
Expected: the range, absent-distance, offshore, ineligible-technology, cost and notes
tests FAIL — the engine currently ignores distance entirely and keys candidacy off
`INTERMITTENT_TECHNOLOGIES` rather than the profile.

- [ ] **Step 3: Implement the gate and cost term**

First flip the `wind()` helper's default in `tests/engine/test_power_strategy.py` from
`technology="wind"` to `technology="onshore_wind"`, so the existing PPA tests exercise the
real REPD vocabulary from here on.

Then in `app/core/engine/power_strategy.py`, widen the constant on line 22 to describe only
intermittency, covering both wind vocabularies:

```python
# Which technologies cannot deliver firm power alone. This is physics and is
# therefore universal -- it decides whether a route needs a firming partner.
# Which technologies may host a private wire is a separate, commercial and
# country-specific question, answered by
# profile.power_routes["ppa_private_wire"]["eligible_technologies"].
INTERMITTENT_TECHNOLOGIES = frozenset({"onshore_wind", "offshore_wind", "solar", "wind"})
```

`"wind"` is retained so a pack still emitting the older bare vocabulary keeps working.

Then replace `_firmed_generation_candidates` (lines 81-123) with:

```python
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
        # Intermittency decides whether firming is required; eligibility above
        # already decided whether a private wire is possible at all.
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
```

- [ ] **Step 4: Run the engine tests**

Run: `pytest tests/engine/test_power_strategy.py -v`
Expected: all PASS, including the pre-existing firmness tests.

- [ ] **Step 5: Confirm core purity still holds**

Run: `pytest tests/core/test_core_purity.py -v`
Expected: PASS — every new tunable was read from the profile, so no pack import appeared.

- [ ] **Step 6: Run the full suite and lint**

Run: `pytest -q && ruff check .`
Expected: green.

- [ ] **Step 7: Commit**

```bash
git add app/core/engine/power_strategy.py tests/engine/test_power_strategy.py
git commit -m "feat: distance-gated, distance-priced PPA private-wire route

Private-wire economics are dominated by wire length, so candidacy is gated on
profile max_private_wire_m and cost carries a per-km term. An absent distance
fails closed rather than being treated as in-range.

Technology candidacy now comes from the profile's eligible_technologies (a
commercial, country-specific question) while INTERMITTENT_TECHNOLOGIES keeps
deciding whether firming is required (physics, universal). That split is what
excludes offshore wind from private wire without wrongly calling it firm."
```

---

## Task 6: Wire the pack, surface generation, e2e acceptance

**Files:**
- Modify: `app/packs/uk/__init__.py:38-47`
- Modify: `app/packs/uk/capability.py:34-37` (generation layer)
- Modify: `app/core/tools.py` (`power_options` output)
- Modify: `tests/packs/test_uk_skeleton.py:22-31`
- Test: `tests/core/test_tools_generation_db.py`

**Interfaces:**
- Consumes: `nearby_generation` (Task 4); `search_radii` (Task 1); the engine gate (Task 5).
- Produces: `power_options(...)["generation"]` — a list of dicts with keys `id`, `technology`, `status`, `capacity_mw`, `distance_m`, `subsidy_regime`, `offtake_availability`, each `Sourced`-shaped via `_sourced`.

**Execution order: do Steps 5 and 6 FIRST**, before Steps 1-4. The e2e test must be
written and observed failing against the unwired pack before the wiring goes in;
otherwise it is written to fit code that already exists. Steps are numbered by
subject-matter grouping, not execution order — run them 5, 6, 1, 2, 3, 4, 7, 8, 9, 10.

- [ ] **Step 1: Make `UKPack.generation` real and resolve the grid radius from the profile**

In `app/packs/uk/__init__.py`, add the import:

```python
from app.packs.uk.generation import nearby_generation
```

and replace the `grid` and `generation` methods:

```python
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

    def generation(
        self, point: Point, radius_m: float, limit: int = 10
    ) -> list[GenerationAsset]:
        return nearby_generation(get_engine(), point, radius_m=radius_m, limit=limit)
```

- [ ] **Step 2: Flip the generation capability**

In `app/packs/uk/capability.py`, replace the `generation` entry:

```python
            "generation": LayerCapability(
                available=True, confidence=Confidence.MEDIUM,
                cadence="quarterly", licence="OGL v3.0",
                notes="DESNZ REPD (all UK renewable/CHP projects >150kW). Capacity, "
                "technology, status and location are well populated (>99% on "
                "operational wind/solar). Subsidy regime is present for only ~9% of "
                "operational wind/solar rows, so subsidy_regime and the "
                "offtake_availability derived from it are ABSENT for most assets and "
                "must never gate a power route; subsidy truth needs the Ofgem/LCCC "
                "register join deferred to Phase 3b. curtailment_signal and "
                "connection_point have no REPD source at all.",
            ),
```

- [ ] **Step 3: Surface generation in `power_options`**

In `app/core/tools.py`, add a serialiser above `power_options`:

```python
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
    }
```

Add `GenerationAsset` to the `app.core.models` import on line 13. Then add two keys to
the `power_options` return dict, after `"grid_capability"`:

```python
        "generation_capability": asdict(pack.capability.get("generation")),
```

and after `"nodes"`:

```python
        "generation": [_generation_asset(a) for a in generation],
```

- [ ] **Step 4: Update the skeleton test**

In `tests/packs/test_uk_skeleton.py`, replace the `generation` assertion (line 29) and
extend the comment block:

```python
    # land / grid / generation are no longer skeleton layers (Tasks 4, 9 and
    # Phase 3 Task 4 respectively) -- they query a real DB and are covered by
    # tests/packs/test_uk_land_db.py, test_uk_grid_db.py and
    # test_uk_generation_db.py (all @pytest.mark.db).
    assert pack.fibre(p) == []
    assert pack.constraints(p) == []
```

- [ ] **Step 5: Write the failing e2e test**

Create `tests/core/test_tools_generation_db.py`:

```python
"""Phase 3 acceptance: power_options at the Perth point returns real REPD
generation with full provenance, and the engine prefers the cheaper grid route
while still surfacing the assets it excluded."""
import csv
from datetime import date
from pathlib import Path

import pytest
from pyproj import Transformer
from sqlalchemy import text

from app.core.models import Confidence
from app.core.tools import power_options
from app.packs.uk.ingest.grid import GridNodeRecord
from app.packs.uk.ingest.load_generation import load_records as load_generation_records
from app.packs.uk.ingest.load_grid import load_records as load_grid_records
from app.packs.uk.ingest.repd import parse_repd_rows

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "uk" / "repd_sample.csv"
_EASTING, _NORTHING = 311_998, 722_129
_LON, _LAT = Transformer.from_crs("EPSG:27700", "EPSG:4326", always_xy=True).transform(
    _EASTING, _NORTHING
)


@pytest.fixture
def seeded(db_engine):
    with db_engine.begin() as conn:
        conn.execute(text("DELETE FROM generation_assets"))
        conn.execute(text("DELETE FROM grid_nodes"))
    with FIXTURE.open(encoding="cp1252", newline="") as f:
        result = parse_repd_rows(csv.DictReader(f), "REPD Q1 2026", date(2026, 5, 6))
    load_generation_records(db_engine, result.records)
    load_grid_records(db_engine, [
        GridNodeRecord(
            id="ssen:harbour-primary", name="Harbour Primary", operator="SSEN",
            easting=_EASTING, northing=_NORTHING, voltage_kv=33.0,
            firm_headroom_mw=40.0, headroom_confidence=Confidence.MEDIUM,
            headroom_unit="MVA", source="test-ssen", as_of=date(2026, 3, 1),
        ),
    ])
    return db_engine


@pytest.mark.db
def test_power_options_surfaces_real_generation_with_provenance(seeded):
    out = power_options("UK", lat=_LAT, lon=_LON, target_mw=8.0)

    assert out["generation_capability"]["available"] is True
    assert out["generation_capability"]["confidence"] == "medium"

    by_id = {a["id"]: a for a in out["generation"]}
    assert "repd:3581" in by_id  # Lochelbank, 8.67km

    loch = by_id["repd:3581"]
    assert loch["technology"]["value"] == "onshore_wind"
    assert loch["status"]["value"] == "operational"
    assert loch["capacity_mw"]["value"] == pytest.approx(9.6)
    assert loch["capacity_mw"]["unit"] == "MW"
    assert loch["distance_m"]["value"] == pytest.approx(8_670, rel=0.05)
    # No subsidy field in REPD for this asset -> ABSENT, never "merchant".
    assert loch["subsidy_regime"]["value"] is None
    assert loch["subsidy_regime"]["confidence"] == "absent"
    assert loch["offtake_availability"]["confidence"] == "absent"
    # The curtailment overlay is deferred, so this is ABSENT by design.
    assert loch["curtailment_signal"]["confidence"] == "absent"


@pytest.mark.db
def test_out_of_wire_range_asset_is_surfaced_but_not_in_the_package(seeded):
    out = power_options("UK", lat=_LAT, lon=_LON, target_mw=8.0)
    by_id = {a["id"]: a for a in out["generation"]}
    # Binn Eco Park is 10.47km away: inside the 20km search radius, outside the
    # 10km max_private_wire_m. It must be visible as context but unusable.
    binn = by_id["repd:4817"]
    assert binn["distance_m"]["value"] == pytest.approx(10_470, rel=0.05)
    assert binn["subsidy_regime"]["value"] == "roc"
    assert binn["offtake_availability"]["value"] == "partial"
    route_notes = " ".join(r["notes"] for r in out["package"]["routes"])
    assert "repd:4817" not in route_notes


@pytest.mark.db
def test_grid_route_is_preferred_over_the_more_expensive_ppa_package(seeded):
    """Grid: 8 * 500k = 4.0m. Lochelbank PPA: 8*350k + 8.67km*400k + 8*400k
    = 2.8m + 3.47m + 3.2m = 9.47m. The cheapest firm package must win."""
    out = power_options("UK", lat=_LAT, lon=_LON, target_mw=8.0)
    assert out["package"] is not None
    assert {r["kind"] for r in out["package"]["routes"]} == {"grid"}
    assert out["package"]["secured_firm_mw"]["value"] == 8.0
    assert out["package"]["est_total_cost"]["value"] == pytest.approx(4_000_000.0)


@pytest.mark.db
def test_ppa_package_is_selected_when_no_grid_route_exists(seeded):
    """Removing grid headroom leaves the private-wire route as the only firm
    option -- the acceptance criterion's "surfaces as a power route"."""
    with seeded.begin() as conn:
        conn.execute(text("DELETE FROM grid_nodes"))
    out = power_options("UK", lat=_LAT, lon=_LON, target_mw=8.0)
    kinds = {r["kind"] for r in out["package"]["routes"]}
    assert kinds == {"ppa_private_wire", "bess_firming"}
    ppa = next(r for r in out["package"]["routes"] if r["kind"] == "ppa_private_wire")
    assert "repd:3581" in ppa["notes"]
    assert "km run" in ppa["notes"]
    # 8*350k + 8.67km*400k + 8*400k
    assert out["package"]["est_total_cost"]["value"] == pytest.approx(9_468_000.0, rel=0.01)
```

- [ ] **Step 6: Run it to confirm it fails (before any wiring)**

Run: `pytest tests/core/test_tools_generation_db.py -v -m db`
Expected: FAIL with `KeyError: 'generation_capability'` — `power_options` does not yet
emit either new key, and `UKPack.generation` still returns `[]`. If this passes, the
wiring was applied out of order; reset it and re-run before continuing.

Now do Steps 1-4.

- [ ] **Step 7: Run the tests**

Run: `pytest tests/core/test_tools_generation_db.py -v -m db`
Expected: all four PASS. If `test_ppa_package_is_selected_when_no_grid_route_exists`
fails on the cost assertion, print the actual value and check it against
`8 * 350_000 + (distance_km * 400_000) + 8 * 400_000` using the distance the query
actually returned — the fixture distance is ~8.67 km but the exact metre value depends on
PostGIS, hence `rel=0.01`.

- [ ] **Step 8: Run everything**

Run: `pytest -q && ruff check . && pytest -q -m db`
Expected: all green.

- [ ] **Step 9: Update the spec's Phase 3 entry**

In `rtb-site-tool-build-spec.md`, replace the Phase 3 block (line 252-253) with:

```markdown
**Phase 3 — Generation / PPA.** `generation.py` (REPD); wire PPA route into `power_strategy.py`.
*Accept:* a Scottish point returns nearby REPD generation with capacity/technology/status/distance, all provenance-tagged; subsidy regime present where REPD populates it and explicitly ABSENT — never "merchant" — where it does not; an operational onshore-wind asset within `max_private_wire_m` yields a `ppa_private_wire`+`bess_firming` package with distance-aware cost, selected when no cheaper firm grid route exists; out-of-range and offshore assets are surfaced as context but excluded from the package; `curtailment_signal`, `connection_point` and AIGZ flags remain ABSENT by design.

**Phase 3b — Scotland overlays + subsidy truth.** `overlays/curtailment.py`, `overlays/aigz.py`, and the Ofgem Renewables & CHP Register + LCCC CfD join (shares the queue layer's fuzzy-matching work). Deferred from Phase 3 because neither overlay has an authoritative published boundary dataset. **Must land before Phase 5** — the April-2027 constraint-power discount feeds the exit case in the credit pack.
*Accept:* a curtailed-wind asset within private-wire range surfaces with a real curtailment signal; AIGZ + discount flags populate; subsidy regime resolves for operational Scottish wind via the register join.
```

- [ ] **Step 10: Commit**

```bash
git add app/packs/uk/__init__.py app/packs/uk/capability.py app/core/tools.py \
        tests/packs/test_uk_skeleton.py tests/core/test_tools_generation_db.py \
        rtb-site-tool-build-spec.md
git commit -m "feat: wire generation layer into the pack and power_options

Phase 3 acceptance: real REPD assets near the Perth point surface with full
provenance; Binn Eco Park (10.47km) is visible as context but excluded from the
package by the 10km wire gate; the grid route wins on cost at 8MW, and removing
grid headroom promotes the Lochelbank private-wire + BESS package.

Spec Phase 3 acceptance criteria rewritten (the originals depended on the cut
overlays) and Phase 3b added, gated to land before Phase 5."
```

---

## Owner ruling during execution (2026-07-29) — generation result cap

Task 6's review flagged the plan-mandated `limit=10` in `UKPack.generation` as
load-bearing. Measured against the full 14,289-row extract (400-point sample): a median
of **101** assets lie within the 20 km search radius (p90 207, max 272), a median of **33**
lie within the 10 km wire gate alone (p90 71, max 125), and at **85%** of sampled points the
largest eligible asset falls outside the nearest 10. The Perth fixture holds only 5 assets
in radius, which is why no test caught it.

Owner ruled: **profile-driven cap plus a truncation signal.** `ScoringProfile` gains a
required `search_limits: dict[str, int]` (`{"generation": 500}`), `UKPack.generation`
resolves its limit from it, and `power_options` emits `generation_truncated` when the cap
is reached — so a cap can never truncate silently. This supersedes the `limit=10` in
Task 6 Step 1.

## Verification Checklist

Run before declaring the phase complete:

- [ ] `pytest -q` — unit suite green
- [ ] `pytest -q -m db` — DB suite green (needs `colima start && docker-compose up -d db`)
- [ ] `ruff check .` — clean
- [ ] `alembic upgrade head` on a fresh `rtb_test` succeeds from empty
- [ ] `python -m app.packs.uk.ingest.load_generation /tmp/repd_full.csv` reports
      `loaded 14289 ... (27 rows skipped)`
- [ ] The loud-failure path raises `ValueError` naming the missing column
- [ ] `grep -rn "merchant" app/` returns only the pre-existing `models.py` docstring
      comment — no code path infers `merchant` from a blank

## Deferrals carried past Phase 3

Copy into the Phase 3b / Phase 4 plan:

- **Phase 3b:** `overlays/curtailment.py`, `overlays/aigz.py`, Ofgem Renewables & CHP
  Register + LCCC CfD join for subsidy truth (fuzzy name matching, shared with the queue
  rework). Must precede Phase 5.
- **Pre-Phase 4:** queue token-set matching + SPEN GSP/BSP node identity; queue confidence
  model and Gate mapping before the queue feeds any gate.
- **Owner decisions:** OCOD columns (needs an HMLR account; the CCOD fixture stays
  SYNTHETIC until then); SSEN MVA→MW power-factor calibration; `max_private_wire_m`,
  `cost_per_km_wire`, `cost_per_mw` calibration against real comps; a live
  `pytest -m llm` run before the Phase 5 demo.
- **Housekeeping:** shared ingest `_num`/`_parse` helper (now duplicated across
  `grid.py`, `land.py` and `repd.py`); shared `tests/packs/_seeds.py` fixture helper;
  stored-tenure branch test when leasehold data lands; name-in-two-groups enforcement;
  `owners_for` batching; resolution persistence; DB test row leakage across files.

### Added by the final whole-branch review (2026-07-29)

The execution ledger lives under git-ignored `.superpowers/`, so everything the final
review ruled "safe to carry" is recorded here instead — this section is the durable record.

**Must be resolved before Phase 5** (alongside Phase 3b's own pre-Phase-5 gate):

- **`secured_firm_mw` is derived from nameplate capacity.** A 9.6 MW wind farm currently
  "secures" 8 MW firm. Intermittent nameplate is not firm capacity even with BESS attached;
  the credit pack cannot rest on this figure.

**Carry into Phase 3b / Phase 4:**

- **Design-vs-code divergence on `INTERMITTENT_TECHNOLOGIES`** (`power_strategy.py:104-115`).
  The code uses it as a second *exclusion* gate; design §5.4 says it should govern whether
  BESS firming is *attached*. So a firm-but-eligible technology is silently dropped rather
  than given a firm private-wire route. Unreachable with the shipped profile (the two sets
  overlap completely), and the comment now describes actual behaviour. Resolve by either
  implementing conditional firming with a synthetic-profile test, or amending the design.
  Concrete trigger: adding `biomass_waste` to `eligible_technologies` (Binn Eco Park is a
  real operational example) would silently return no route.
- **`power_routes[*]["firm"]` is read nowhere**, and `gas`/`smr` are advertised as viable
  but never enumerated by the engine — so a gas-bridgeable site gets `package=None` and is
  then vetoed by the `no_firm_power_route` gate.
- **Money carries no currency.** Every `est_cost`/`est_total_cost` has `unit=None`. Read the
  currency from `profile.financing["currency"]` rather than hardcoding it in core.
- **MVA is compared against MW** and relabelled MW (`power_strategy.py:64`). This is the
  known SSEN power-factor owner decision; the phase's own e2e seeds `headroom_unit="MVA"`.
- **`UKPack.grid` still has a hardcoded `limit=5` and no truncation signal** — the same
  defect the owner ruled on for generation. Apply `search_limits["grid"]` plus a
  `grid_truncated` flag for consistency.
- **Two test nits introduced by the final fix wave** (both cosmetic, parked with rulings):
  the two SQL-seeded rows in `tests/packs/test_uk_generation_db.py` sit at an exact
  distance tie (both √2·1000 m) and `generation.py`'s `_QUERY` has no `ORDER BY` tiebreaker,
  so `test_load_is_idempotent`'s id-order comparison relies on PostgreSQL sort stability —
  add `, id` to the `ORDER BY` or offset one row; and
  `test_deferred_fields_are_absent_with_explanatory_source` (`limit=1`) now reads a
  synthetic row rather than real REPD data, though its assertions are on
  unconditionally-ABSENT fields so it still holds.
- **Minors:** `Sourced.confidence` serialised as `str` where it is an enum; the e2e fixture
  has no teardown; `_num` mangles scientific notation (unreachable — REPD cells are plain
  decimals); `_STATUS_UNMAPPED`'s remaining untested paths; the T4 idempotency test never
  exercises `ON CONFLICT … UPDATE`; no test at the exact `ST_DWithin` radius boundary;
  `sources.py` notes say "4.72MB" where the report says "~4.95MB" (MiB vs decimal MB, both
  correct, unit unlabelled); design doc §3.2 lists key names superseded by the owner ruling.
