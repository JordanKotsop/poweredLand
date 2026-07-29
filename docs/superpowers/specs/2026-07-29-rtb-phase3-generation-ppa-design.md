# Phase 3 design — Generation (REPD) + PPA route

**Date:** 2026-07-29
**Spec reference:** `rtb-site-tool-build-spec.md` §10 Phase 3, §8.1 (generation sources), §11 (cross-cutting)
**Status:** design approved, ready for implementation planning

---

## 1. Scope

Phase 3 delivers the **generation layer from REPD** and wires the **PPA / private-wire
route** into the power engine with real distance economics.

**In scope**

- `app/packs/uk/ingest/repd.py` — pure REPD parse
- `app/packs/uk/ingest/load_generation.py` — CLI loader
- `app/packs/uk/generation.py` — PostGIS spatial query
- `generation_assets` table + migration
- `GenerationAsset.distance_m` added to the canonical model
- `power_strategy.py` — private-wire distance gate, per-km wire cost, profile-driven
  technology eligibility
- `UKPack.generation()` made real; `power_options` surfaces generation
- A carried-deferral cleanup task (§8)

**Cut from Phase 3** (owner decision, 2026-07-29)

`overlays/curtailment.py` and `overlays/aigz.py` are **deferred to a new Phase 3b**.
Neither has an authoritative published boundary dataset: curtailment zones must be
*derived* from NESO constraint/balancing data, and AI Growth Zones are a policy
designation with announced locations but no published geodataset. Building either now
would mean presenting hand-derived geometry as ingested data, against spec §11 and §12.

Consequences carried through the whole design:

- `GenerationAsset.curtailment_signal` stays ABSENT — the overlay was its only source
- AIGZ / April-2027 constraint-discount flags are not populated
- The spec's Phase 3 acceptance criteria are rewritten accordingly (§7)

---

## 2. Data source: REPD

**Renewable Energy Planning Database**, DESNZ, quarterly.

- Publication: Q1 2026 extract, published 2026-05-06
- Verified URL (2026-07-29):
  `https://assets.publishing.service.gov.uk/media/69fc56908cc72d2f863ea58d/REPD_publication_Q1_2026.csv`
- Landing page (re-resolve from here when the asset URL 404s):
  `https://www.gov.uk/government/publications/renewable-energy-planning-database-monthly-extract`
- Licence: OGL v3.0
- 14,316 rows, 53 columns, 4.72 MB

Portal quirk worth pinning: the landing-page slug still says `monthly-extract`, but the
dataset is published **quarterly** (a `.../renewable-energy-planning-database-quarterly-extract`
page also exists). The slug above is the one verified to resolve and serve the Q1 2026
asset on 2026-07-29; check both if it 404s.

**Pinned facts, measured against the real file:**

| Fact | Value |
|---|---|
| Encoding | **cp1252** — hard-fails on `utf-8-sig` (byte `0xa0` at position 5457) |
| Coordinates | `X-coordinate` / `Y-coordinate` are OSGB eastings/northings = **EPSG:27700**, already the pack working CRS — no reprojection |
| Distinct technologies | 25, including a literal `Unknown` |
| Distinct statuses | 15 |
| Countries | England 10,297 / Scotland 2,668 / Wales 821 / NI 529 |
| `Ref ID` | 100% unique, 0 blank across all 14,316 rows — safe as primary key |
| `Record Last Updated (dd/mm/yyyy)` | 100% parseable, 0 blank; range 2001-05-05 → 2026-04-24 |

### 2.1 Subsidy-column sparsity — the measurement that shaped the design

Fill rates on the exact PPA candidate population (operational wind + solar, n=2,219):

| Column | Populated |
|---|---|
| `RO Banding (ROC/MWh)` | 6.1% |
| `FiT Tariff (p/kWh)` | 2.9% |
| `CfD Allocation Round` | 2.6% |
| `CfD Capacity (MW)` | 2.6% |
| **any of the four** | **8.7%** |

