from dataclasses import replace
from shapely.geometry import Point

from app.core.engine.power_strategy import combine_confidence, select_package
from app.core.models import Confidence, GenerationAsset, GridNode, Sourced
from app.packs.uk.scoring import uk_scoring_profile

PROFILE = uk_scoring_profile()  # test fixture only — engine itself never imports packs
NO_FIRMING = replace(
    PROFILE,
    power_routes={**PROFILE.power_routes, "bess_firming": {"viable": False, "firm": True}},
)


def node(headroom, conf=Confidence.MEDIUM, id_="n1"):
    hr = (Sourced.absent("ecr") if headroom is None
          else Sourced(headroom, "ecr", conf, unit="MW"))
    return GridNode(
        id=id_, name=id_, operator="SSEN", geometry=Point(0, 0),
        voltage_kv=Sourced(33.0, "ecr", Confidence.HIGH, unit="kV"),
        firm_headroom_mw=hr,
        distance_m=Sourced(1000.0, "computed", Confidence.HIGH, unit="m"),
    )


def wind(mw, status="operational", id_="g1", distance_m=1_000.0, technology="wind"):
    def s(v):
        return Sourced(v, "repd", Confidence.MEDIUM)
    return GenerationAsset(
        id=id_, geometry=Point(0, 0),
        capacity_mw=Sourced(mw, "repd", Confidence.MEDIUM, unit="MW"),
        technology=s(technology), status=s(status),
        offtake_availability=Sourced.absent("repd"),
        curtailment_signal=Sourced.absent("overlay deferred to Phase 3b"),
        connection_point=Sourced.absent("repd"),
        subsidy_regime=Sourced.absent("repd"),
        distance_m=(
            Sourced.absent("computed:postgis") if distance_m is None
            else Sourced(distance_m, "computed:postgis", Confidence.HIGH, unit="m")
        ),
    )


def test_grid_headroom_yields_firm_package():
    pkg = select_package([node(80.0)], [], PROFILE, target_mw=50.0)
    assert pkg is not None
    assert pkg.secured_firm_mw.value == 50.0
    assert pkg.secured_firm_mw.confidence is Confidence.MEDIUM
    assert "ecr" in pkg.secured_firm_mw.source
    assert all(r.firm for r in pkg.routes)


def test_intermittent_only_is_rejected_when_no_firming_route():
    # Wind alone, with no viable firming route in the profile, never counts as firm.
    assert select_package([], [wind(200.0)], NO_FIRMING, target_mw=50.0) is None


def test_wind_plus_bess_is_firm_even_with_no_grid_nodes():
    # Firming comes from the profile's BESS route; it does not depend on grid nodes.
    pkg = select_package([], [wind(200.0)], PROFILE, target_mw=50.0)
    assert pkg is not None
    kinds = {r.kind for r in pkg.routes}
    assert kinds == {"ppa_private_wire", "bess_firming"}
    assert pkg.secured_firm_mw.value == 50.0


def test_wind_plus_bess_firming_counts_as_firm():
    pkg = select_package([node(None)], [wind(200.0)], PROFILE, target_mw=50.0)
    assert pkg is not None
    kinds = {r.kind for r in pkg.routes}
    assert kinds == {"ppa_private_wire", "bess_firming"}
    assert pkg.secured_firm_mw.value == 50.0


def test_absent_headroom_is_never_treated_as_capacity():
    assert select_package([node(None)], [], PROFILE, target_mw=50.0) is None


def test_insufficient_headroom_rejected():
    assert select_package([node(30.0)], [], PROFILE, target_mw=50.0) is None


def test_cheapest_firm_package_wins():
    # grid: 50 * 500k = 25m; wind+bess: 50 * (350k + 400k) = 37.5m -> grid wins
    pkg = select_package([node(80.0)], [wind(200.0)], PROFILE, target_mw=50.0)
    assert {r.kind for r in pkg.routes} == {"grid"}


def test_pipeline_generation_does_not_count():
    assert select_package([], [wind(200.0, status="pipeline")], PROFILE, 50.0) is None


def test_combine_confidence_takes_minimum():
    assert combine_confidence(Confidence.HIGH, Confidence.LOW) is Confidence.LOW
    assert combine_confidence(Confidence.MEDIUM) is Confidence.MEDIUM
