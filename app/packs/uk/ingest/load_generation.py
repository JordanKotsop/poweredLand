"""Load GenerationAssetRecords into PostGIS.

CLI: python -m app.packs.uk.ingest.load_generation <path-to-REPD.csv>

Owns the cp1252 encoding pin. REPD is NOT UTF-8: decoding it as UTF-8 raises
UnicodeDecodeError on byte 0xa0, so the encoding is passed explicitly rather
than left to the platform default.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

from sqlalchemy import Engine, text

from app.db.session import get_engine
from app.packs.uk import sources
from app.packs.uk.ingest.repd import (
    REQUIRED_COLUMNS,
    GenerationAssetRecord,
    parse_repd_rows,
)

ENCODING = "cp1252"

_UPSERT = text(
    """
    INSERT INTO generation_assets
        (id, site_name, operator, geom, technology, technology_raw, status,
         status_raw, capacity_mw, capacity_confidence, subsidy_regime,
         subsidy_confidence, source, as_of)
    VALUES
        (:id, :site_name, :operator,
         ST_SetSRID(ST_MakePoint(:easting, :northing), 27700),
         :technology, :technology_raw, :status, :status_raw,
         :capacity_mw, :capacity_confidence, :subsidy_regime,
         :subsidy_confidence, :source, :as_of)
    ON CONFLICT (id) DO UPDATE SET
        site_name = EXCLUDED.site_name,
        operator = EXCLUDED.operator,
        geom = EXCLUDED.geom,
        technology = EXCLUDED.technology,
        technology_raw = EXCLUDED.technology_raw,
        status = EXCLUDED.status,
        status_raw = EXCLUDED.status_raw,
        capacity_mw = EXCLUDED.capacity_mw,
        capacity_confidence = EXCLUDED.capacity_confidence,
        subsidy_regime = EXCLUDED.subsidy_regime,
        subsidy_confidence = EXCLUDED.subsidy_confidence,
        source = EXCLUDED.source,
        as_of = EXCLUDED.as_of,
        ingested_at = now()
    """
)


def load_records(engine: Engine, records: list[GenerationAssetRecord]) -> int:
    with engine.begin() as conn:
        for r in records:
            conn.execute(
                _UPSERT,
                {
                    "id": r.id, "site_name": r.site_name, "operator": r.operator,
                    "easting": r.easting, "northing": r.northing,
                    "technology": r.technology, "technology_raw": r.technology_raw,
                    "status": r.status, "status_raw": r.status_raw,
                    "capacity_mw": r.capacity_mw,
                    "capacity_confidence": r.capacity_confidence.value,
                    "subsidy_regime": r.subsidy_regime,
                    "subsidy_confidence": r.subsidy_confidence.value,
                    "source": r.source, "as_of": r.as_of,
                },
            )
    return len(records)


def _check_columns(fieldnames: list[str] | None) -> None:
    """Fail loudly on schema drift rather than silently mis-mapping.

    DESNZ reshuffles this export between releases; a missing column would
    otherwise read as a blank cell for every row, which the parser would
    faithfully record as ABSENT -- an entire dimension quietly going dark.
    """
    present = set(fieldnames or ())
    missing = [c for c in REQUIRED_COLUMNS if c not in present]
    if missing:
        raise ValueError(
            "REPD CSV is missing required column(s): "
            + ", ".join(repr(c) for c in missing)
            + " -- re-resolve the export and update app/packs/uk/sources.py"
            " (REPD_GENERATION) and app/packs/uk/ingest/repd.py column pins."
        )


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(
            "usage: python -m app.packs.uk.ingest.load_generation <path-to-REPD.csv>",
            file=sys.stderr,
        )
        return 2
    csv_path = Path(argv[0])
    if not csv_path.is_file():
        print(f"no such file: {csv_path}", file=sys.stderr)
        return 2

    ref = sources.REPD_GENERATION
    with csv_path.open(encoding=ENCODING, newline="") as f:
        reader = csv.DictReader(f)
        _check_columns(reader.fieldnames)
        result = parse_repd_rows(reader, ref.dataset, ref.retrieved)

    n = load_records(get_engine(), result.records)
    print(f"loaded {n} generation assets ({result.skipped} rows skipped) from {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
