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

## Usage

```bash
docker-compose up -d db && alembic upgrade head
python -m app.packs.uk.ingest.load_grid ssen tests/fixtures/uk/ssen_grid_sample.csv
python -m app.packs.uk.ingest.load_grid spen tests/fixtures/uk/spen_grid_sample.csv
python -m app.packs.uk.ingest.load_queue tests/fixtures/uk/neso_queue_sample.csv
python -c "from app.core.tools import power_options; import json; \
  print(json.dumps(power_options('UK', lat=56.382495, lon=-3.427552, target_mw=8.0), indent=2))"
```

The coordinates above (`lat=56.382495, lon=-3.427552`) are SSEN's real "Harbour
Primary" substation (`ssen:s-abne-08`, AssetID `S - ABNE - 08`) from
`tests/fixtures/uk/ssen_grid_sample.csv`, read straight out of the fixture's own
lat/lon columns. Against the live fixture data this returns 5 nearby `GridNode`s
(nearest = Harbour Primary itself, 11.17 MW firm demand headroom, MEDIUM
confidence) and a `package` with `secured_firm_mw.value == 8.0` at MEDIUM
confidence, routed via `grid` at Harbour Primary — every value carries
`source`/`as_of`/`confidence` provenance.

Ingest full datasets by downloading the pinned URLs in `app/packs/uk/sources.py`
and pointing the same load commands at them.

```bash
python -m app.packs.uk.ingest.load_land ros tests/fixtures/uk/ros_parcels_sample.gml
python -c "from app.core.tools import land_ownership; import json; \
  print(json.dumps(land_ownership('UK', lat=56.38321707094913, lon=-3.426758707128096), indent=2))"
```

The coordinates above are the real centroid of parcel `gb.ros.lr.SCT0004356613`
from `tests/fixtures/uk/ros_parcels_sample.gml` (Registers of Scotland, Perth
registration county), taken straight from `ST_Centroid(geom)` in the loaded
fixture and converted BNG (EPSG:27700) &rarr; WGS84 (EPSG:4326) with pyproj.
Against the live fixture this returns one parcel (`area_m2` 149.95 m&sup2; at
HIGH confidence, `title_count` 1 at LOW confidence per dataset semantics,
`tenure` absent — Scotland's cadastral polygons carry no tenure claim) with
`owners: []` and `resolved_groups: []`: no licensed parcel&rarr;title mapping
exists for this fixture parcel, so ownership degrades gracefully to empty
rather than raising. `land_ownership` accepts an optional `resolver` (an
injected `EntityResolver`-shaped object, see `app.query.resolve`) that
clusters proprietor names into beneficial-ownership groups per parcel when
titles *are* mapped; `tests/core/test_tools_land_db.py` exercises that mapped
path end-to-end with a fake resolver.

