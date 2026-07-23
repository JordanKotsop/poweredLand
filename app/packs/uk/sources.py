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

ROS_LAND = SourceRef(
    key="ros_land",
    dataset="RoS INSPIRE Cadastral Parcels -- Perth registration county (code PTH)",
    url=(
        "https://ros-inspire.themapcloud.com/maps/download/ros-cp.cadastralparcel/PTH"
    ),
    licence="Open Government Licence v3.0 (per RoS INSPIRE Download Service terms and "
    "conditions, https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/)",
    retrieved=date(2026, 7, 23),
    notes=(
        "Registers of Scotland publish the national Cadastral Parcels INSPIRE dataset "
        "split into 33 registration-county files via a Next.js download tool at "
        "https://ros-inspire.themapcloud.com/ (dataset info sheet: "
        "INSPIRE_dataset_specification_v1.5_March2025.pdf). The county file list itself "
        "is fetched client-side by JS and the on-page 'I accept the Terms and Conditions' "
        "control gates the Submit button, but NO account/login is required -- the actual "
        "download is a plain GET to this pinned "
        "/maps/download/ros-cp.cadastralparcel/<COUNTY_CODE> endpoint (found in the "
        "bundled JS), which 302-redirects to a short-lived (60s) presigned S3 URL "
        "(tmc-download-data.s3.amazonaws.com) -- re-resolve through this pinned endpoint "
        "each time rather than caching the signed link; a bare `curl -I` HEAD probe "
        "against the signed S3 URL 403s (presigned for GET only), but a full GET succeeds "
        "and returns a real zip (verified 2026-07-23: 32MB zip, PTH_bng.{shp,shx,dbf,prj} "
        "+ PTH_etrs89.{shp,shx,dbf,prj}, i.e. BNG/EPSG:27700 and ETRS89 CRS variants of "
        "the same shapefile). Registration county 'Perth' (code PTH) covers historic "
        "Perthshire, i.e. the Perth & Kinross area used by the SSEN grid fixture "
        "(Harbour Primary, 56.382495,-3.427552) -- fixture "
        "tests/fixtures/uk/ros_parcels_sample.gml is the 25 parcels nearest that point, "
        "trimmed from PTH_bng.shp and re-exported as GML via "
        "pyogrio.write_dataframe(..., driver='GML') (fixture format is GML, source format "
        "is Shapefile -- OGR-driver-agnostic ingest via geopandas.read_file is unaffected; "
        "noted here per fixture-format-differs convention). Parcel-id field: 'inspireid' "
        "(values like 'gb.ros.lr.SCT0002041713'). Geometry column as read by geopandas: "
        "CRS EPSG:27700 (British National Grid), mix of Polygon/MultiPolygon. Other "
        "attribute columns are DBF-truncated to 10 chars (date_migra, referencep, "
        "areavalue, beginlifes, endlifespa, label, nationalca, validfrom, validto, "
        "county) and are frequently the literal string 'UNPOPULATED' rather than blank -- "
        "parser must treat 'UNPOPULATED' as ABSENT, not as a real value."
    ),
)

HMLR_LAND = SourceRef(
    key="hmlr_land",
    dataset="INSPIRE Index Polygons (land/property boundaries, England & Wales) -- "
    "Council of the Isles of Scilly extract",
    url=(
        "https://use-land-property-data.service.gov.uk/datasets/inspire/download/"
        "Council_of_the_Isles_of_Scilly.zip"
    ),
    licence="Open Government Licence (per bundled 'INSPIRE Download Licence.pdf' and "
    "the use-land-property-data.service.gov.uk site-wide OGL v3.0 footer notice)",
    retrieved=date(2026, 7, 23),
    notes=(
        "HMLR's INSPIRE Index Polygons dataset (landing page "
        "https://use-land-property-data.service.gov.uk/datasets/inspire, download index "
        "https://use-land-property-data.service.gov.uk/datasets/inspire/download) is "
        "genuinely open -- NO account/login required, unlike CCOD/OCOD. Split into one "
        "GML zip per local authority; this pin uses the Isles of Scilly file as the "
        "smallest LA (chosen for fixture-trimming convenience, not for geographic "
        "coherence with the Scotland-area grid fixtures -- Scotland has no HMLR "
        "coverage). Verified 2026-07-23: GET to this exact URL 302s to a 60s-expiring "
        "presigned S3 URL (datapub-prd-s3-bucket.s3.amazonaws.com) which returns a "
        "649KB zip containing 'INSPIRE Download Licence.pdf' + "
        "'Land_Registry_Cadastral_Parcels.gml' (955 features). Re-resolve through this "
        "pinned per-LA URL rather than caching the signed link. Any other LA's zip "
        "filename can be substituted (all listed on the download index page) if this "
        "one 404s. Parcel-id field: 'INSPIREID' (uppercase, e.g. "
        "'gb.hmlr.inspire.title.title12345'-style values -- historically documented as "
        "the 'Land Registry-INSPIRE ID'). Other columns: LABEL, "
        "NATIONALCADASTRALREFERENCE, VALIDFROM, BEGINLIFESPANVERSION. Geometry column as "
        "read by geopandas: CRS EPSG:27700 (British National Grid), all Polygon. Fixture "
        "tests/fixtures/uk/hmlr_parcels_sample.gml is the first 25 features, written back "
        "via pyogrio.write_dataframe(..., driver='GML') (same format as source, no fidelity "
        "note needed here, unlike the RoS fixture). Per HMLR's dataset documentation, each "
        "INSPIRE Index Polygon is a freehold registered title boundary, one row per "
        "registered title extent -- not one row per legal owner (ownership comes from CCOD/OCOD, joined on "
        "title number, which the polygon attributes do NOT carry directly; a separate "
        "parcel_titles mapping table is required, per the Phase 2 plan's naming contract)."
    ),
)

