"""Spatial-query tests for the generation layer, seeded from the real REPD
fixture. The test point is the Perth point already used by the Phase 1-2 e2e
tests, so grid/land/generation fixtures all describe one place."""
import csv
from datetime import date
from pathlib import Path

import pytest
from shapely.geometry import Point
from sqlalchemy import text

from app.core.models import Confidence
from app.packs.uk.generation import nearby_generation
from app.packs.uk.ingest.load_generation import load_records
from app.packs.uk.ingest.repd import parse_repd_rows

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "uk" / "repd_sample.csv"
# 56.383217, -3.426759 in EPSG:27700 -- the RoS Perth parcel / SSEN Harbour Primary point.
POINT = Point(311_998, 722_129)


_SEED_EXTRA = text(
    """
    INSERT INTO generation_assets
        (id, site_name, operator, geom, technology, technology_raw,
         status, status_raw, capacity_mw, capacity_confidence,
         subsidy_regime, subsidy_confidence, source, as_of)
    VALUES
        -- I1: blank capacity near the Perth point, inside every db test's
        -- search radius -- unlike repd:6848 (Shetland), this exercises the
        -- query-layer ABSENT branch, not just the parse-layer one.
        ('test:blank-capacity', 'Test Blank Capacity Site', NULL,
         ST_SetSRID(ST_MakePoint(312998, 723129), 27700),
         'bess', 'Battery', 'operational', 'Operational',
         NULL, 'absent', NULL, 'absent', 'test-direct-insert', NULL),
        -- I1: unmapped technology near the Perth point, inside every db
        -- test's search radius -- unlike repd:15205 (Sussex).
        ('test:unknown-technology', 'Test Unknown Technology Site', NULL,
         ST_SetSRID(ST_MakePoint(310998, 721129), 27700),
         NULL, 'Unknown', 'operational', 'Operational',
         5.0, 'medium', NULL, 'absent', 'test-direct-insert', NULL),
        -- m1: unmapped status must round-trip as ABSENT, not a
        -- confident 'unknown_status' value.
        ('test:unmapped-status', 'Test Unmapped Status Site', NULL,
         ST_SetSRID(ST_MakePoint(313998, 721629), 27700),
         'bess', 'Battery', 'unknown_status', 'Some Future Status',
         5.0, 'medium', NULL, 'absent', 'test-direct-insert', NULL)
    """
)


@pytest.fixture
def seeded(db_engine):
    with db_engine.begin() as conn:
        conn.execute(text("DELETE FROM generation_assets"))
    with FIXTURE.open(encoding="cp1252", newline="") as f:
        result = parse_repd_rows(csv.DictReader(f), "REPD Q1 2026", date(2026, 5, 6))
    load_records(db_engine, result.records)
    with db_engine.begin() as conn:
        conn.execute(_SEED_EXTRA)
    return db_engine


@pytest.mark.db
def test_nearby_generation_is_distance_ordered_within_radius(seeded):
    assets = nearby_generation(seeded, POINT, radius_m=20_000.0, limit=10)
    ids = [a.id for a in assets]
    # Aviva (2.18km) and Perth Wastewater (2.55km) are nearest; Lochelbank
    # (8.67km), Errol (9.41km) and Binn (10.47km) follow.
    assert ids.index("repd:3581") < ids.index("repd:4817")
    assert [a.distance_m.value for a in assets] == sorted(
        a.distance_m.value for a in assets
    )
    # Beatrice (offshore, Moray Firth) and the English rows are far outside 20km.
    assert "repd:2521" not in ids
    assert "repd:1198" not in ids


@pytest.mark.db
def test_radius_bound_is_respected(seeded):
    ids = [a.id for a in nearby_generation(seeded, POINT, radius_m=9_000.0, limit=10)]
    assert "repd:3581" in ids       # 8.67km, inside
    assert "repd:4817" not in ids   # 10.47km, outside


@pytest.mark.db
def test_limit_is_respected(seeded):
    assert len(nearby_generation(seeded, POINT, radius_m=20_000.0, limit=2)) == 2


