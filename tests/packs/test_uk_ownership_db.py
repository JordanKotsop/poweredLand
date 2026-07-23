from datetime import date

import pytest
from sqlalchemy import text

from app.packs.uk.ingest.ccod import OwnershipRecord
from app.packs.uk.ingest import load_ownership, load_parcel_titles


def orec(id_, title, name, dataset="ccod"):
    return OwnershipRecord(
        id=id_, title_number=title, proprietor_name=name,
        proprietorship_category="Limited Company", company_reg_no="01234567",
        country_incorporated=None, dataset=dataset, source="test-src",
        as_of=date(2026, 7, 1),
    )


@pytest.fixture
def clean(db_engine):
    with db_engine.begin() as conn:
        conn.execute(text("DELETE FROM parcel_titles"))
        conn.execute(text("DELETE FROM ownership_records"))
    return db_engine


@pytest.mark.db
def test_load_records_inserts_and_upserts_idempotently(clean):
    n = load_ownership.load_records(clean, [
        orec("ccod:T1:1", "T1", "ALPHA LTD"),
        orec("ccod:T1:2", "T1", "BETA LLP"),
        orec("ccod:T2:1", "T2", "GAMMA PLC"),
    ])
    assert n == 3
    with clean.connect() as conn:
        count = conn.execute(text("SELECT count(*) FROM ownership_records")).scalar()
    assert count == 3

    n2 = load_ownership.load_records(clean, [
        orec("ccod:T1:1", "T1", "ALPHA LTD RENAMED"),
    ])
    assert n2 == 1
    with clean.connect() as conn:
        count = conn.execute(text("SELECT count(*) FROM ownership_records")).scalar()
        name = conn.execute(
            text("SELECT proprietor_name FROM ownership_records WHERE id = 'ccod:T1:1'")
        ).scalar()
    assert count == 3
    assert name == "ALPHA LTD RENAMED"


@pytest.mark.db
def test_load_parcel_titles_rows_land_and_are_idempotent(clean):
    rows = [
        {"inspire_id": "ROS-1", "title_number": "T1"},
        {"inspire_id": "ROS-1", "title_number": "T2"},
    ]
    n = load_parcel_titles.load_rows(clean, rows, "manual-mapping", date(2026, 7, 1))
    assert n == 2
    with clean.connect() as conn:
        count = conn.execute(text("SELECT count(*) FROM parcel_titles")).scalar()
    assert count == 2

    # duplicate insert is idempotent
    n2 = load_parcel_titles.load_rows(clean, rows, "manual-mapping", date(2026, 7, 1))
    assert n2 == 2
    with clean.connect() as conn:
        count = conn.execute(text("SELECT count(*) FROM parcel_titles")).scalar()
    assert count == 2
