"""UK ScoringProfile. All UK tunables live here, never in the engine.

Cost figures are indicative config defaults, LOW-confidence, for route ranking
only — flagged for owner calibration against real comps (spec §12).
"""
from app.core.models import Mode
from app.core.pack import ModeProfile, ScoringProfile


def uk_scoring_profile() -> ScoringProfile:
    return ScoringProfile(
        modes={
            Mode.GREENFIELD: ModeProfile(
                weights={"power": 0.45, "land": 0.20, "constraints": 0.25, "fibre": 0.10},
                gates={"no_firm_power_route": True, "green_belt": True},
            ),
            Mode.BROWNFIELD: ModeProfile(
                weights={"power": 0.45, "land": 0.25, "constraints": 0.20, "fibre": 0.10},
                gates={"no_firm_power_route": True, "prohibitive_contamination": True},
            ),
        },
        rtb_durations_months={
            "grid_offer": (12.0, 24.0),  # usual critical path
            "planning": (12.0, 24.0),
            "ecology": (6.0, 18.0),  # surveys season-locked Apr-Sep
            "land_assembly": (3.0, 12.0),
            "water_consent": (3.0, 9.0),
        },
        power_routes={
            "grid": {"viable": True, "firm": True, "cost_per_mw": 500_000},
            "gas": {"viable": True, "firm": True, "cost_per_mw": 700_000,
                    "notes": "bridge only; carbon/consent drag"},
            "bess_firming": {"viable": True, "firm": True, "cost_per_mw": 400_000,
                             "notes": "firming add-on for intermittent routes"},
            "ppa_private_wire": {"viable": True, "firm": False, "cost_per_mw": 350_000,
                                 "notes": "strong in Scotland; intermittent — needs firming"},
            "smr": {"viable": False, "firm": True, "notes": "future-only"},
        },
        financing={
            "currency": "GBP",
            "exit_basis": "gbp_per_mw_powered_land",  # configurable; see spec §12
        },
    )
