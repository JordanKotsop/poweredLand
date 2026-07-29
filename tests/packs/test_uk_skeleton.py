from shapely.geometry import Point

from app.core import registry
from app.core.models import Mode
from app.core.pack import LAYERS


def test_registry_loads_uk_pack_case_insensitively():
    for code in ("UK", "uk"):
        pack = registry.load(code)
        assert pack.meta.code == "UK"
        assert pack.meta.working_crs == "EPSG:27700"
        assert pack.meta.currency == "GBP"


def test_uk_capability_covers_all_layers():
    pack = registry.load("UK")
    for layer in LAYERS:
        assert layer in pack.capability.layers, f"missing capability entry: {layer}"


def test_uk_skeleton_layers_return_empty_not_error():
    pack = registry.load("UK")
    p = Point(385000, 801000)  # arbitrary BNG point
    # land / grid / generation are no longer skeleton layers (Tasks 4, 9 and
    # Phase 3 Task 4 respectively) -- they query a real DB and are covered by
    # tests/packs/test_uk_land_db.py, test_uk_grid_db.py and
    # test_uk_generation_db.py (all @pytest.mark.db).
    assert pack.fibre(p) == []
    assert pack.constraints(p) == []


def test_uk_scoring_has_both_modes_and_power_dominant_weights():
    pack = registry.load("UK")
    for mode in (Mode.GREENFIELD, Mode.BROWNFIELD):
        weights = pack.scoring.modes[mode].weights
        assert weights["power"] == max(weights.values())
    assert pack.scoring.financing["currency"] == "GBP"
    assert "grid_offer" in pack.scoring.rtb_durations_months
