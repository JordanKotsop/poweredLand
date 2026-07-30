import csv
from datetime import date
from pathlib import Path

import geopandas
import pytest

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
        sources.REPD_GENERATION,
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
