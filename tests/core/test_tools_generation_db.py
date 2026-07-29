"""Phase 3 acceptance: power_options at the Perth point returns real REPD
generation with full provenance, and the engine prefers the cheaper grid route
while still surfacing the assets it excluded."""
import csv
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from pyproj import Transformer
from sqlalchemy import text

from app.core.models import Confidence
from app.core.tools import power_options
from app.packs.uk.ingest.grid import GridNodeRecord
from app.packs.uk.ingest.load_generation import load_records as load_generation_records
from app.packs.uk.ingest.load_grid import load_records as load_grid_records
from app.packs.uk.ingest.repd import parse_repd_rows
from app.packs.uk.scoring import uk_scoring_profile

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "uk" / "repd_sample.csv"
_EASTING, _NORTHING = 311_998, 722_129
_LON, _LAT = Transformer.from_crs("EPSG:27700", "EPSG:4326", always_xy=True).transform(
    _EASTING, _NORTHING
)


@pytest.fixture
def seeded(db_engine):
    with db_engine.begin() as conn:
        conn.execute(text("DELETE FROM generation_assets"))
        conn.execute(text("DELETE FROM grid_nodes"))
    with FIXTURE.open(encoding="cp1252", newline="") as f:
        result = parse_repd_rows(csv.DictReader(f), "REPD Q1 2026", date(2026, 5, 6))
    load_generation_records(db_engine, result.records)
    load_grid_records(db_engine, [
        GridNodeRecord(
            id="ssen:harbour-primary", name="Harbour Primary", operator="SSEN",
            easting=_EASTING, northing=_NORTHING, voltage_kv=33.0,
            firm_headroom_mw=40.0, headroom_confidence=Confidence.MEDIUM,
            headroom_unit="MVA", source="test-ssen", as_of=date(2026, 3, 1),
        ),
    ])
    return db_engine


@pytest.mark.db
def test_power_options_surfaces_real_generation_with_provenance(seeded):
    out = power_options("UK", lat=_LAT, lon=_LON, target_mw=8.0)

    assert out["generation_capability"]["available"] is True
    assert out["generation_capability"]["confidence"] == "medium"

    # A wiring regression (UKPack.generation reverting to []) must fail here,
    # not just downstream in the package-selection tests.
    assert len(out["generation"]) > 0
    by_id = {a["id"]: a for a in out["generation"]}
    assert {"repd:3581", "repd:4817", "repd:7347", "repd:7287", "repd:1930"} <= set(by_id)

    loch = by_id["repd:3581"]
    assert loch["technology"]["value"] == "onshore_wind"
    assert loch["status"]["value"] == "operational"
    assert loch["capacity_mw"]["value"] == pytest.approx(9.6)
    assert loch["capacity_mw"]["unit"] == "MW"
    assert loch["distance_m"]["value"] == pytest.approx(8_670, rel=0.05)
    # No subsidy field in REPD for this asset -> ABSENT, never "merchant".
    assert loch["subsidy_regime"]["value"] is None
    assert loch["subsidy_regime"]["confidence"] == "absent"
    assert loch["offtake_availability"]["confidence"] == "absent"
    # The curtailment overlay is deferred, so this is ABSENT by design.
    assert loch["curtailment_signal"]["confidence"] == "absent"
    # REPD carries no connection-point field at all -> ABSENT by design.
    assert loch["connection_point"]["confidence"] == "absent"
    # T6: source/as_of must survive to the output dict, not just internally.
    assert loch["capacity_mw"]["source"] == "REPD Q1 2026"
    assert loch["capacity_mw"]["as_of"] == "2011-06-06"


@pytest.mark.db
def test_out_of_wire_range_asset_is_surfaced_but_excludes_the_package(seeded):
    """Binn Eco Park (repd:4817, ~10.47km) must be the SOLE eligible candidate
    here -- otherwise the assertion that no package forms doesn't discriminate
    on the max_private_wire_m gate. repd:3581 (8.67km) and repd:1930 (9.4km)
    are both >= target_mw and within the wire gate, so they are removed; the
    two small solar rows (repd:7347, repd:7287) are already sub-target_mw and
    never compete. With grid nodes also removed, Binn is the only candidate
    the engine could possibly turn into a package -- and the wire gate must
    still reject it on distance alone."""
    with seeded.begin() as conn:
        conn.execute(text("DELETE FROM grid_nodes"))
        conn.execute(
            text("DELETE FROM generation_assets WHERE id IN ('repd:3581', 'repd:1930')")
        )
    out = power_options("UK", lat=_LAT, lon=_LON, target_mw=8.0)
    by_id = {a["id"]: a for a in out["generation"]}
    # Surfaced as context...
    binn = by_id["repd:4817"]
    assert binn["distance_m"]["value"] == pytest.approx(10_473, rel=0.05)
    assert binn["subsidy_regime"]["value"] == "roc"
    assert binn["offtake_availability"]["value"] == "partial"
    # ...but excluded from the package: no firm route survives the wire gate.
    assert out["package"] is None