CCOD_OWNERSHIP = SourceRef(
    key="ccod_ownership",
    dataset="UK companies that own property in England and Wales (CCOD)",
    url="https://use-land-property-data.service.gov.uk/datasets/ccod/tech-spec",
    licence="Open Government Licence v3.0 (site-wide use-land-property-data.service.gov.uk "
    "footer notice; actual CSV download requires a free registered account -- see notes)",
    retrieved=date(2026, 7, 23),
    notes=(
        "REGISTRATION-GATED: the actual CCOD CSV download "
        "(https://use-land-property-data.service.gov.uk/datasets/ccod) requires creating "
        "an account and signing in (confirmed on the tech-spec page: 'You will need to "
        "create an account ... and sign in to access the data'); per task instructions NO "
        "account was created. What IS pinned and publicly resolves without login is this "
        "technical-specification/documentation page (verified 2026-07-23, 200 after "
        "following a Cloudflare redirect chain -- needs a cookie jar across the redirect, "
        "a bare `curl -sIL` without `-c/-b` loops on the same 302 forever). Published "
        "monthly (full extract + a change-only-update 'COU' file from the 2nd working day "
        "of the month). Dataset is relationally joined to INSPIRE Index Polygons and other "
        "HMLR products via 'Title Number'. "
        "tests/fixtures/uk/ccod_sample.csv is SYNTHETIC (schema-true per the published "
        "tech-spec 'Table 1' class diagram, retrieved 2026-07-23; real data requires the "
        "registered download -- swap in a real extract when an account exists). Every "
        "company name, address, title number and registration number in the fixture is "
        "invented; do not treat it as real ownership data. Exact column headers (37, in "
        "order): Title Number, Tenure, Property Address, District, County, Region, "
        "Postcode, Multiple Address Indicator, Price Paid, then four repeated proprietor "
        "groups each with Proprietor Name (n), Company Registration No. (n), "
        "Proprietorship Category (n), Proprietor (n) Address (1/2/3) for n in 1..4, then "
        "Date Proprietor Added, Additional Proprietor Indicator, Change Indicator (COU "
        "only), Change Date (COU only). 12 fixture rows cover: a title with two "
        "proprietors (CD234567), a title with four proprietors plus the Additional "
        "Proprietor Indicator='Y' overflow flag (IJ567890), a blank Proprietorship "
        "Category (EF345678), a row with both Company Registration No. and Category "
        "blank (WX234567), COU add/delete change-indicator rows (KL678901/MN789012), and "
        "company-type variety (Ltd, plc, LLP, CIC, Registered Society). CCOD has NO "
        "'Country Incorporated' column (that only appears in OCOD, since CCOD is UK "
        "companies) -- the OwnershipRecord.country_incorporated field must be left ABSENT "
        "for CCOD-sourced rows."
    ),
)

OCOD_OWNERSHIP = SourceRef(
    key="ocod_ownership",
    dataset="Overseas companies that own property in England and Wales (OCOD)",
    url="https://use-land-property-data.service.gov.uk/datasets/ocod/tech-spec",
    licence="Open Government Licence v3.0 (site-wide use-land-property-data.service.gov.uk "
    "footer notice; actual CSV download requires a free registered account -- see notes)",
    retrieved=date(2026, 7, 23),
    notes=(
        "Same access pattern as CCOD_OWNERSHIP: the actual OCOD CSV "
        "(https://use-land-property-data.service.gov.uk/datasets/ocod) is "
        "REGISTRATION-GATED (account + sign-in required); no account was created. This "
        "pin is the publicly-resolving tech-spec/documentation page (verified 2026-07-23, "
        "200 via the same cookie-jar-across-redirect pattern as CCOD). No separate fixture "
        "is built for OCOD -- the proprietor-group column shape (Proprietor Name/Company "
        "Registration No./Proprietorship Category/Address(1-3), x4) is identical to CCOD's, "
        "so the same ccod_sample.csv fixture and parser column-map exercise the shared "
        "shape; the parser takes an explicit column map so OCOD-specific columns are "
        "handled by configuration, not a second fixture. The one schema difference vs "
        "CCOD: OCOD inserts a 'Country Incorporated (n)' column immediately after "
        "'Proprietorship Category (n)' for each of the four proprietor groups (so OCOD has "
        "41 columns total, not 37) -- this is where OwnershipRecord.country_incorporated "
        "gets populated for OCOD-sourced rows (always ABSENT for CCOD rows, see "
        "CCOD_OWNERSHIP.notes)."
    ),
)
