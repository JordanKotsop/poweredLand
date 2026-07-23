from datetime import date

import pytest
from sqlalchemy import text

from app.core.models import Confidence
from app.core.tools import power_options
from app.packs.uk.ingest.grid import GridNodeRecord
from app.packs.uk.ingest.load_grid import load_records

# A point in SSEN territory (Aberdeenshire): lat 57.15, lon -2.1.
LAT, LON = 57.15, -2.1


@pytest.fixture
def seeded(db_engine):
    with db_engine.begin() as conn:
        conn.execute(text("DELETE FROM grid_nodes"))
    # ~BNG for the test point is (~392k, ~804k); place a node ~2km away.
    load_records(db_engine, [
        GridNodeRecord(
            id="ssen:aberdeen-test", name="Aberdeen Test GSP", operator="SSEN",
            easting=393_000, northing=805_000, voltage_kv=132.0,
            firm_headroom_mw=80.0, headroom_confidence=Confidence.MEDIUM,
            headroom_unit="MW",
            source="ssen-ecr-test", as_of=date(2026, 7, 1),
        ),
    ])
    return db_engine


@pytest.mark.db
def test_power_options_end_to_end(seeded):
    result = power_options("UK", lat=LAT, lon=LON, target_mw=50.0)
    assert result["country"] == "UK"
    assert result["grid_capability"]["available"] is True
    assert len(result["nodes"]) == 1
    n = result["nodes"][0]
    assert n["firm_headroom_mw"]["value"] == 80.0
    assert n["firm_headroom_mw"]["source"] == "ssen-ecr-test"
    assert n["firm_headroom_mw"]["confidence"] == "medium"
    pkg = result["package"]
    assert pkg is not None
    assert pkg["secured_firm_mw"]["value"] == 50.0
    assert pkg["secured_firm_mw"]["confidence"] == "medium"


@pytest.mark.db
def test_power_options_no_firm_route_returns_none_package(seeded):
    result = power_options("UK", lat=LAT, lon=LON, target_mw=500.0)
    assert result["package"] is None
    assert len(result["nodes"]) == 1  # nodes still reported so the gap is visible
