from dataclasses import replace

import pytest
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


def wind(mw, status="operational", id_="g1", distance_m=1_000.0, technology="onshore_wind"):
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
    # I2: the BESS assumption must knock confidence down to LOW and disclose
    # itself in the source string -- a firmed-generation package must never
    # silently report the wind farm's own (higher) capacity confidence.
    assert pkg.secured_firm_mw.confidence is Confidence.LOW
    assert "bess_firming" in pkg.secured_firm_mw.source
    # The route economics are an indicative, owner-uncalibrated default -- must
    # never be presented as HIGH confidence.
    assert pkg.est_total_cost.confidence is Confidence.LOW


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


FAR_M = 12_000.0  # beyond the profile's 10km max_private_wire_m


def test_asset_within_private_wire_range_is_admitted():
    pkg = select_package([], [wind(200.0, distance_m=2_000.0)], PROFILE, target_mw=50.0)
    assert pkg is not None
    assert {r.kind for r in pkg.routes} == {"ppa_private_wire", "bess_firming"}


def test_asset_beyond_private_wire_range_is_excluded():
    """The query radius (20km) is wider than the wire gate (10km) on purpose, so
    the engine must exclude assets it was handed but cannot economically reach."""
    assert select_package([], [wind(200.0, distance_m=FAR_M)], PROFILE, 50.0) is None


def test_absent_distance_fails_closed():
    """An unknown distance must not be admitted. Distance is always present from
    PostGIS, but a hand-built asset or a future pack could omit it, and silently
    treating that as in-range would surface an unreachable power route."""
    assert select_package([], [wind(200.0, distance_m=None)], PROFILE, 50.0) is None


def test_offshore_wind_is_excluded_despite_being_intermittent_and_in_range():
    """Offshore wind lands at an onshore substation, so it cannot host a private
    wire to a load -- and its REPD coordinates sit offshore, close enough to
    coastal land that a pure distance test would admit it."""
    asset = wind(200.0, distance_m=2_000.0, technology="offshore_wind")
    assert select_package([], [asset], PROFILE, 50.0) is None


def test_ineligible_technology_is_excluded():
    """Must isolate the profile's eligibility gate. Bare "wind" is in core's
    INTERMITTENT_TECHNOLOGIES (kept for back-compat) but NOT in the profile's
    eligible_technologies, so eligibility is the only thing that can reject it.
    A technology like biomass_waste would be rejected by the intermittency check
    too, leaving the test unable to fail if the eligibility gate were deleted."""
    asset = wind(200.0, distance_m=2_000.0, technology="wind")
    assert select_package([], [asset], PROFILE, 50.0) is None


def test_wire_length_is_priced_into_the_package():
    """50MW: gen 50*350k = 17.5m, bess 50*400k = 20m, wire 2km*400k = 0.8m."""
    pkg = select_package([], [wind(200.0, distance_m=2_000.0)], PROFILE, 50.0)
    assert pkg.est_total_cost.value == pytest.approx(38_300_000.0)


def test_nearer_asset_wins_on_wire_cost_alone():
    """`far` is passed FIRST on purpose. select_package picks with min(), which
    tie-breaks by insertion order, so listing `near` first would let this test
    pass even with the wire-cost term deleted -- it must be the cost, not the
    ordering, that selects the nearer asset."""
    far = wind(200.0, distance_m=9_000.0, id_="far")
    near = wind(200.0, distance_m=1_000.0, id_="near")
    pkg = select_package([], [far, near], PROFILE, 50.0)
    ppa = next(r for r in pkg.routes if r.kind == "ppa_private_wire")
    assert "near" in ppa.notes


def test_route_notes_explain_the_distance():
    pkg = select_package([], [wind(200.0, distance_m=2_500.0)], PROFILE, 50.0)
    ppa = next(r for r in pkg.routes if r.kind == "ppa_private_wire")
    assert "2.5" in ppa.notes and "km" in ppa.notes
