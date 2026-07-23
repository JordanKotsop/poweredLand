from datetime import date

import pytest
from shapely.geometry import Point
from sqlalchemy import text

from app.core import registry
from app.core.models import GridNode, Sourced
from app.packs.uk.ingest.load_queue import load_records
from app.packs.uk.ingest.queue import QueueRecord


def qrec(id_, site, mw=100.0):
    return QueueRecord(
        id=id_, project_name=f"proj-{id_}", connection_site=site, capacity_mw=mw,
        status="Scoping", offer_date=date(2025, 11, 1), reform_status="Gate 2",
        source="test-src", as_of=date(2026, 7, 1),
    )


def node(name):
    absent = Sourced.absent("test")
    return GridNode(
        id="ssen:x", name=name, operator="SSEN", geometry=Point(0, 0),
        voltage_kv=absent, firm_headroom_mw=absent, distance_m=absent,
    )


@pytest.mark.db
def test_queue_matches_node_by_normalised_site_name(db_engine):
    with db_engine.begin() as conn:
        conn.execute(text("DELETE FROM connection_queue"))
    load_records(db_engine, [
        qrec("neso:a", "Testtown 275kV Substation"),
        qrec("neso:b", "Otherplace GSP"),
        qrec("neso:c", ""),  # project name present, no site assigned yet
    ])
    pack = registry.load("UK")
    entries = pack.queue(node("TESTTOWN"))
    assert [e.id for e in entries] == ["neso:a"]
    e = entries[0]
    assert e.capacity_mw.value == 100.0
    assert e.capacity_mw.source == "test-src"
    assert e.reform_status.value == "Gate 2"
