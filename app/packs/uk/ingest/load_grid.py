"""Load GridNodeRecords into PostGIS. CLI: python -m app.packs.uk.ingest.load_grid ssen path.csv"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

from sqlalchemy import Engine, text

from app.db.session import get_engine
from app.packs.uk import sources
from app.packs.uk.ingest.grid import (
    SPEN_COLUMNS,
    SSEN_COLUMNS,
    GridNodeRecord,
    parse_grid_rows,
)

_UPSERT = text(
    """
    INSERT INTO grid_nodes
        (id, name, operator, geom, voltage_kv, firm_headroom_mw,
         headroom_confidence, headroom_unit, source, as_of)
    VALUES
        (:id, :name, :operator,
         ST_SetSRID(ST_MakePoint(:easting, :northing), 27700),
         :voltage_kv, :firm_headroom_mw, :headroom_confidence, :headroom_unit,
         :source, :as_of)
    ON CONFLICT (id) DO UPDATE SET
        name = EXCLUDED.name,
        geom = EXCLUDED.geom,
        voltage_kv = EXCLUDED.voltage_kv,
        firm_headroom_mw = EXCLUDED.firm_headroom_mw,
        headroom_confidence = EXCLUDED.headroom_confidence,
        headroom_unit = EXCLUDED.headroom_unit,
        source = EXCLUDED.source,
        as_of = EXCLUDED.as_of,
        ingested_at = now()
    """
)


def load_records(engine: Engine, records: list[GridNodeRecord]) -> int:
    with engine.begin() as conn:
        for r in records:
            conn.execute(
                _UPSERT,
                {
                    "id": r.id, "name": r.name, "operator": r.operator,
                    "easting": r.easting, "northing": r.northing,
                    "voltage_kv": r.voltage_kv, "firm_headroom_mw": r.firm_headroom_mw,
                    "headroom_confidence": r.headroom_confidence.value,
                    "headroom_unit": r.headroom_unit,
                    "source": r.source, "as_of": r.as_of,
                },
            )
    return len(records)


_OPERATORS = {
    "ssen": (SSEN_COLUMNS, "SSEN", sources.SSEN_GRID),
    "spen": (SPEN_COLUMNS, "SPEN", sources.SPEN_GRID),
}


def main(argv: list[str]) -> int:
    operator_key, csv_path = argv[0].lower(), Path(argv[1])
    cmap, operator, ref = _OPERATORS[operator_key]
    with csv_path.open() as f:
        result = parse_grid_rows(csv.DictReader(f), cmap, operator, ref.dataset, ref.retrieved)
    n = load_records(get_engine(), result.records)
    print(f"loaded {n} nodes ({result.skipped} rows skipped) from {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
