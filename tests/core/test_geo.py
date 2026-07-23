from app.core.geo import lonlat_to_point


def test_lonlat_to_bng_lands_in_range():
    # Aberdeen-ish
    p = lonlat_to_point(-2.1, 57.15, "EPSG:27700")
    assert 350_000 < p.x < 450_000
    assert 780_000 < p.y < 850_000
