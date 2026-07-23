import csv
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from app.packs.uk.ingest.ccod import (
    CCOD_COLUMNS,
    CcodColumnMap,
    parse_ccod_rows,
)
from app.packs.uk.ingest.load_ownership import resolve_dataset

SYNTH_MAP = CcodColumnMap(
    title_number="title",
    proprietor_name_cols=("prop1", "prop2"),
    category_cols=("cat1", "cat2"),
    reg_no_cols=("reg1", "reg2"),
    country_cols=("c1", "c2"),
)

_FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "uk" / "ccod_sample.csv"


def test_two_proprietors_yield_two_slot_suffixed_records():
    row = {
        "title": "T1",
        "prop1": "ALPHA LTD", "cat1": "Limited Company", "reg1": "01111111", "c1": "",
        "prop2": "BETA LLP", "cat2": "Limited Liability Partnership", "reg2": "OC222222", "c2": "",
    }
    result = parse_ccod_rows([row], SYNTH_MAP, "ccod", "test-src", date(2026, 7, 1))
    assert result.skipped == 0
    assert [r.id for r in result.records] == ["ccod:T1:1", "ccod:T1:2"]
    r1, r2 = result.records
    assert r1.proprietor_name == "ALPHA LTD"
    assert r1.proprietorship_category == "Limited Company"
    assert r1.company_reg_no == "01111111"
    assert r2.proprietor_name == "BETA LLP"
    assert r2.proprietorship_category == "Limited Liability Partnership"
    assert r2.company_reg_no == "OC222222"


def test_blank_title_skipped_and_counted():
    row = {
        "title": "",
        "prop1": "ALPHA LTD", "cat1": "Limited Company", "reg1": "01111111", "c1": "",
        "prop2": "", "cat2": "", "reg2": "", "c2": "",
    }
    result = parse_ccod_rows([row], SYNTH_MAP, "ccod", "test-src", date(2026, 7, 1))
    assert result.skipped == 1
    assert result.records == []


def test_blank_optional_fields_become_none():
    row = {
        "title": "T1",
        "prop1": "ALPHA LTD", "cat1": "", "reg1": "", "c1": "",
        "prop2": "", "cat2": "", "reg2": "", "c2": "",
    }
    result = parse_ccod_rows([row], SYNTH_MAP, "ccod", "test-src", date(2026, 7, 1))
    assert len(result.records) == 1
    r = result.records[0]
    assert r.company_reg_no is None
    assert r.proprietorship_category is None
    assert r.country_incorporated is None


def test_blank_proprietor_slots_emit_no_record():
    row = {
        "title": "T1",
        "prop1": "", "cat1": "", "reg1": "", "c1": "",
        "prop2": "BETA LLP", "cat2": "Limited Liability Partnership", "reg2": "OC222222", "c2": "",
    }
    result = parse_ccod_rows([row], SYNTH_MAP, "ccod", "test-src", date(2026, 7, 1))
    assert len(result.records) == 1
    assert result.records[0].id == "ccod:T1:2"


def test_ccod_fixture_parses_with_pinned_columns():
    with _FIXTURE.open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    result = parse_ccod_rows(rows, CCOD_COLUMNS, "ccod", "test-src", date(2026, 7, 1))
    assert len(result.records) >= 3
    by_title = Counter(r.title_number for r in result.records)
    assert any(count >= 2 for count in by_title.values())


def test_ocod_cli_path_fails_loudly():
    with pytest.raises(NotImplementedError):
        resolve_dataset("ocod")
