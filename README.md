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