@pytest.mark.db
def test_provenance_and_distance_are_populated(seeded):
    asset = next(
        a for a in nearby_generation(seeded, POINT, radius_m=20_000.0, limit=10)
        if a.id == "repd:3581"
    )
    assert asset.technology.value == "onshore_wind"
    assert asset.technology.confidence is Confidence.HIGH
    assert asset.status.value == "operational"
    assert asset.capacity_mw.value == pytest.approx(9.6)
    assert asset.capacity_mw.unit == "MW"
    assert asset.capacity_mw.confidence is Confidence.MEDIUM
    # Per-row freshness from REPD's 'Record Last Updated', not the dataset vintage.
    # Lochelbank's row was last touched 2011-06-06 -- assert the real value; an
    # `x == date(...) or x` form would pass for any non-null date.
    assert asset.capacity_mw.as_of == date(2011, 6, 6)
    assert asset.distance_m.value == pytest.approx(8_670, rel=0.05)
    assert asset.distance_m.confidence is Confidence.HIGH


@pytest.mark.db
def test_blank_subsidy_round_trips_as_absent_never_merchant(seeded):
    assets = {a.id: a for a in nearby_generation(seeded, POINT, 20_000.0, 10)}
    lochelbank = assets["repd:3581"]
    assert lochelbank.subsidy_regime.is_absent
    assert lochelbank.subsidy_regime.value != "merchant"
    assert lochelbank.offtake_availability.is_absent


@pytest.mark.db
def test_populated_subsidy_yields_derived_offtake(seeded):
    binn = {a.id: a for a in nearby_generation(seeded, POINT, 20_000.0, 10)}["repd:4817"]
    assert binn.subsidy_regime.value == "roc"
    assert binn.subsidy_regime.confidence is Confidence.MEDIUM
    # RO assets sell on merchant terms plus transferable certificates, so some
    # offtake is available -- derived, hence LOW.
    assert binn.offtake_availability.value == "partial"
    assert binn.offtake_availability.confidence is Confidence.LOW


@pytest.mark.db
def test_deferred_fields_are_absent_with_explanatory_source(seeded):
    asset = nearby_generation(seeded, POINT, 20_000.0, 1)[0]
    assert asset.curtailment_signal.is_absent
    assert "3b" in asset.curtailment_signal.source
    assert asset.connection_point.is_absent


@pytest.mark.db
def test_load_is_idempotent(seeded):
    before = nearby_generation(seeded, POINT, 20_000.0, 10)
    with FIXTURE.open(encoding="cp1252", newline="") as f:
        result = parse_repd_rows(csv.DictReader(f), "REPD Q1 2026", date(2026, 5, 6))
    load_records(seeded, result.records)
    after = nearby_generation(seeded, POINT, 20_000.0, 10)
    assert [a.id for a in before] == [a.id for a in after]


@pytest.mark.db
def test_point_far_from_all_assets_returns_empty(seeded):
    assert nearby_generation(seeded, Point(100_000, 100_000), 20_000.0, 10) == []


@pytest.mark.db
def test_blank_capacity_round_trips_as_absent_not_zero(seeded):
    """I1: the query-layer ABSENT branch for capacity, seeded near enough to
    the Perth point to actually flow through a consumer's search radius --
    unlike repd:6848, which the parse-layer test already covers but which
    lives in Shetland, outside every db test's radius."""
    assets = {a.id: a for a in nearby_generation(seeded, POINT, 20_000.0, 10)}
    asset = assets["test:blank-capacity"]
    assert asset.capacity_mw.is_absent
    assert asset.capacity_mw.value is None


@pytest.mark.db
def test_unmapped_technology_round_trips_as_absent_not_a_guess(seeded):
    """I1: the query-layer ABSENT branch for technology -- unlike repd:15205
    (Sussex, outside every db test's radius)."""
    assets = {a.id: a for a in nearby_generation(seeded, POINT, 20_000.0, 10)}
    asset = assets["test:unknown-technology"]
    assert asset.technology.is_absent
    assert asset.technology.value is None


@pytest.mark.db
def test_unmapped_status_round_trips_as_absent_not_a_confident_value(seeded):
    """m1: an unmapped 'Development Status' must surface as ABSENT, not as a
    HIGH-confidence pass-through of the STATUS_UNMAPPED sentinel."""
    assets = {a.id: a for a in nearby_generation(seeded, POINT, 20_000.0, 10)}
    asset = assets["test:unmapped-status"]
    assert asset.status.is_absent
    assert asset.status.value is None
