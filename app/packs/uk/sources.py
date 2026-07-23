"""Pinned UK data-source endpoints. Every URL here was verified to resolve on
the ``retrieved`` date. If an ingest job starts failing, re-resolve the portal
endpoint and update the pin + retrieved date."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class SourceRef:
    key: str
    dataset: str
    url: str
    licence: str
    retrieved: date
    notes: str = ""


SSEN_GRID = SourceRef(
    key="ssen_grid",
    dataset="Headroom Dashboard Data (part of 'Generation Availability and Network "
    "Capacity' collection) - March 2026 refresh",
    url=(
        "https://data-api.ssen.co.uk/dataset/93f6890a-4bd4-4b75-9955-6deace56decb/"
        "resource/52e9a305-ad90-4c81-9175-20a40ef57894/download/"
        "headroom-dashboard-data-march-2026.csv"
    ),
    licence="CC-BY-4.0 (Creative Commons Attribution 4.0, per SSEN Distribution Data Portal)",
    retrieved=date(2026, 7, 23),
    notes=(
        "Covers both licence areas in one file; filter `Map / License Area` == "
        "'Scotland / SHEPD' for northern-Scotland rows (fixture is pre-filtered to "
        "that value). Columns: id/name -> 'Substation' (+ 'AssetID'); coordinates -> "
        "'Location Latitude' / 'Location Longitude' (also 'Grid Reference' OS grid "
        "ref text); voltage -> 'Voltage (kV)' (may hold a 'X / Y' dual-voltage "
        "string e.g. '400 / 132' -- take the first token); headroom -> "
        "'Estimated Demand Headroom (MVA)' for demand-side and "
        "'Estimated Generation Headroom (MW)' for generation-side (units differ: "
        "MVA vs MW -- pick per use-case). Blank/'N/A' headroom must map to ABSENT, "
        "never zero. Also carries 'Substation Demand RAG Status' / "
        "'Substation Generation RAG Status' (Red/Amber/Green) which may be useful "
        "as a secondary confidence signal."
    ),
)

SPEN_GRID = SourceRef(
    key="spen_grid",
    dataset="Embedded Capacity Register >1MW - Register Part 1 (June 2026 monthly "
    "refresh, ENA Open Networks ECR template v3.0)",
    url=(
        "https://spenergynetworks.opendatasoft.com/api/explore/v2.1/catalog/datasets/"
        "embedded-capacity-register/alternative_exports/"
        "embedded_capacity_register_june_2026_xlsx"
    ),
    licence="CC-BY-4.0 (Creative Commons Attribution 4.0, per SPENOpenDataPortal dataset page)",
    retrieved=date(2026, 7, 23),
    notes=(
        "SUBSTITUTION: SPEN's Opendatasoft dataset page and CSV/records API both "
        "return zero rows for anonymous access (dataset metadata flag "
        "'data_visible': false; /records and /exports/csv 200 but header-only). "
        "The only route to real rows is this 'alternative_exports' XLSX resource "
        "(same underlying data, sheet 'Register Part 1'), which SPEN does expose "
        "openly. Fixture CSV was produced by loading that sheet and re-exporting "
        "the header + Scotland rows as CSV; original column order/names preserved. "
        "Filter `Licence Area ` == 'SP Distribution Ltd' for the Scotland licence "
        "area we care about (SP Manweb Ltd rows are England/Wales, out of scope). "
        "Columns: id/name -> 'Customer Site ' (+ 'Customer Name '); coordinates -> "
        "'Location (Xcoordinate): Eastings (where data is held)' / 'Location "
        "(ycoordinate): Northings (where data is held)' (OSGB36 eastings/northings, "
        "not lat/lon; values are 'data not available' for some rows -> ABSENT); "
        "voltage -> 'Point of Connection (POC) Voltage (kV)'; no headroom column -- "
        "closest capacity field is 'Energy Source & Energy Conversion Technology 1  "
        "Registered Capacity (MW)' / 'Maximum Export Capacity (MW)' -- parser must "
        "map missing/'data not applicable' to ABSENT, never zero."
    ),
)

NESO_QUEUE = SourceRef(
    key="neso_queue",
    dataset="Transmission Entry Capacity (TEC) Register",
    url=(
        "https://api.neso.energy/dataset/cbd45e54-e6e2-4a38-99f1-8de6fd96d7c1/"
        "resource/17becbab-e3e8-473f-b303-3806f43a6a10/download/"
        "tec-register-21-july-2026.csv"
    ),
    licence="NESO Open Data Licence (https://www.neso.energy/data-portal/ngeso-open-licence)",
    retrieved=date(2026, 7, 23),
    notes=(
        "CKAN resource-download endpoint; redirects (302) to a short-lived signed "
        "R2 URL on each GET, so re-fetch through this pinned endpoint rather than "
        "caching the signed link. Filename embeds the publish date and changes "
        "twice weekly (Tue/Fri) -- re-resolve via "
        "https://www.neso.energy/data-portal/transmission-entry-capacity-tec-register "
        "if this exact filename 404s. Columns: id -> 'Project ID' / 'Project "
        "Number'; project name -> 'Project Name'; connection site -> 'Connection "
        "Site' (+ 'HOST TO' for the owning transmission owner); capacity MW -> "
        "'MW Connected' / 'MW Increase / Decrease' / 'Cumulative Total Capacity "
        "(MW)'; status -> 'Project Status' (+ 'Stage', 'Gate'); dates -> 'MW "
        "Effective From'. No coordinates -- Connection Site is a substation name "
        "string that must be geocoded/joined against a substation gazetteer "
        "downstream. ENCODING: source and fixture are UTF-8 with a BOM "
        "(EF BB BF) before 'Project Name', inherited as-is from NESO's CSV -- open "
        "with encoding='utf-8-sig' (not plain 'utf-8'), otherwise csv.DictReader "
        "will read the first column's key as '\\ufeffProject Name' and every "
        "column-map lookup on the literal 'Project Name' key will silently fail."
    ),
)