**91.3% have no subsidy field at all. In Scotland (n=395) it is 93.2%** — 368 of 395
assets blank.

A naive `blank → merchant → strong offtake` derivation would therefore label ~93% of
Scottish candidates as highly motivated PPA counterparties **on the basis of missing
data**. That is a false-positive generator aimed at the tool's most consequential
output, and it violates spec §11 ("never a silent zero").

The *positive* direction is trustworthy: a populated `CfD Capacity (MW)` really does mean
the asset holds a CfD. So the derivation is asymmetric by design (§5.3), and
`offtake_availability` **does not gate** anything.

By contrast the layer's spine is solid: `X`/`Y-coordinate` 99.9% populated,
`Installed Capacity (MWelec)` 99.3%.

**Subsidy truth requires a later join** to Ofgem's Renewables & CHP Register (RO/FiT
accreditation) and the LCCC CfD register. That join is name/operator fuzzy matching —
the same token-set machinery the queue layer already needs — so the two should land
together in Phase 3b.

---

## 3. Architecture

Mirrors the Phase 1 grid pattern exactly (`grid.py` / `ingest/grid.py` /
`ingest/load_grid.py`), so reviews and later phases need no new mental model.

### 3.1 New files

| File | Role |
|---|---|
| `app/packs/uk/ingest/repd.py` | Pure parse. `REPD_COLUMNS` pinned byte-exact to the real header, `GenerationAssetRecord`, `parse_repd_rows() -> ParseResult`. No I/O, no DB. |
| `app/packs/uk/ingest/load_generation.py` | CLI + upsert. Opens the CSV with `encoding="cp1252"`. |
| `app/packs/uk/generation.py` | `nearby_generation(engine, point, radius_m, limit) -> list[GenerationAsset]`. Distance via `ST_Distance`, `ORDER BY dist_m` — same shape as `nearby_nodes`. |
| `app/db/migrations/versions/*_generation_assets.py` | `generation_assets` table + GIST index on `geom`. |
| `tests/fixtures/uk/repd_sample.csv` | **Real** rows (Perth-area subset), cp1252, header preserved byte-exact. |

### 3.2 Changed files

| File | Change |
|---|---|
| `app/packs/uk/sources.py` | Add `REPD_GENERATION` SourceRef: pinned URL, `retrieved=2026-07-29`, notes recording cp1252, EPSG:27700, and the measured sparsity as the stated reason offtake cannot gate. |
| `app/core/models.py` | `GenerationAsset.distance_m: Sourced[float]`, mirroring `GridNode`. |
| `app/core/pack.py` | `ScoringProfile` gains `search_radii: dict[str, float]` (§5.5). No change to the `CountryPack` protocol. |
| `app/core/engine/power_strategy.py` | Distance gate, per-km wire cost, profile-driven eligibility (§5.4). |
| `app/packs/uk/scoring.py` | New keys: `max_private_wire_m`, `cost_per_km_wire`, `eligible_technologies`, `generation_search_radius_m`, `grid_search_radius_m`. |
| `app/packs/uk/capability.py` | `generation` → `available=True`, `MEDIUM`, cadence quarterly; note records subsidy/offtake ABSENT pending the Phase 3b join. |
| `app/core/tools.py` | Surface generation in `power_options`; radii read from profile, replacing the `radius_m=10_000` literal. |
| `app/packs/uk/__init__.py` | `UKPack.generation()` becomes real. |

### 3.3 Table `generation_assets`

```
id                   text PRIMARY KEY        -- "repd:<Ref ID>"
site_name            text
operator             text
geom                 geometry(Point, 27700)  -- GIST indexed
technology           text                    -- normalised, nullable
technology_raw       text
status               text                    -- normalised
status_raw           text
capacity_mw          double precision        -- nullable
capacity_confidence  text
subsidy_regime       text                    -- nullable
subsidy_confidence   text
source               text
as_of                date
ingested_at          timestamptz DEFAULT now()
```

