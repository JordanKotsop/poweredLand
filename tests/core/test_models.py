from datetime import date

from app.core.models import Confidence, GridNode, Sourced


def test_sourced_absent_helper():
    s = Sourced.absent("HMLR INSPIRE")
    assert s.value is None
    assert s.confidence is Confidence.ABSENT
    assert s.is_absent


def test_sourced_carries_provenance():
    s = Sourced(
        value=12.5,
        source="SSEN ECR 2026-06",
        confidence=Confidence.MEDIUM,
        unit="MW",
        as_of=date(2026, 6, 1),
    )
    assert s.value == 12.5
    assert s.unit == "MW"
    assert not s.is_absent


def test_sourced_none_value_is_absent():
    s = Sourced(value=None, source="SSEN ECR", confidence=Confidence.MEDIUM)
    assert s.is_absent


def test_grid_node_holds_sourced_fields():
    from shapely.geometry import Point

    node = GridNode(
        id="ssen:test-1",
        name="Test GSP",
        operator="SSEN",
        geometry=Point(385000, 801000),
        voltage_kv=Sourced(33.0, "SSEN ECR", Confidence.HIGH, unit="kV"),
        firm_headroom_mw=Sourced.absent("SSEN ECR"),
        distance_m=Sourced(1200.0, "computed", Confidence.HIGH, unit="m"),
    )
    assert node.firm_headroom_mw.is_absent
