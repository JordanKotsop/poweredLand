"""Phase 3 acceptance: power_options at the Perth point returns real REPD
generation with full provenance, and the engine prefers the cheaper grid route
while still surfacing the assets it excluded."""
import csv
from datetime import date
from pathlib import Path

import pytest
from pyproj import Transformer
from shapely.geometry import Point as ShapelyPoint
from sqlalchemy import text

from app.core.models import Confidence
from app.core.tools import power_options
from app.packs.uk import get_pack
from app.packs.uk.generation import nearby_generation
from app.packs.uk.ingest.grid import GridNodeRecord
from app.packs.uk.ingest.load_generation import load_records as load_generation_records
from app.packs.uk.ingest.load_grid import load_records as load_grid_records
from app.packs.uk.ingest.repd import parse_repd_rows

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
    # 8*350k + 8.67km*400k + 8*400k
    assert out["package"]["est_total_cost"]["value"] == pytest.approx(9_468_000.0, rel=0.01)


@pytest.mark.db
def test_generation_truncated_is_false_on_the_normal_fixture_path(seeded):
    """Only 5 REPD rows sit within the 20km radius, far below the profile's
    500-row cap, so the truncation signal must not fire."""
    out = power_options("UK", lat=_LAT, lon=_LON, target_mw=8.0)
    assert out["generation_truncated"] is False


@pytest.mark.db
def test_generation_truncated_flips_when_the_cap_is_reached(seeded):
    """Do not lower the profile's 500 cap to force this -- instead call the
    query function directly with an explicit small limit (mirroring what
    UKPack.generation does when a caller passes one) and check the count hits
    it, then check the truncation boolean the way power_options computes it
    (`len(generation) >= cap`) against that same small limit."""
    small_limit = 2
    query_point = ShapelyPoint(_EASTING, _NORTHING)
    truncated_result = nearby_generation(
        seeded, query_point, radius_m=20_000.0, limit=small_limit
    )
    assert len(truncated_result) == small_limit
    # This is exactly the boolean power_options evaluates against the profile
    # cap -- proven here against an explicit cap instead of the real 500.
    assert len(truncated_result) >= small_limit

    # And confirm the pack-level entry point honours an explicit limit too,
    # rather than only the query function underneath it.
    pack = get_pack()
    pack_result = pack.generation(query_point, radius_m=20_000.0, limit=small_limit)
    assert len(pack_result) == small_limit
