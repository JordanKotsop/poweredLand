from datetime import date

import pytest
from shapely.geometry import MultiPolygon, Point, Polygon
from sqlalchemy import text

from app.core import registry
from app.core.models import Confidence
from app.packs.uk.ingest.land import REGION_ENGLAND_WALES, REGION_SCOTLAND, ParcelRecord
from app.packs.uk.ingest.load_land import load_records


def square(cx, cy, half=50.0):
    return MultiPolygon([Polygon([
        (cx - half, cy - half), (cx - half, cy + half),
        (cx + half, cy + half), (cx + half, cy - half),
    ])])


def rec(id_, cx, cy, region=REGION_SCOTLAND):
    g = square(cx, cy)
    return ParcelRecord(inspire_id=id_, region=region, geometry=g,
                        area_m2=g.area, source="test-src", as_of=date(2026, 7, 1))


@pytest.fixture
def seeded(db_engine):
    with db_engine.begin() as conn:
        conn.execute(text("DELETE FROM parcel_titles"))
        conn.execute(text("DELETE FROM parcels"))
    load_records(db_engine, [
        rec("ROS-1", 300_000, 700_000),
        rec("ROS-2", 300_060, 700_060),  # overlaps ROS-1's corner region? no — adjacent; point test uses centres
        rec("HMLR-1", 400_000, 300_000, region=REGION_ENGLAND_WALES),
    ])
    return db_engine


@pytest.mark.db
def test_point_resolves_to_containing_parcel_with_provenance(seeded):
    pack = registry.load("UK")
    parcels = pack.land(Point(300_000, 700_000))
    assert [p.id for p in parcels] == ["ROS-1"]
    p = parcels[0]
    assert p.area_m2.value == pytest.approx(10_000.0)
    assert p.area_m2.confidence is Confidence.HIGH
    assert p.tenure.is_absent  # Scotland: no tenure claim from INSPIRE polygons
    assert p.title_count.value == 1 and p.title_count.confidence is Confidence.LOW


@pytest.mark.db
def test_ew_parcel_carries_freehold_dataset_semantics(seeded):
    pack = registry.load("UK")
    p = pack.land(Point(400_000, 300_000))[0]
    assert p.tenure.value == "freehold"
    assert p.tenure.confidence is Confidence.MEDIUM


@pytest.mark.db
def test_mapped_titles_raise_title_count(seeded):
    with seeded.begin() as conn:
        conn.execute(text(
            "INSERT INTO parcel_titles (inspire_id, title_number, source) "
            "VALUES ('ROS-1','T1','test'), ('ROS-1','T2','test')"
        ))
    pack = registry.load("UK")
    p = pack.land(Point(300_000, 700_000))[0]
    assert p.title_count.value == 2
    assert p.title_count.confidence is Confidence.MEDIUM


@pytest.mark.db
def test_point_outside_all_parcels_returns_empty(seeded):
    pack = registry.load("UK")
    assert pack.land(Point(100_000, 100_000)) == []


@pytest.mark.db
def test_load_is_idempotent(seeded):
    n = load_records(seeded, [rec("ROS-1", 300_000, 700_000)])
    assert n == 1
    with seeded.connect() as conn:
        count = conn.execute(text("SELECT count(*) FROM parcels")).scalar()
    assert count == 3
