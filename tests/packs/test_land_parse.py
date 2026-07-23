from datetime import date

import geopandas as gpd
import pytest
from shapely.geometry import GeometryCollection, MultiPolygon, Point, Polygon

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


def test_nan_id_is_skipped_not_stringified():
    import numpy as np
    gdf = synth_gdf([SQ, SQ], ids=[np.nan, "P1"])
    result = normalise_parcels(gdf, "pid", REGION_SCOTLAND, "test", None)
    assert result.skipped == 1
    assert [r.inspire_id for r in result.records] == ["P1"]


def test_numeric_zero_id_is_a_valid_id():
    gdf = synth_gdf([SQ], ids=[0])
    result = normalise_parcels(gdf, "pid", REGION_SCOTLAND, "test", None)
    assert result.skipped == 0
    assert result.records[0].inspire_id == "0"


def test_geometry_collection_salvages_polygons():
    gc = GeometryCollection([SQ, Point(0, 0)])
    result = normalise_parcels(synth_gdf([gc]), "pid", REGION_SCOTLAND, "test", None)
    assert result.skipped == 0
    assert len(result.records) == 1
    rec = result.records[0]
    assert isinstance(rec.geometry, MultiPolygon)
    assert rec.area_m2 == pytest.approx(SQ.area)


def test_unsalvageable_geometry_skipped_and_counted():
    gdf = synth_gdf([Point(0, 0), SQ], ids=["P0", "P1"])
    result = normalise_parcels(gdf, "pid", REGION_SCOTLAND, "test", None)
    assert result.skipped == 1
    assert [r.inspire_id for r in result.records] == ["P1"]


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
    return next(f for f in os.listdir("tests/fixtures/uk") if f.startswith("ros_parcels_sample") and f.endswith(".gml"))


def _hmlr_fixture_name():
    import os
    return next(f for f in os.listdir("tests/fixtures/uk") if f.startswith("hmlr_parcels_sample") and f.endswith(".gml"))
