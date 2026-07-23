import csv
from pathlib import Path

from app.packs.uk import sources
from app.packs.uk.ingest.queue import (
    NESO_COLUMNS,
    QueueColumnMap,
    normalise_site_name,
    parse_queue_rows,
)

FIXTURES = Path("tests/fixtures/uk")

SYNTH_MAP = QueueColumnMap(
    id="ref", project_name="project", connection_site="site",
    capacity_mw="mw", status="status", offer_date="offer",
)


def synth_row(**overrides):
    row = {"ref": "Q1", "project": "Big Wind", "site": "Testtown 275kV Substation",
           "mw": "120", "status": "Scoping", "offer": "2025-11-01"}
    row.update(overrides)
    return row


def test_normalise_strips_voltage_and_substation_suffixes():
    assert normalise_site_name("Testtown 275kV Substation") == "TESTTOWN"
    assert normalise_site_name("testtown gsp") == "TESTTOWN"


def test_parses_valid_row():
    result = parse_queue_rows([synth_row()], SYNTH_MAP, "test", None)
    rec = result.records[0]
    assert rec.capacity_mw == 120.0
    assert rec.connection_site == "Testtown 275kV Substation"


def test_row_without_site_or_project_is_skipped():
    result = parse_queue_rows([synth_row(site="", project="")], SYNTH_MAP, "test", None)
    assert result.skipped == 1 and result.records == []


def test_neso_fixture_parses_with_pinned_columns():
    # NOTE: directed correction to the brief — the NESO fixture starts with a
    # UTF-8 BOM (sources.NESO_QUEUE.notes), so it must be opened with
    # encoding='utf-8-sig', not plain 'utf-8', or the first column key becomes
    # '﻿Project Name' and every NESO_COLUMNS lookup on it silently fails.
    with (FIXTURES / "neso_queue_sample.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    result = parse_queue_rows(rows, NESO_COLUMNS, sources.NESO_QUEUE.dataset,
                              sources.NESO_QUEUE.retrieved)
    assert len(result.records) >= 1