`technology_raw` / `status_raw` are retained so a vocabulary mis-map is debuggable after
ingest without re-downloading 4.7 MB.

`id` is `repd:<Ref ID>`, safe because `Ref ID` is unique and never blank (§2).
`as_of` is the per-row `Record Last Updated` date (100% parseable, so no fallback fires in
practice; the parser still falls back to the publication date for robustness). Per-row
freshness is preferable to a single dataset vintage because spec §11 requires surfacing
staleness, and these rows range from 2001 to 2026.

**Three model fields get no column.** `curtailment_signal` (the cut overlay was its only
source) and `connection_point` (REPD has no such field) are constructed as
`Sourced.absent()` in the query layer with a source string naming why — no dead columns
implying data might arrive. `offtake_availability` is **derived at query time** from
`subsidy_regime` (§5.3) rather than stored, since it is a pure function of it; storing
both would allow the two to drift.

---

## 4. Ingest

Flow: REPD CSV (cp1252) → `csv.DictReader` → `parse_repd_rows` → records → upsert.

**Ingest breadth: all 14,316 rows**, all technologies and statuses. One cheap table; the
2,605 `Battery` rows are already present when `bess_firming` and Phase 4 want them, and
no second migration is needed later. The engine filters to operational intermittent.

**Skip rules** (counted and reported, per the `ParseResult.skipped` convention): no
`Ref ID`, or no X/Y coordinate. That is 2 of 2,219 on the candidate set.

**Blank capacity keeps the row** with `capacity_mw=None` + `Confidence.ABSENT` — the SPEN
headroom precedent. Never a fabricated zero.

**Fails loudly on schema drift.** The loader asserts every pinned column is present and
raises `ValueError` naming any that are missing — the `ocod` `NotImplementedError`
precedent from Phase 2 Task 5, rather than silently mis-mapping a reshuffled export.

---

## 5. Normalisation and engine logic

All normalisation is pack-side. Facts live in the pack; logic lives in the core.

### 5.1 Technology (25 raw values)

| Raw | Canonical |
|---|---|
| `Wind Onshore` | `onshore_wind` |
| `Wind Offshore` | `offshore_wind` |
| `Solar Photovoltaics` | `solar` |
| `Battery` | `bess` |
| `Small Hydro`, `Large Hydro` | `hydro` |
| `Pumped Storage Hydroelectricity` | `pumped_storage` |
| `Biomass (dedicated)`, `Biomass (co-firing)`, `EfW Incineration`, `Anaerobic Digestion`, `Landfill Gas`, `Sewage Sludge Digestion`, `Advanced Conversion Technologies` | `biomass_waste` |
| `Tidal Stream`, `Tidal Lagoon`, `Shoreline Wave` | `marine` |
| `Geothermal`, `Hot Dry Rocks (HDR)` | `geothermal` |
| `Hydrogen`, `Fuel Cell (Hydrogen)` | `hydrogen` |
| `Flywheels`, `Compressed Air Energy Storage`, `Liquid Air Energy Storage` | `storage_other` |
| `Unknown` | **ABSENT** — not a guess |

Explicit `onshore_wind` / `offshore_wind` rather than a bare `"wind"`, because the
distinction is load-bearing:

- **Core** `INTERMITTENT_TECHNOLOGIES` contains both — intermittency is physics, universal,
  and drives whether a route needs firming.
- **Profile** `eligible_technologies = ("onshore_wind", "solar")` — which technologies can
  host a private wire is commercial and country-specific.

Without that split, offshore wind becomes a PPA candidate gated only by distance. Its
REPD coordinates sit in the sea and some farms are within 10 km of coastal land, so this
would produce real false positives. Cost of the vocabulary change: one line in
`tests/engine/test_power_strategy.py:32`.

### 5.2 Status (15 raw values)

