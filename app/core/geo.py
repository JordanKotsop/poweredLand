"""CRS helpers. INVARIANT: generic — the target CRS always comes from PackMeta."""
from __future__ import annotations

from functools import lru_cache

from pyproj import Transformer
from shapely.geometry import Point


@lru_cache(maxsize=8)
def _transformer(crs: str) -> Transformer:
    return Transformer.from_crs("EPSG:4326", crs, always_xy=True)


def lonlat_to_point(lon: float, lat: float, crs: str) -> Point:
    x, y = _transformer(crs).transform(lon, lat)
    return Point(x, y)
