"""DB test for land_ownership(): seeds one parcel + two mapped titles with
three proprietors, and exercises both the resolver-present and resolver=None
paths. Deliberately independent of app.query — FakeResolver/FakeResolvedGroup
below are tiny local stand-ins for EntityResolver/ResolvedGroup so this test
never imports the LLM layer, mirroring the boundary app/core/tools.py itself
must respect.
"""
from dataclasses import dataclass
from datetime import date

import pytest
from pyproj import Transformer
from sqlalchemy import text

from app.core.models import Confidence
from app.core.tools import land_ownership
from app.packs.uk.ingest import load_ownership, load_parcel_titles
from app.packs.uk.ingest.load_land import load_records as load_parcel_records
from tests.packs.test_uk_land_db import rec
from tests.packs.test_uk_ownership_db import orec

# A point in Scotland far from other db-test fixtures' parcels (avoids overlap).
_EASTING, _NORTHING = 301_000, 701_000
_LON, _LAT = Transformer.from_crs("EPSG:27700", "EPSG:4326", always_xy=True).transform(
    _EASTING, _NORTHING
)


@dataclass
class FakeResolvedGroup:
    group_name: str
    members: tuple
    confidence: Confidence
    rationale: str


class FakeResolver:
    def __init__(self, group: FakeResolvedGroup):
        self._group = group

    def resolve(self, names: list[str]) -> list[FakeResolvedGroup]:
        return [self._group]


@pytest.fixture
def seeded(db_engine):
    with db_engine.begin() as conn:
        conn.execute(text("DELETE FROM parcel_titles"))
        conn.execute(text("DELETE FROM ownership_records"))
    load_parcel_records(db_engine, [rec("TOOL-1", _EASTING, _NORTHING)])
    load_ownership.load_records(db_engine, [
        orec("ccod:T1:1", "T1", "ALPHA LTD"),
        orec("ccod:T1:2", "T1", "BETA LLP"),
        orec("ccod:T2:1", "T2", "GAMMA PLC"),
    ])
    load_parcel_titles.load_rows(
        db_engine,
        [
            {"inspire_id": "TOOL-1", "title_number": "T1"},
            {"inspire_id": "TOOL-1", "title_number": "T2"},
        ],
        "manual-mapping", date(2026, 7, 1),
    )
    return db_engine


@pytest.mark.db
def test_land_ownership_with_resolver_clusters_owners(seeded):
    group = FakeResolvedGroup(
        group_name="ALPHA/BETA GROUP", members=("ALPHA LTD", "BETA LLP"),
        confidence=Confidence.HIGH, rationale="shared distinctive token",
    )
    result = land_ownership("UK", lat=_LAT, lon=_LON, resolver=FakeResolver(group))

    assert result["country"] == "UK"
    assert result["multi_parcel_point"] is False
    assert len(result["parcels"]) == 1

    parcel = result["parcels"][0]
    assert parcel["id"] == "TOOL-1"
    assert parcel["title_count"]["value"] == 2
    assert parcel["mode"] == "greenfield"
    assert len(parcel["owners"]) == 3
    assert {o["name"]["value"] for o in parcel["owners"]} == {
        "ALPHA LTD", "BETA LLP", "GAMMA PLC",
    }
    assert len(parcel["resolved_groups"]) == 1
    resolved = parcel["resolved_groups"][0]
    assert resolved["confidence"] == "high"
    assert set(resolved["members"]) == {"ALPHA LTD", "BETA LLP"}
    assert resolved["group_name"] == "ALPHA/BETA GROUP"

    # Owner.resolved_group must be filled from the resolver's groups. Phase 2
    # Task 6 promised this at the tool layer and Task 8 never delivered it, so
    # resolved_group was ABSENT on every owner even when clustering succeeded.
    by_name = {o["name"]["value"]: o for o in parcel["owners"]}
    assert by_name["ALPHA LTD"]["resolved_group"]["value"] == "ALPHA/BETA GROUP"
    assert by_name["ALPHA LTD"]["resolved_group"]["confidence"] == "high"
    assert by_name["BETA LLP"]["resolved_group"]["value"] == "ALPHA/BETA GROUP"
    # GAMMA PLC is in no returned group, so it stays honestly ABSENT.
    assert by_name["GAMMA PLC"]["resolved_group"]["value"] is None
    assert by_name["GAMMA PLC"]["resolved_group"]["confidence"] == "absent"


@pytest.mark.db
def test_land_ownership_without_resolver_returns_empty_groups(seeded):
    result = land_ownership("UK", lat=_LAT, lon=_LON, resolver=None)

    parcel = result["parcels"][0]
    assert parcel["resolved_groups"] == []
    assert len(parcel["owners"]) == 3
