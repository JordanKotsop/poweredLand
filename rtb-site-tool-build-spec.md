# RTB Site Sourcing Tool — Build Specification

> **Audience:** Claude Code. This is a build spec, not a finished design to admire. Build it in the phases in §10, in order. Each phase has acceptance criteria — meet them before moving on.
>
> **Two rules that govern every decision in this doc:**
> 1. **Facts about a place live in a country pack; logic lives in the core.** If a change would touch more than one pack, it belongs in the core. If it's a fact about a jurisdiction, it belongs in a pack. Never hardcode UK data sources, thresholds, or law into the core.
> 2. **Deterministic outputs must be deterministic.** Grid headroom, firmness, LTV, recovery ratio, and RTB dates are computed and unit-tested, with provenance. The LLM is used only for judgment over messy inputs (planning history, title interpretation, entity resolution, narrative). The LLM must never invent a headroom figure or a queue position.

---

## 1. What we're building

A tool that finds land parcels worth acquiring to develop to **Ready-to-Build (RTB)** for data centres, quantifies the cost and time to get each to RTB, flags the specific blockers, and produces a **bankable per-site credit pack** to support a land-acquisition-to-RTB debt facility. The business model is: raise a facility, acquire raw land, de-risk it to RTB (land + power + consent secured), and flip the shovel-ready site to a DC operator. Value created ≈ powered-land value − raw-land value − cost-to-RTB.

The tool is **geography-pluggable**: a stable core plus swappable country packs. **The UK is the first pack; Scotland is the first live region.** Poland and the US are planned later packs and exist in this spec only as stubs that prove the seam holds.

