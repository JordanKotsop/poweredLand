"""REPD parse tests. Most cases build row dicts inline -- parse_repd_rows takes
an Iterable[dict], so the CSV fixture is only needed to pin the real header."""
import csv
from datetime import date
from pathlib import Path

import pytest

from app.core.models import Confidence
from app.packs.uk.ingest.repd import (
    REQUIRED_COLUMNS,
    STATUS_MAP,
    TECHNOLOGY_MAP,
    parse_repd_rows,
)

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "uk" / "repd_sample.csv"
SRC, AS_OF = "REPD Q1 2026", date(2026, 5, 6)


def fixture_rows():
    with FIXTURE.open(encoding="cp1252", newline="") as f:
        return list(csv.DictReader(f))


def row(**over):
    base = {
        "Ref ID": "1", "Site Name": "Test Site",
        "Operator (or Applicant)": "Test Operator",
        "Technology Type": "Wind Onshore",
        "Development Status (short)": "Operational",
        "Installed Capacity (MWelec)": "10",
        "X-coordinate": "311998", "Y-coordinate": "722129",
        "CfD Allocation Round": "", "CfD Capacity (MW)": "",
        "RO Banding (ROC/MWh)": "", "FiT Tariff (p/kWh)": "",
        "Record Last Updated (dd/mm/yyyy)": "16/01/2026",
    }
    base.update(over)
    return base


def one(**over):
    result = parse_repd_rows([row(**over)], SRC, AS_OF)
    assert result.records, "row was unexpectedly skipped"
    return result.records[0]


def test_required_columns_all_present_in_real_header():
    header = set(fixture_rows()[0].keys())
    assert set(REQUIRED_COLUMNS) <= header


def test_id_is_namespaced_and_core_fields_parse():
    r = one()
    assert r.id == "repd:1"
    assert r.site_name == "Test Site"
    assert r.operator == "Test Operator"
    assert (r.easting, r.northing) == (311998.0, 722129.0)
    assert r.capacity_mw == 10.0
    assert r.capacity_confidence is Confidence.MEDIUM
    assert r.as_of == date(2026, 1, 16)


def test_every_mapped_technology_round_trips():
    """REPD has 25 distinct technology values: 24 in TECHNOLOGY_MAP plus the
    literal 'Unknown', which is handled by the two tests below. An unmapped value
    must never flow through as a silent pass-through string."""
    for raw, expected in TECHNOLOGY_MAP.items():
        r = one(**{"Technology Type": raw})
        assert r.technology == expected, raw
        assert r.technology_raw == raw


def test_unknown_technology_is_absent_not_guessed():
    r = one(**{"Technology Type": "Unknown"})
    assert r.technology is None
    assert r.technology_raw == "Unknown"


def test_unmapped_technology_is_absent_not_passed_through():
    r = one(**{"Technology Type": "Fusion Reactor"})
    assert r.technology is None
    assert r.technology_raw == "Fusion Reactor"


def test_wind_onshore_and_offshore_are_distinct():
    assert TECHNOLOGY_MAP["Wind Onshore"] == "onshore_wind"
    assert TECHNOLOGY_MAP["Wind Offshore"] == "offshore_wind"


def test_canonical_technology_values_are_pinned():
    """I3: `test_every_mapped_technology_round_trips` iterates TECHNOLOGY_MAP
    itself, so it cannot detect a wrong *value* -- only these literal pins can.
    These five values specifically are joined on, by bare string, from
    app/packs/uk/scoring.py::eligible_technologies and
    app/core/engine/power_strategy.py::INTERMITTENT_TECHNOLOGIES. Renaming any
    of them (e.g. "solar" -> "solar_pv") keeps every other test green while
    silently removing that technology from PPA/private-wire eligibility."""
    assert TECHNOLOGY_MAP["Wind Onshore"] == "onshore_wind"
    assert TECHNOLOGY_MAP["Wind Offshore"] == "offshore_wind"
    assert TECHNOLOGY_MAP["Solar Photovoltaics"] == "solar"
    assert TECHNOLOGY_MAP["Battery"] == "bess"
    assert TECHNOLOGY_MAP["Biomass (dedicated)"] == "biomass_waste"