@pytest.mark.db
def test_grid_route_is_preferred_over_the_more_expensive_ppa_package(seeded):
    """Grid: 8 * 500k = 4.0m. Lochelbank PPA: 8*350k + 8.67km*400k + 8*400k
    = 2.8m + 3.47m + 3.2m = 9.47m. The cheapest firm package must win."""
    out = power_options("UK", lat=_LAT, lon=_LON, target_mw=8.0)
    assert out["package"] is not None
    assert {r["kind"] for r in out["package"]["routes"]} == {"grid"}
    assert out["package"]["secured_firm_mw"]["value"] == 8.0
    assert out["package"]["est_total_cost"]["value"] == pytest.approx(4_000_000.0)


@pytest.mark.db
def test_ppa_package_is_selected_when_no_grid_route_exists(seeded):
    """Removing grid headroom leaves the private-wire route as the only firm
    option -- the acceptance criterion's "surfaces as a power route"."""
    with seeded.begin() as conn:
        conn.execute(text("DELETE FROM grid_nodes"))
    out = power_options("UK", lat=_LAT, lon=_LON, target_mw=8.0)
    kinds = {r["kind"] for r in out["package"]["routes"]}
    assert kinds == {"ppa_private_wire", "bess_firming"}
    ppa = next(r for r in out["package"]["routes"] if r["kind"] == "ppa_private_wire")
    assert "repd:3581" in ppa["notes"]
    assert "km run" in ppa["notes"]
    # I2: the PPA path's provenance must be pinned exactly like the grid path's
    # (test_grid_headroom_yields_firm_package asserts the equivalent MEDIUM +
    # "ecr" in source) -- a firmed-generation package must disclose that its
    # confidence was knocked down and its source augmented by the BESS
    # assumption, and its cost must never be presented as anything but LOW.
    assert out["package"]["secured_firm_mw"]["confidence"] == "low"
    assert "bess_firming" in out["package"]["secured_firm_mw"]["source"]
    assert out["package"]["est_total_cost"]["confidence"] == "low"
    # m4: exact expected value from the real PostGIS distance (8669.97509 m),
    # tight enough to catch a real cost_per_km_wire error but immune to
    # PostGIS float noise.
    assert out["package"]["est_total_cost"]["value"] == pytest.approx(
        9_467_990.03, rel=1e-6
    )


@pytest.mark.db
def test_generation_truncated_is_false_on_the_normal_fixture_path(seeded):
    """Only 5 REPD rows sit within the 20km radius, far below the profile's
    500-row cap, so the truncation signal must not fire."""
    out = power_options("UK", lat=_LAT, lon=_LON, target_mw=8.0)
    assert out["generation_truncated"] is False


@pytest.mark.db
def test_generation_truncated_flips_when_the_cap_is_reached(seeded, monkeypatch):
    """Drives the real power_options expression, not a re-derivation of it.
    Patching the profile factory (rather than lowering the shipped value) keeps
    the production cap at 500 while proving the flag reacts to the cap actually
    in force. A `>` instead of `>=`, a wrong key, or a hardcoded limit in
    tools.py would all fail here."""
    capped = replace(uk_scoring_profile(), search_limits={"generation": 2})
    monkeypatch.setattr("app.packs.uk.uk_scoring_profile", lambda: capped)

    out = power_options("UK", lat=_LAT, lon=_LON, target_mw=8.0)
    assert len(out["generation"]) == 2
    assert out["generation_truncated"] is True


@pytest.mark.db
def test_offshore_asset_in_radius_is_surfaced_but_never_forms_a_package_route(seeded):
    """I4: the rewritten acceptance criterion says out-of-range AND offshore
    assets are surfaced as context but excluded from the package. Out-of-range
    is exercised by test_out_of_wire_range_asset_is_surfaced_but_excludes_the_package;
    offshore was previously exercised only at unit level (the fixture's one
    offshore row, Beatrice, sits 190km away and is asserted absent from
    results entirely, never "surfaced-but-excluded"). This inserts an
    offshore_wind asset 5km from the Perth point -- inside both the 20km
    search radius and the 10km wire gate, and well above the 8MW target -- so
    only the technology-eligibility gate can be responsible for excluding it.
    Grid nodes are deleted so the exclusion can't be masked by grid winning on
    cost."""
    with seeded.begin() as conn:
        conn.execute(text("DELETE FROM grid_nodes"))
        conn.execute(
            text(
                """
                INSERT INTO generation_assets
                    (id, site_name, operator, geom, technology, technology_raw,
                     status, status_raw, capacity_mw, capacity_confidence,
                     subsidy_regime, subsidy_confidence, source, as_of)
                VALUES
                    ('test:offshore-near', 'Test Offshore Site', 'Test Operator',
                     ST_SetSRID(ST_MakePoint(:x, :y), 27700),
                     'offshore_wind', 'Wind Offshore', 'operational', 'Operational',
                     50.0, 'medium', NULL, 'absent', 'test-direct-insert', NULL)
                """
            ),
            {"x": _EASTING + 5_000, "y": _NORTHING},
        )
    out = power_options("UK", lat=_LAT, lon=_LON, target_mw=8.0)

    by_id = {a["id"]: a for a in out["generation"]}
    # Surfaced as context...
    assert "test:offshore-near" in by_id
    assert by_id["test:offshore-near"]["technology"]["value"] == "offshore_wind"
    # ...but never selected: the onshore Lochelbank route still forms the
    # package, and the offshore asset's id must appear in no route's notes.
    assert out["package"] is not None
    for route in out["package"]["routes"]:
        assert "test:offshore-near" not in route["notes"]
