import csv
from pathlib import Path

import geopandas

from app.packs.uk import sources

FIXTURES = Path("tests/fixtures/uk")


def test_all_sources_pinned_with_provenance():
    for ref in (
        sources.SSEN_GRID,
        sources.SPEN_GRID,
        sources.NESO_QUEUE,
        sources.ROS_LAND,
        sources.HMLR_LAND,
        sources.CCOD_OWNERSHIP,
        sources.OCOD_OWNERSHIP,
    ):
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


def test_parcel_fixtures_parse_with_geopandas():
    for name in ("ros_parcels_sample.gml", "hmlr_parcels_sample.gml"):
        path = FIXTURES / name
        assert path.exists(), f"missing fixture {name}"
        gdf = geopandas.read_file(path)
        assert len(gdf) >= 3, f"fixture {name} too small"
        assert gdf.geometry.is_valid.sum() >= 3, f"fixture {name} lacks valid geometries"


def test_ccod_fixture_parses_as_csv():
    path = FIXTURES / "ccod_sample.csv"
    assert path.exists(), "missing fixture ccod_sample.csv"
    with path.open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) >= 3, "ccod_sample.csv too small"
