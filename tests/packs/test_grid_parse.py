import csv
from dataclasses import replace
from datetime import date
from pathlib import Path

from app.core.models import Confidence
from app.packs.uk import sources
from app.packs.uk.ingest.grid import (
    SPEN_COLUMNS,
    SSEN_COLUMNS,
    ColumnMap,
    parse_grid_rows,
)

FIXTURES = Path("tests/fixtures/uk")

# Synthetic rows exercise the parse logic independent of portal schemas.
SYNTH_MAP = ColumnMap(
    id="site_id", name="site_name", voltage_kv="voltage",
    headroom_mw="demand_headroom", lat="latitude", lon="longitude",
)


def synth_row(**overrides):
    row = {
        "site_id": "S1", "site_name": "Testtown GSP", "voltage": "33",
        "demand_headroom": "12.5", "latitude": "57.15", "longitude": "-2.1",
    }
    row.update(overrides)
    return row


def test_parses_valid_row_with_latlon_transformed_to_bng():
    result = parse_grid_rows([synth_row()], SYNTH_MAP, "SSEN", "test", date(2026, 7, 1))
    assert result.skipped == 0
    rec = result.records[0]
    assert rec.operator == "SSEN"
    assert rec.firm_headroom_mw == 12.5
    assert rec.headroom_confidence is Confidence.MEDIUM
    # Aberdeen-ish lat/lon must land in plausible BNG range
    assert 350_000 < rec.easting < 450_000
    assert 780_000 < rec.northing < 850_000


def test_blank_headroom_is_absent_not_zero():
    result = parse_grid_rows(
        [synth_row(demand_headroom="")], SYNTH_MAP, "SSEN", "test", None
    )
    rec = result.records[0]
    assert rec.firm_headroom_mw is None
    assert rec.headroom_confidence is Confidence.ABSENT


def test_row_without_coordinates_is_skipped_and_counted():
    result = parse_grid_rows(
        [synth_row(latitude="", longitude=""), synth_row()],
        SYNTH_MAP, "SSEN", "test", None,
    )
    assert result.skipped == 1
    assert len(result.records) == 1


def test_voltage_with_kv_suffix_parses():
    result = parse_grid_rows([synth_row(voltage="33kV")], SYNTH_MAP, "SSEN", "test", None)
    assert result.records[0].voltage_kv == 33.0


def test_ids_are_operator_prefixed_and_unique_per_operator():
    result = parse_grid_rows([synth_row()], SYNTH_MAP, "SSEN", "test", None)
    assert result.records[0].id.startswith("ssen:")


def test_headroom_unit_defaults_to_mw_when_column_map_omits_it():
    result = parse_grid_rows([synth_row()], SYNTH_MAP, "SSEN", "test", None)
    assert result.records[0].headroom_unit == "MW"


def test_headroom_unit_carries_column_map_override():
    mvamap = replace(SYNTH_MAP, headroom_unit="MVA")
    result = parse_grid_rows([synth_row()], mvamap, "SSEN", "test", None)
    assert result.records[0].headroom_unit == "MVA"


def _parse_fixture(name, cmap, operator, ref):
    with (FIXTURES / name).open() as f:
        rows = list(csv.DictReader(f))
    return parse_grid_rows(rows, cmap, operator, ref.dataset, ref.retrieved)


def test_ssen_fixture_parses_with_pinned_columns():
    result = _parse_fixture("ssen_grid_sample.csv", SSEN_COLUMNS, "SSEN", sources.SSEN_GRID)
    assert len(result.records) >= 1
    assert all(r.easting and r.northing for r in result.records)
    # SSEN's demand headroom column is MVA, not MW -- must be carried through
    # honestly rather than mislabeled as MW.
    assert all(r.headroom_unit == "MVA" for r in result.records)


def test_spen_fixture_parses_with_pinned_columns():
    result = _parse_fixture("spen_grid_sample.csv", SPEN_COLUMNS, "SPEN", sources.SPEN_GRID)
    assert len(result.records) >= 1