### Domain glossary (grounding for the agent)
- **RTB (Ready-to-Build):** land with secured tenure, secured firm power (or firm connection offer), planning consent, and no unresolved fatal constraints — the state a DC operator will pay a premium for.
- **Powered land:** land with a secured grid/power connection. Trades at a large premium to raw land; that spread is the margin.
- **Firm power:** power available ~24/7 at the target load. Intermittent generation (wind/solar) is *not* firm on its own and must be paired with a firming source (grid import, BESS, or gas) before it counts toward secured MW.
- **Blocker tiers:** `hard` (fatal — don't finance), `conditional` (resolvable — this is "the lift", each with cost/time/probability), `watch` (priced as risk, not gating).
- **Recovery ratio:** raw/as-is land value ÷ loan. If ≥1.0 the lender is largely secured on the land even if RTB fails — the single most important financing metric.
- **DNO / TSO / NESO:** distribution network operator / transmission system operator / the GB system operator running the connection queue.

---

## 2. Architecture

```
Country packs (swappable)            Stable core (written once)
──────────────────────────          ─────────────────────────────────────
[UK pack]  ─┐                        Canonical model (PostGIS)
[PL stub]  ─┼─▶ CountryPack ────────▶ Engine:
[US stub]  ─┘   interface              • power-strategy + firmness gate
                + normalisation        • RTB critical-path
                                       • blocker register (tiering/sequencing)
   Capability & confidence             • credit metrics
   registry per pack ─────────────▶    • scoring (config-driven)
                                     ─▶ Query API + per-site credit pack
                                     ─▶ Skills layer (judgment) calls the engine tools
```

Everything left of the `CountryPack` interface is per-country. Everything right of it is written once. The capability registry and the scoring profile are the seams that let one engine behave correctly in a data-rich jurisdiction (UK) and a data-poor one (PL) with no code changes.

---

## 3. Tech stack

- **Language:** Python 3.12 (geospatial + ETL + LLM orchestration ecosystem).
- **API:** FastAPI + Uvicorn.
- **Datastore:** PostgreSQL 16 + **PostGIS** (all geometry, spatial joins, capability/provenance columns).
- **Geospatial:** GeoPandas, Shapely, pyproj (CRS), GDAL/Fiona (GML/shapefile ingest).
- **Migrations:** Alembic.
- **LLM:** Anthropic API (Claude) for entity resolution, planning/title judgment, and narrative generation. Model choice configurable; route cheap calls to Haiku, judgment calls to Sonnet/Opus.
- **Skills:** Claude Code `SKILL.md` files (see §9) — method, not facts.
- **Frontend (Phase 6):** React + MapLibre GL (map-first query UI). Deferred; API-first.
- **Infra:** docker-compose for local (PostGIS + app + worker). Secrets via env, never committed.
- **Testing:** pytest; deterministic engine modules must have unit tests with fixtures.

---

## 4. Project structure

```
rtb-site-tool/
  README.md
  docker-compose.yml               # postgis + api + worker
  pyproject.toml
  .env.example
  app/
    core/                          # INVARIANT — no country specifics allowed here
      models.py                    # canonical entities + Provenance/Confidence wrappers
      pack.py                      # CountryPack protocol, CapabilityRegistry, ScoringProfile
      registry.py                  # pack discovery/loader by country code
      engine/
        power_strategy.py          # enumerate routes, apply firmness gate, pick cheapest firm package
        rtb.py                     # workstream roll-up, critical path, probability-weighted date/cost
        blockers.py                # classify constraints into tiers, sequence conditionals
        credit.py                  # as-is value, GDV, cost-to-RTB, LTV, loan-to-cost, profit-on-cost, recovery ratio
        scoring.py                 # weighted score + hard gates, mode-aware (green/brownfield)
      tools.py                     # thin callable wrappers exposed to skills (deterministic)
    packs/
      base.py                      # helpers shared by packs (NOT core logic)
      uk/
        __init__.py                # UKPack(CountryPack)
        land.py ownership.py grid.py queue.py generation.py fibre.py constraints.py
        overlays/aigz.py overlays/curtailment.py
        scoring.py                 # UK ScoringProfile: greenfield + brownfield profiles
        capability.py              # UK CapabilityRegistry
        ingest/                    # ETL jobs loading reference datasets into PostGIS
      pl/ __init__.py              # stub implementing the interface (see §8.2)
      us/ __init__.py              # stub
    query/
      nl.py                        # NL query -> structured spatial query
      resolve.py                   # ownership entity resolution (LLM)
      pack_output.py               # assemble the per-site credit pack
    api/ main.py routes.py
    db/ schema.sql migrations/
  skills/
    blocker-register/SKILL.md      # meta-skill (orchestrator)
    grid-analysis/SKILL.md
    planning-analysis/SKILL.md
    land-title-analysis/SKILL.md
    environmental-analysis/SKILL.md
  frontend/                        # Phase 6
  tests/
```

---

## 5. Canonical data model (`app/core/models.py`)

Every value that comes from data carries provenance. This is non-negotiable — it's what makes outputs defensible to a lender and what lets a missing layer degrade gracefully instead of silently becoming a zero.

```python
class Confidence(str, Enum):
    HIGH = "high"; MEDIUM = "medium"; LOW = "low"; ABSENT = "absent"

@dataclass
class Sourced(Generic[T]):
    value: T | None
    unit: str | None
    source: str                 # e.g. "HMLR INSPIRE 2026-06"
    as_of: date | None
    confidence: Confidence
```

Canonical entities (all geometries stored in PostGIS, normalised to a common working CRS per pack, tagged with source CRS):

| Entity | Key fields (all `Sourced` where data-derived) |
|---|---|
| `Parcel` | geometry, area, tenure, current_use, title_count, developable_area, mode(green/brown) |
| `Owner` | name, entity_type, resolved_group, contactability |
| `GridNode` | voltage, firm_headroom_mw, distance_to_parcel, operator |
| `ConnectionQueueEntry` | capacity_mw, status, offer_date, reform_status |
| `GenerationAsset` | capacity_mw, technology, status, offtake_availability, curtailment_signal, connection_point, subsidy_regime |
| `FibreAsset` | type(route/PoP/IXP), distance_to_parcel, diverse_path_count, carrier_count |
| `ConstraintOverlay` | kind(flood/ecology/planning/water/designation/access/contamination), severity, geometry |
| `Site` | the analysed result: parcel + power package + blocker register + credit metrics + score |

---

## 6. The country-pack contract (`app/core/pack.py`)

```python
class CountryPack(Protocol):
    meta: PackMeta                       # code, name, working_crs, currency

    def land(self, point) -> list[Parcel]: ...
    def ownership(self, parcel) -> list[Owner]: ...        # may return ABSENT confidence
    def grid(self, point) -> list[GridNode]: ...
    def queue(self, node) -> list[ConnectionQueueEntry]: ...
    def generation(self, point, radius) -> list[GenerationAsset]: ...  # PPA route
    def fibre(self, point) -> list[FibreAsset]: ...
    def constraints(self, point) -> list[ConstraintOverlay]: ...

    capability: CapabilityRegistry       # §6.1
    scoring: ScoringProfile              # §6.2
    overlays: list[Overlay]              # optional, e.g. UK AIGZ/curtailment
```

Each pack owns **all** normalisation: CRS reprojection, unit conversion, currency, geocoding, address/parcel-ID parsing, and language. The core only ever sees canonical entities.

### 6.1 CapabilityRegistry
Per layer: `available: bool`, `confidence: Confidence`, `cadence`, `licence`, `cost`, `notes`. The engine reads this before scoring so it knows when it's guessing, widens RTB confidence bands, and never treats an absent layer as zero.

### 6.2 ScoringProfile
All tunables live here, never in the engine:
- **mode profiles**: separate weight/gate sets for `greenfield` and `brownfield`, chosen per search.
- **gates**: hard vetoes with per-country thresholds (water stress, seismic, prohibitive designation, no firm-power route).
- **weights**: relative importance of power / land / fibre / constraints (power-dominant everywhere).
- **rtb_durations**: typical months per workstream (grid offer, planning determination, ecology w/ seasonality, land assembly, water consent).
- **power_routes**: which of grid / on-site gas / solar+BESS / SMR / PPA are viable + local economics.
- **financing**: currency + exit-value comp basis (e.g. £/MW powered-land comps).

---

## 7. Engine modules (`app/core/engine/`) — invariant

- **`power_strategy.py`** — enumerate available routes from the pack, apply the **firmness gate** (must deliver firm 24/7 at target load; intermittent routes must be paired with grid/BESS/gas), return the cheapest viable firm package and `secured_firm_mw`. A parcel with a nearby windfarm but no firming does **not** count MW as secured.
- **`rtb.py`** — roll workstreams into a probability-weighted time- and cost-to-RTB; identify the critical path (usually grid offer or planning). Carry/interest over the period is a first-class cost line.
- **`blockers.py`** — classify every `ConstraintOverlay` and unmet requirement into `hard` / `conditional` / `watch`; sequence conditionals against the critical path; expose the register. **Tiering logic is universal; the data is from the pack.**
- **`credit.py`** — as-is value, GDV (exit), cost-to-RTB build-up, LTV (as-is and GDV), loan-to-cost, profit-on-cost, **recovery ratio**. Delegate core credit-ratio conventions to the existing `credit-analysis` skill's method where possible; don't reinvent.
- **`scoring.py`** — mode-aware weighted score with hard-gate vetoes. Output is a ranking that favours **financeability** (certainty + clean blocker register + strong recovery ratio) over raw margin.

All five are pure functions over canonical entities + a `ScoringProfile`. Unit-test each with fixtures.

---

## 8. Country packs

### 8.1 UK pack (`app/packs/uk/`) — first concrete implementation

> **Build note:** external data portals change. For each source below, resolve the *current* download endpoint / API at build time (search + verify), then pin it in the pack config with the retrieval date. Do not hardcode a URL from this doc without verifying it resolves.

| Layer | Source(s) | Access pattern | Confidence | Licence / cost |
|---|---|---|---|---|
| Land geometry | HMLR INSPIRE polygons (Eng/Wales); Registers of Scotland INSPIRE (Scotland) | Bulk GML per local authority; batch ingest to PostGIS | High | OGL, free |
| Ownership | Find a Property (INSPIRE ID → title); CCOD (UK corporate) / OCOD (overseas) bulk datasets; per-title register fallback | Dataset ingest + on-demand lookup; **LLM entity resolution** clusters SPVs/holdcos into beneficial groups | Medium | CCOD ~£20k/yr; register ~£3/title |
| Grid capacity | DNO ECR + capacity heatmaps — **SSEN, SPEN (Scotland)**, NGED, UKPN, NPg, ENWL | Per-DNO open data portals (ENA Open Networks format); normalise 6 feeds → `GridNode` | Good (gen), patchy (demand headroom) | Open |
| Connection queue | NESO connection registers; TMO4+/Gate 2 reform status | Periodic download → `ConnectionQueueEntry` | Medium | Public |
| Generation / PPA | REPD (operational + pipeline wind/solar); embedded gen from ECR; accredited renewables register; NESO TEC register (transmission-scale) | Ingest; join to `GenerationAsset`; derive `subsidy_regime` (CfD/ROC/merchant) → offtake availability | Good | Public |
| Fibre | Ofcom Connected Nations coverage | Coverage proxy only — **no open route geometry** (Openreach PIA behind registration). Mark LOW confidence. | Low | OGL |
| Flood | Environment Agency (Eng), NRW (Wales), SEPA (Scotland) | Ingest flood zones → `ConstraintOverlay` | High | Free |
| Water | Abstraction licensing + regional water-stress data | Ingest → constraint/gate | Medium | Mixed |
| Planning | Local plans, designations (green belt/national landscape/SSSI/conservation), NSIP/DCO thresholds, CNI status, LPA approval track record | Mix of ingest + scrape; **LLM judgment** on consent risk | Medium | Patchy |

**UK overlays** (`overlays/`):
- **`aigz.py`** — flag parcels in/near AI Growth Zones (planning support, Connections Accelerator route, self-build HV allowed).
- **`curtailment.py`** — map SSEN/SPEN constraint-curtailed wind zones + constraint-payment hotspots. Feeds the PPA module: co-located load behind the same constraint = cheapest-power / most-motivated-counterparty signal. Also flag April-2027 constraint-power-discount eligibility (improves exit case).

**UK ScoringProfile** (`scoring.py`):
- **brownfield**: faster consent, existing connections, higher land cost; contamination/demolition drivers.
- **greenfield**: cheaper/larger parcels; slower planning; ecology-heavy; green-belt/agricultural gates.
- **power_routes**: grid=baseline (queue-gated); gas=bridge w/ carbon/consent drag; solar+BESS=firming; **PPA/private-wire=strong in Scotland**; SMR=future-only.
- **rtb_durations**: grid offer 12–24+ mo (usual critical path); planning 12–24 mo; **ecology surveys season-locked (Apr–Sep) — flag the silent year-long trap**; +time per additional owner in assembly.
- **financing**: GBP; exit anchored on £/MW powered-land comps; recovery ratio vs raw-land value.

### 8.2 Poland stub (`app/packs/pl/`) — proves the seam
Implement the interface only; mark most layers ABSENT/LOW. Notes for later: land = Księgi Wieczyste; grid = PSE (TSO) + regional DSO, **open grid data is thin so power confidence is LOW and flags manual verification**; config brownfield-lean around Wrocław/Poznań (Warsaw grid deficit pushes demand outward); currency EUR/PLN; thinner exit comps. The point of the stub is to prove the engine runs unchanged against a low-confidence pack.

### 8.3 US stub (`app/packs/us/`)
Interface only. Notes: county parcel data (fragmented); ISO/RTO interconnection queues (PJM/ERCOT/MISO) as the dominant gate; seismic/wildfire gates active, water a hard gate in the Southwest; USD.

---

## 9. Skills layer (`skills/`)

Skills wrap **judgment over messy inputs** and call the deterministic engine tools (`app/core/tools.py`). They do **not** re-implement math and do **not** hardcode jurisdiction facts — country specifics come from the pack (or a per-country knowledge reference the skill reads). Same skill must work when PL is added.

- **`grid-analysis`** — queue position, reinforcement need, voltage/firmness, on-site gen, private-wire/PPA route. The dominant workstream; build first.
- **`planning-analysis`** — designations, permitted use, LPA track record, NSIP/DCO thresholds; forms a consent-risk view.
- **`land-title-analysis`** — ownership resolution, assembly across owners, ransom strips, easements, wayleave corridors.
- **`environmental-analysis`** — flood, ecology-with-seasonality, contamination, water.
- **`blocker-register`** (meta-skill) — orchestrates the four, tiers findings into hard/conditional/watch, sequences conditionals on the critical path, and rolls into the credit pack, **delegating credit-ratio conventions to the existing `credit-analysis` skill**.

Each `SKILL.md` encodes procedure + output contract + the tool-call boundary, not facts.

---

## 10. Build plan (execute in order)

**Phase 0 — Scaffold.** Repo, docker-compose (PostGIS), pyproject, canonical `models.py` with `Sourced`, `pack.py` contract, `registry.py`, empty UK pack skeleton.
*Accept:* `docker-compose up` gives a working PostGIS; `registry.load("UK")` returns a pack; models + contract import cleanly; CI runs pytest.

**Phase 1 — Power first (highest value).** UK `grid.py` + `queue.py` ingest (start with SSEN/SPEN for Scotland); `power_strategy.py` with the firmness gate.
*Accept:* given a point in SSEN/SPEN territory, return nearby `GridNode`s with headroom + a firm-power package and `secured_firm_mw`, all provenance-tagged; firmness gate rejects intermittent-only routes; unit tests pass.

**Phase 2 — Land + ownership.** UK `land.py` (INSPIRE/RoS ingest) + `ownership.py` + LLM entity resolution in `query/resolve.py`.
*Accept:* a point resolves to parcel(s) with geometry/area/tenure; ownership resolves to a beneficial group with a confidence; multi-title parcels flagged.

**Phase 3 — Generation / PPA.** `generation.py` (REPD); wire PPA route into `power_strategy.py`.
*Accept:* a Scottish point returns nearby REPD generation with capacity/technology/status/distance, all provenance-tagged; subsidy regime present where REPD populates it and explicitly ABSENT — never "merchant" — where it does not; an operational onshore-wind asset within `max_private_wire_m` yields a `ppa_private_wire`+`bess_firming` package with distance-aware cost, selected when no cheaper firm grid route exists; out-of-range and offshore assets are surfaced as context but excluded from the package; `curtailment_signal`, `connection_point` and AIGZ flags remain ABSENT by design.

**Phase 3b — Scotland overlays + subsidy truth.** `overlays/curtailment.py`, `overlays/aigz.py`, and the Ofgem Renewables & CHP Register + LCCC CfD join (shares the queue layer's fuzzy-matching work). Deferred from Phase 3 because neither overlay has an authoritative published boundary dataset. **Must land before Phase 5** — the April-2027 constraint-power discount feeds the exit case in the credit pack.
*Accept:* a curtailed-wind asset within private-wire range surfaces with a real curtailment signal; AIGZ + discount flags populate; subsidy regime resolves for operational Scottish wind via the register join.

**Phase 4 — Constraints + blockers + skills.** `constraints.py` (flood/water/planning/ecology), `blockers.py`, and the five `SKILL.md`s.
*Accept:* constraints tier correctly into hard/conditional/watch; ecology seasonality produces a time-risk flag; meta-skill produces a sequenced blocker register for a test site.

**Phase 5 — Credit + per-site pack.** `credit.py`, `rtb.py`, `query/pack_output.py`.
*Accept:* a site produces as-is value, GDV, cost- and time-to-RTB, all credit ratios incl. recovery ratio, and an exportable credit pack matching the agreed layout (verdict, values, blocker register, metrics, exit case + LOI flag).

**Phase 6 — Query UI.** FastAPI routes + React/MapLibre map UI: query by location, ranked sites, click-through to the credit pack.
*Accept:* NL/location query returns ranked financeable sites on a map; per-site pack renders.

**Phase 7 — Prove the seam.** Wire the PL stub; run the same engine against it.
*Accept:* engine runs end-to-end on PL with LOW-confidence packs, degrades gracefully, and requires **zero** core code changes.

---

## 11. Cross-cutting requirements

- **Provenance discipline.** No engine output may present a data-derived number without source + as_of + confidence. LLM must never fabricate headroom/queue/valuation figures — those are deterministic lookups or explicitly `ABSENT`.
- **Graceful degradation.** Missing layer → score without it, widen the RTB confidence band, and say so; never a silent zero.
- **Determinism + tests.** Every engine module is pure and unit-tested with fixtures; the credit math especially must be reproducible.
- **Ranking objective.** Sort for financeability (certainty, clean blocker register, recovery ratio ≥ 1.0 where possible), not raw margin.
- **Secrets & licences.** API keys and the CCOD licence via env/secret store; document per-source licence terms; respect portal rate limits with backoff and local caching of reference datasets.
- **Data freshness.** Reference datasets ingested on a schedule (monthly for INSPIRE/ECR; per publisher for REPD/NESO/Connected Nations); store ingest timestamps and surface staleness.
- **LLM boundary.** LLM only for: NL→query, ownership entity resolution, planning/title judgment, and narrative memo. Everything numeric is code.

---

## 12. Out of scope / open decisions (do not invent — flag for the owner)

- Exact ownership entity-resolution aggressiveness (how far to cluster SPVs into beneficial groups).
- Whether exit value anchors on £/MW comps vs. recent powered-land transactions — build the interface to support both; leave the default configurable.
- Automated forward-purchase-LOI / operator-expansion-signal sourcing (Phase 8+).
- Commercial route-data / PIA licensing for real fibre geometry (currently proxy only).
- Frontend depth beyond the map query + credit-pack view.
```
