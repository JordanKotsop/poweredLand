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