| Raw | Canonical |
|---|---|
| `Operational` | `operational` |
| `Under Construction` | `under_construction` |
| `Awaiting Construction`, `Application Granted` | `consented` |
| `Application Submitted`, `Appeal Lodged`, `Revised` | `in_planning` |
| `Application Refused`, `Appeal Refused`, `Application Withdrawn`, `Appeal Withdrawn`, `Abandoned`, `Planning Permission Expired` | `dead` |
| `Decommissioned` | `decommissioned` |
| `No Application Required` | `no_application_required` — not silently `operational` |

Only `operational` assets are PPA candidates (already enforced in
`_firmed_generation_candidates`).

### 5.3 Subsidy regime and offtake availability

Populated-only derivation, precedence `cfd > roc > fit`:

| Condition | `subsidy_regime` | Confidence |
|---|---|---|
| `CfD Capacity (MW)` or `CfD Allocation Round` populated | `cfd` | MEDIUM |
| `RO Banding (ROC/MWh)` populated | `roc` | MEDIUM |
| `FiT Tariff (p/kWh)` populated | `fit` | MEDIUM |
| all four blank | `Sourced.absent()` | ABSENT |

**A blank must never map to `merchant`.** See §2.1.

`offtake_availability` derives from the regime at LOW confidence — an inference on an
inference: `cfd` → `committed`, `fit` → `committed`, `roc` → `partial`, absent → ABSENT.
It is computed in `generation.py` at query time, not stored (§3.3).

**The engine does not gate on `offtake_availability`.** It is surfaced in
`power_options` output only. Gating becomes possible after the Phase 3b Ofgem/LCCC join.

### 5.4 Engine: `_firmed_generation_candidates`

Four additions. The firmness gate itself is untouched — `bess_firming` remains mandatory
for every intermittent route.

1. **Eligibility** — skip if `technology not in cfg["eligible_technologies"]`
2. **Distance gate** — skip if `distance_m.is_absent` or `value > cfg["max_private_wire_m"]`
   (fail closed: an unknown distance is excluded, not admitted)
3. **Cost** — `target_mw * cost_per_mw + (distance_km * cost_per_km_wire)`
4. **Notes** — route `notes` state the distance, so output explains its own gating

**Both technology checks are retained**, and they answer different questions:

- `cfg["eligible_technologies"]` (profile) — *may this technology host a private wire
  here?* A commercial, country-specific question. Governs PPA candidacy.
- `INTERMITTENT_TECHNOLOGIES` (core) — *does this technology need firming?* Physics,
  universal. Governs whether `bess_firming` is attached to the route.

Collapsing them into one check would mean a future firm, eligible technology (biomass,
gas) silently acquired a redundant BESS route, or an offshore asset was treated as firm.

### 5.5 Profile defaults

All are indicative LOW-confidence config for route ranking only, and all are
owner-calibration items (spec §12).

Inside `power_routes["ppa_private_wire"]` — already typed `dict[str, dict]`, so no core
schema change:

| Key | Default | Note |
|---|---|---|
| `max_private_wire_m` | `10_000` | economic wire-length ceiling |
| `cost_per_km_wire` | `400_000` | £/km HV private wire incl. wayleave allowance |
| `eligible_technologies` | `("onshore_wind", "solar")` | private-wire hosts |

In a **new** `ScoringProfile.search_radii: dict[str, float]` field (§3.2), since query
radii are neither route economics nor financing:

| Key | Default | Note |
|---|---|---|
| `"generation"` | `20_000` | retires the `radius_m=10_000` literal in `tools.py:52` |
| `"grid"` | `20_000` | preserves the existing `UKPack.grid` default |