def test_eligible_technologies_are_a_known_subset_of_the_canonical_vocabulary():
    """Cross-module consistency assertion: the profile's eligible_technologies
    and core's INTERMITTENT_TECHNOLOGIES both join against TECHNOLOGY_MAP's
    values by bare string. This test reads all three and would fail if any of
    them drifted out of sync with the others."""
    from app.core.engine.power_strategy import INTERMITTENT_TECHNOLOGIES
    from app.packs.uk.scoring import uk_scoring_profile

    eligible = set(
        uk_scoring_profile().power_routes["ppa_private_wire"]["eligible_technologies"]
    )
    assert eligible <= set(TECHNOLOGY_MAP.values())
    # A technology that is eligible for a private wire but not considered
    # intermittent is currently dropped rather than given a firm route --
    # see power_strategy.py's I5 comment. Not a bug this test guards against,
    # but eligible-and-not-intermittent would be silently invisible, so pin
    # that the shipped profile does not (yet) have one.
    assert eligible <= INTERMITTENT_TECHNOLOGIES


def test_every_status_value_maps():
    for raw, expected in STATUS_MAP.items():
        r = one(**{"Development Status (short)": raw})
        assert r.status == expected, raw
        assert r.status_raw == raw


def test_no_application_required_is_not_silently_operational():
    assert STATUS_MAP["No Application Required"] == "no_application_required"


def test_blank_subsidy_is_absent_never_merchant():
    """THE load-bearing test. 91.3% of operational wind/solar rows are blank; a
    blank->merchant mapping would label ~93% of Scottish candidates as strong
    PPA counterparties on the strength of missing data."""
    r = one()
    assert r.subsidy_regime is None
    assert r.subsidy_regime != "merchant"
    assert r.subsidy_confidence is Confidence.ABSENT


@pytest.mark.parametrize(
    "over,expected",
    [
        ({"CfD Capacity (MW)": "664"}, "cfd"),
        ({"CfD Allocation Round": "AR4"}, "cfd"),
        ({"RO Banding (ROC/MWh)": "0.9"}, "roc"),
        ({"FiT Tariff (p/kWh)": "6.38"}, "fit"),
        # Precedence: CfD is the binding contract, so it outranks a legacy
        # RO/FiT accreditation when both are recorded.
        ({"CfD Capacity (MW)": "664", "RO Banding (ROC/MWh)": "0.9"}, "cfd"),
        ({"RO Banding (ROC/MWh)": "1.4", "FiT Tariff (p/kWh)": "6.38"}, "roc"),
    ],
)
def test_subsidy_regime_precedence(over, expected):
    r = one(**over)
    assert r.subsidy_regime == expected
    assert r.subsidy_confidence is Confidence.MEDIUM


def test_blank_capacity_is_kept_as_absent_not_zero():
    r = one(**{"Installed Capacity (MWelec)": ""})
    assert r.capacity_mw is None
    assert r.capacity_confidence is Confidence.ABSENT


def test_row_without_coordinates_is_skipped_and_counted():
    result = parse_repd_rows([row(**{"X-coordinate": ""})], SRC, AS_OF)
    assert result.records == []
    assert result.skipped == 1


def test_row_without_ref_id_is_skipped_and_counted():
    result = parse_repd_rows([row(**{"Ref ID": ""})], SRC, AS_OF)
    assert result.records == []
    assert result.skipped == 1


def test_unparseable_date_falls_back_to_dataset_vintage():
    r = one(**{"Record Last Updated (dd/mm/yyyy)": "not-a-date"})
    assert r.as_of == AS_OF


def test_real_fixture_parses_with_expected_shape():
    result = parse_repd_rows(fixture_rows(), SRC, AS_OF)
    assert result.skipped == 1  # Ref ID 1613 has no coordinates
    by_id = {r.id: r for r in result.records}
    # Fixture is 11 rows; 1613 is skipped for missing coordinates, leaving 10.
    assert len(by_id) == 10

    lochelbank = by_id["repd:3581"]
    assert lochelbank.technology == "onshore_wind"
    assert lochelbank.status == "operational"
    assert lochelbank.capacity_mw == pytest.approx(9.6)
    assert lochelbank.subsidy_regime is None

    binn = by_id["repd:4817"]
    assert binn.subsidy_regime == "roc"
    assert binn.subsidy_confidence is Confidence.MEDIUM

    beatrice = by_id["repd:2521"]
    assert beatrice.technology == "offshore_wind"
    assert beatrice.subsidy_regime == "cfd"

    clayhill = by_id["repd:1198"]
    assert clayhill.subsidy_regime == "roc"  # RO outranks FiT

    worthing = by_id["repd:15205"]
    assert worthing.technology is None
    assert worthing.capacity_mw is None
