from datetime import date

import pytest
from shapely.geometry import Point
from sqlalchemy import text

from app.core import registry
from app.core.models import Confidence
from app.packs.uk.ingest.grid import GridNodeRecord
from app.packs.uk.ingest.load_grid import load_records


def rec(id_, easting, northing, headroom, conf=Confidence.MEDIUM, unit="MW"):
    return GridNodeRecord(
        id=id_, name=id_, operator="SSEN", easting=easting, northing=northing,
        voltage_kv=33.0, firm_headroom_mw=headroom, headroom_confidence=conf,
        headroom_unit=unit, source="test-src", as_of=date(2026, 7, 1),
    )


@pytest.fixture
def seeded(db_engine):
    with db_engine.begin() as conn:
        conn.execute(text("DELETE FROM grid_nodes"))
    load_records(db_engine, [
        rec("ssen:near", 385_000, 801_000, 40.0, unit="MVA"),
        rec("ssen:far", 386_000, 802_000, 10.0),
        rec("ssen:absent", 385_500, 801_500, None, Confidence.ABSENT),
        rec("ssen:out-of-range", 500_000, 200_000, 99.0),
    ])
    return db_engine


@pytest.mark.db
def test_load_is_idempotent(seeded):
    n = load_records(seeded, [rec("ssen:near", 385_000, 801_000, 45.0)])
    assert n == 1
    with seeded.connect() as conn:
        hr = conn.execute(
            text("SELECT firm_headroom_mw FROM grid_nodes WHERE id='ssen:near'")
        ).scalar()
    assert hr == 45.0


@pytest.mark.db
def test_uk_pack_grid_returns_provenance_tagged_nodes_by_distance(seeded):
    pack = registry.load("UK")
    nodes = pack.grid(Point(385_000, 801_000))
    ids = [n.id for n in nodes]
    assert ids[0] == "ssen:near"
    assert "ssen:out-of-range" not in ids  # beyond 20km radius
    near = nodes[0]
    assert near.firm_headroom_mw.value == 40.0
    assert near.firm_headroom_mw.source == "test-src"
    assert near.firm_headroom_mw.confidence is Confidence.MEDIUM
    # Loaded with unit="MVA" above -- the served unit must match, not be
    # hardcoded to "MW".
    assert near.firm_headroom_mw.unit == "MVA"
    assert near.distance_m.value == pytest.approx(0.0, abs=1.0)


@pytest.mark.db
def test_absent_headroom_survives_round_trip(seeded):
    pack = registry.load("UK")
    nodes = pack.grid(Point(385_500, 801_500))
    absent = next(n for n in nodes if n.id == "ssen:absent")
    assert absent.firm_headroom_mw.is_absent