**Radius plumbing is asymmetric, deliberately.** The `CountryPack` protocol declares
`generation(self, point, radius_m: float)` but only `grid(self, point)`. So `tools.py`
reads `pack.scoring.search_radii["generation"]` and passes it explicitly, while
`UKPack.grid` resolves its own radius from the profile internally when the caller omits
it (`radius_m: float | None = None`). This keeps the protocol untouched — a future PL pack
implementing bare `grid(point)` stays conformant — and resolves the carried deferral,
which was specifically about the `tools.py` literal.

The search radius (20 km) is deliberately **wider** than the wire gate (10 km):
`power_options` surfaces nearby generation as context even when it cannot host a wire,
and the engine explains the exclusion.

---

## 6. Degradation and error handling

| Situation | Behaviour |
|---|---|
| Capacity ABSENT | Asset kept and surfaced; excluded from PPA candidacy (nothing to compare to target) |
| Distance ABSENT | **Excluded** — fail closed |
| Technology ABSENT (`Unknown`) | Not in eligible set → excluded |
| No assets in radius | `generation()` returns `[]`; `select_package` falls back to grid-only, as in Phase 1 |
| REPD header reshuffled | Loader raises `ValueError` naming missing columns |
| Subsidy blank | ABSENT, never `merchant` |

Capability registry flips `generation` to `available=True` / `MEDIUM`, with notes
recording that subsidy and offtake are ABSENT pending Phase 3b.

---

## 7. Acceptance criteria (replacing the spec's Phase 3 line)

The spec's original Phase 3 criteria depend on the cut overlays and must be rewritten:

> **Phase 3 — Generation / PPA.** `generation.py` (REPD); wire PPA route into
> `power_strategy.py`.
> *Accept:* a Scottish point returns nearby REPD generation with
> capacity/technology/status/distance, all provenance-tagged; subsidy regime present
> where REPD populates it and explicitly ABSENT — never "merchant" — where it does not;
> an operational onshore-wind asset within `max_private_wire_m` yields a
> `ppa_private_wire` + `bess_firming` package with distance-aware cost, selected when no
> cheaper firm grid route exists; out-of-range and offshore assets are surfaced as
> context but excluded from the package; `curtailment_signal`, `connection_point` and
> AIGZ flags remain ABSENT by design.

