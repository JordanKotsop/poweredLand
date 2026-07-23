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
