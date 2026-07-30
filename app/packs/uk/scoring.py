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
            "ppa_private_wire": {
                "viable": True, "firm": False, "cost_per_mw": 350_000,
                # Wire length dominates private-wire economics, so cost carries a
                # per-km term and candidacy is gated on a maximum run. Both are
                # indicative LOW-confidence defaults pending owner calibration
                # against real wayleave/cable comps (spec §12).
                "cost_per_km_wire": 400_000,
                "max_private_wire_m": 10_000.0,
                # Which technologies can physically host a private wire to an
                # onshore load. Offshore wind is excluded on commercial grounds:
                # it lands at an onshore substation, and its REPD coordinates sit
                # offshore, so a naive distance test would admit it wrongly.
                "eligible_technologies": ("onshore_wind", "solar"),
                "notes": "strong in Scotland; intermittent — needs firming",
            },
            "smr": {"viable": False, "firm": True, "notes": "future-only"},
        },
        financing={
            "currency": "GBP",
            "exit_basis": "gbp_per_mw_powered_land",  # configurable; see spec §12
        },
        search_radii={
            # Metres. Search radii are intentionally wider than
            # power_routes["ppa_private_wire"]["max_private_wire_m"] so nearby
            # generation is surfaced as context even when it cannot host a wire.
            "grid": 20_000.0,
            "generation": 20_000.0,
        },
        search_limits={
            # A guard against a pathological query, not a relevance filter. Measured
            # on the Q1 2026 extract: median 33 assets inside the 10km wire gate,
            # max 125; median 101 within the 20km search radius, max 272. 500 is
            # therefore never reached in practice, and power_options surfaces
            # generation_truncated if it ever is.
            "generation": 500,
        },
    )