**New spec entry — Phase 3b — Scotland overlays + subsidy truth.**
`overlays/curtailment.py`, `overlays/aigz.py`, and the Ofgem Renewables & CHP Register +
LCCC CfD join (shares the queue layer's fuzzy-matching work). Numbering of Phases 4–7 is
unchanged to avoid churning the execution ledger. **Phase 3b must land before Phase 5**,
because the April-2027 constraint-power discount feeds the exit case in the credit pack.

---

## 8. Carried deferrals absorbed by Phase 3

Scope decision (2026-07-29): **correctness bugs + items explicitly tagged Phase 3**.
Phase-4-gated queue work and owner decisions are not in scope.

Run as the first task, before feature work:

1. `resolve.py` — reject `ABSENT` as a resolver group confidence; delete the dead
   `TypeError` catch on the same line
2. `Owner.resolved_group` — **fill** it in `land_ownership` by mapping each owner to its
   resolved group (Phase 2 Task 6 promised a tool-layer fill; Task 8 never delivered it)
3. `ORDER BY inspire_id` on the parcels query
4. `radius_m` → profile config (subsumed by §5.5)
5. Prompt-injection acknowledgment comment in `resolve.py`
6. Reword the stale queue capability note ("until Phase 2 resolve" → "until the
   queue-matching rework, pre-Phase 4")

**Still deferred** (unchanged): queue token-set matching and SPEN GSP/BSP node re-cut
(pre-Phase 4); queue confidence model and Gate mapping; shared `tests/packs/_seeds.py`
helper; stored-tenure branch test; name-in-two-groups enforcement; `owners_for`
batching; resolution persistence; CLI arg validation; DB test row leakage.

**Owner decisions outstanding:** OCOD columns (needs an HMLR account — CCOD fixture stays
SYNTHETIC until then); SSEN MVA→MW power-factor calibration; live `pytest -m llm` run
before the Phase 5 demo.

---

## 9. Testing

### 9.1 Unit — `tests/packs/test_repd_parse.py`

- Pinned header map matches the real fixture header byte-exact
- All 25 technology mappings, including `Unknown` → ABSENT
- All 15 status mappings
- Subsidy precedence `cfd > roc > fit`
- **All-blank → ABSENT, asserted explicitly not `"merchant"`** (the load-bearing
  regression, given 91.3% blanks)
- Blank capacity retained with ABSENT
- Rows missing coords or `Ref ID` skipped and counted
- Fixture is **not** decodable as UTF-8 — pins the cp1252 requirement so it cannot rot
  (closes the gap where the NESO BOM quirk had no regression test)

### 9.2 Unit — `tests/engine/test_power_strategy.py` additions

- In-range asset admitted; out-of-range excluded
- Absent distance excluded (fail closed)
- Per-km term changes ranking
- `offshore_wind` excluded despite being intermittent and in range
- PPA+BESS package selected when no viable grid route exists
- Existing firmness tests unchanged
- `tests/core/test_core_purity.py` extended: `power_strategy` imports no pack modules

### 9.3 DB (`-m db`)

- `tests/packs/test_uk_generation_db.py` — seed the real fixture; the three Perth assets
  return distance-ordered; radius respected; `roc` on Binn Eco Park, ABSENT on the others
- `tests/core/test_tools_generation_db.py` — e2e `power_options` at
  `56.383217, -3.426759`, target 8 MW: generation surfaced with full provenance, grid
  package selected

### 9.4 Real-data fixture basis

Verified against REPD Q1 2026 near the Perth point already used by the Phase 1–2 e2e
tests (`56.383217, -3.426759` → BNG `311998, 722129`):

| Asset | Technology | Status | Capacity | Distance | Subsidy |
|---|---|---|---|---|---|
| Lochelbank Wind Farm II | Wind Onshore | Operational | 9.6 MW | 8.67 km | blank |
| Errol Estate | Solar PV | Operational | 13.0 MW | 9.41 km | blank |
| Binn Eco Park - Wind Farm | Wind Onshore | Operational | 10.0 MW | 10.47 km | `RO Banding = 0.9` |
| Aviva Headquarters | Solar PV | Operational | 1.8 MW | 2.18 km | blank |
| Perth Wastewater Treatment Works | Solar PV | Operational | 0.4 MW | 2.55 km | blank |

This one fixture exercises every branch: the populated→derive path (Binn Eco Park is the
only in-range asset with a subsidy value) and the blank→ABSENT path; the sub-1 MW assets
exercise the capacity filter against an 8 MW target; and with the default
`max_private_wire_m = 10_000`, Lochelbank (8.67 km) qualifies while Binn Eco Park
(10.47 km) is surfaced-but-excluded — the exact pair of behaviours worth pinning.

**Note on the e2e:** with profile defaults the grid route wins on cost (£4.0M for 8 MW at
Harbour Primary, versus ~£9.5M for Lochelbank PPA + wire + BESS), so the PPA package is a
considered candidate but not the selected one. "PPA surfaces as a power route" is
therefore demonstrated by the no-viable-grid unit test in §9.2, while the DB e2e asserts
surfacing, provenance, and grid-preferred selection.

---

## 10. Implementation task slicing

| # | Task |
|---|---|
| 1 | Carried-deferral cleanup (§8) + new profile keys (§5.5) |
| 2 | `sources.py` REPD pin + real cp1252 fixture |
| 3 | `ingest/repd.py` parse module + unit tests (§9.1) |
| 4 | Migration + `load_generation.py` + `generation.py` DB query |
| 5 | Engine distance gate / per-km cost / eligibility + unit tests (§9.2) |
| 6 | Pack wiring + `power_options` output + capability flip + e2e acceptance (§9.3) |
